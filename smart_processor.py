#!/usr/bin/env python3
"""
Smart Post Processor - Auto-throttling with usage monitoring
Automatically detects rate limits, sleeps, and continues
"""
import argparse
import subprocess
import sys
import time
import sqlite3
import re
import json
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock, Event
import logging

import config
from blogger_client import BloggerClient
from content_enhancer import ContentEnhancer
from progress_tracker import ProgressTracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(config.LOG_FILE),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Locks and events
db_lock = Lock()
pause_event = Event()
pause_event.set()  # Start unpaused


class UsageMonitor:
    """Monitor OpenAI API usage and manage rate limiting with exponential backoff"""

    def __init__(self):
        self.requests_this_minute = 0
        self.tokens_this_minute = 0
        self.last_minute_reset = datetime.now()
        self.consecutive_errors = 0
        self.lock = Lock()

        # Rate limits (adjust based on your OpenAI tier)
        self.rpm_limit = 500  # Requests per minute (Tier 1 default)
        self.tpm_limit = 200000  # Tokens per minute

        # Exponential backoff settings
        self.backoff_base = 1  # Start with 1 second
        self.backoff_max = 60  # Max 60 seconds
        self.backoff_factor = 2  # Double each retry

    def calculate_backoff(self) -> float:
        """Calculate exponential backoff with jitter"""
        import random
        # Exponential backoff: base * (factor ^ consecutive_errors)
        backoff = self.backoff_base * (self.backoff_factor ** self.consecutive_errors)
        # Cap at max
        backoff = min(backoff, self.backoff_max)
        # Add jitter (0.5 to 1.5 multiplier)
        jitter = 0.5 + random.random()
        return backoff * jitter

    def record_request(self, success: bool = True, tokens_used: int = 0):
        """Record a request and update counters"""
        with self.lock:
            now = datetime.now()

            # Reset minute counter
            if (now - self.last_minute_reset).seconds >= 60:
                self.requests_this_minute = 0
                self.tokens_this_minute = 0
                self.last_minute_reset = now

            self.requests_this_minute += 1
            self.tokens_this_minute += tokens_used

            if success:
                self.consecutive_errors = 0
            else:
                self.consecutive_errors += 1

    def should_throttle(self) -> tuple:
        """Check if we should throttle and return wait time"""
        with self.lock:
            # Check consecutive errors - use exponential backoff
            if self.consecutive_errors >= 2:
                wait_time = self.calculate_backoff()
                return True, wait_time, f"Backoff after {self.consecutive_errors} errors"

            # Check requests per minute limit (90% threshold)
            if self.requests_this_minute >= self.rpm_limit * 0.9:
                wait_time = 60 - (datetime.now() - self.last_minute_reset).seconds
                return True, max(wait_time, 5), "Approaching RPM limit"

            # Check tokens per minute (90% threshold)
            if self.tokens_this_minute >= self.tpm_limit * 0.9:
                wait_time = 60 - (datetime.now() - self.last_minute_reset).seconds
                return True, max(wait_time, 10), "Approaching TPM limit"

            return False, 0, ""

    def get_status(self) -> dict:
        """Get current usage status"""
        with self.lock:
            return {
                "requests_this_minute": self.requests_this_minute,
                "tokens_this_minute": self.tokens_this_minute,
                "consecutive_errors": self.consecutive_errors,
                "rpm_limit": self.rpm_limit,
                "tpm_limit": self.tpm_limit
            }


class SmartPostProcessor:
    """Smart post processor with auto-throttling"""

    def __init__(self, agent_id: int, dry_run: bool, usage_monitor: UsageMonitor,
                 provider: str = None, model: str = None):
        self.agent_id = agent_id
        self.dry_run = dry_run
        self.usage_monitor = usage_monitor
        self.enhancer = ContentEnhancer(provider=provider, model=model)
        self.tracker = ProgressTracker()
        self.blogger = BloggerClient(use_api_key=dry_run)

    def claim_post(self) -> dict:
        """Claim a pending post"""
        with db_lock:
            conn = sqlite3.connect(config.DATABASE_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, title, original_content, publish_date, labels
                FROM posts WHERE status = 'pending' LIMIT 1
            """)
            row = cursor.fetchone()

            if row:
                post = dict(row)
                cursor.execute("UPDATE posts SET status = 'in_progress' WHERE id = ?", (post["id"],))
                conn.commit()
                conn.close()
                return post

            conn.close()
            return None

    def process_post(self, post: dict) -> dict:
        """Process a single post with throttling awareness"""
        post_id = post["id"]
        title = post["title"]
        content = post["original_content"] or ""

        result = {
            "post_id": post_id,
            "title": title,
            "success": False,
            "error": None,
            "words_before": len(content.split()),
            "words_after": 0,
            "rate_limited": False
        }

        # Wait if paused
        pause_event.wait()

        # Check throttling
        should_wait, wait_time, reason = self.usage_monitor.should_throttle()
        if should_wait:
            logger.warning(f"Agent {self.agent_id} throttling: {reason}, waiting {wait_time}s")
            result["rate_limited"] = True
            time.sleep(wait_time)

        try:
            if len(content.split()) < config.MIN_CONTENT_LENGTH:
                with db_lock:
                    self.tracker.mark_skipped(post_id, "Content too short")
                result["error"] = "skipped"
                return result

            # Enhance content
            enhanced_html, metadata = self.enhancer.enhance_post(
                title=title,
                content=content,
                publish_date=post["publish_date"],
                labels=post.get("labels", "")
            )

            # Get rate limit info and record request
            rate_info = self.enhancer.get_rate_limit_info()
            self.usage_monitor.record_request(
                success=metadata["enhancement_successful"],
                tokens_used=rate_info.get("tokens_used", 0)
            )

            if not metadata["enhancement_successful"]:
                error_msg = metadata.get("error", "Enhancement failed")

                # Check for rate limit in error
                if "RATE_LIMIT" in str(error_msg) or "rate" in str(error_msg).lower() or "limit" in str(error_msg).lower():
                    result["rate_limited"] = True
                    self.usage_monitor.consecutive_errors += 1
                    # Put post back to pending for retry later
                    with db_lock:
                        conn = sqlite3.connect(config.DATABASE_FILE)
                        conn.execute("UPDATE posts SET status = 'pending' WHERE id = ?", (post_id,))
                        conn.commit()
                        conn.close()
                    # Wait before next attempt
                    wait_time = 60 * (2 ** min(self.usage_monitor.consecutive_errors - 1, 4))
                    logger.warning(f"Rate limit hit! Waiting {wait_time}s before continuing...")
                    time.sleep(wait_time)
                    return result

                with db_lock:
                    self.tracker.mark_failed(post_id, error_msg)
                result["error"] = error_msg
                return result

            # Validate
            validation = self.enhancer.validate_enhancement(content, enhanced_html)

            if not validation["is_valid"]:
                issues = ", ".join(validation["issues"])
                with db_lock:
                    self.tracker.mark_failed(post_id, f"Validation: {issues}")
                result["error"] = issues
                return result

            # Update on Blogger
            enhanced_title = metadata.get("enhanced_title")
            if not self.dry_run:
                self.blogger.update_post(post_id, enhanced_html, title=enhanced_title, dry_run=False)

            # Mark complete
            with db_lock:
                self.tracker.mark_completed(post_id, enhanced_html, enhanced_title=enhanced_title)

            result["success"] = True
            result["words_after"] = validation["enhanced_words"]
            result["enhanced_title"] = enhanced_title

            logger.info(f"Agent {self.agent_id}: {title[:40]}... ({result['words_before']} -> {result['words_after']} words)")

            return result

        except Exception as e:
            error_str = str(e)
            logger.error(f"Agent {self.agent_id} error: {error_str}")

            # Check for rate limit
            if "rate" in error_str.lower() or "limit" in error_str.lower() or "429" in error_str:
                result["rate_limited"] = True
                self.usage_monitor.record_request(success=False)
                # Put post back to pending
                with db_lock:
                    conn = sqlite3.connect(config.DATABASE_FILE)
                    conn.execute("UPDATE posts SET status = 'pending' WHERE id = ?", (post_id,))
                    conn.commit()
                    conn.close()
            else:
                with db_lock:
                    self.tracker.mark_failed(post_id, error_str[:200])

            result["error"] = error_str
            return result


def run_smart_processing(num_agents: int, target_posts: int, dry_run: bool,
                         provider: str = None, model: str = None):
    """Run smart processing with auto-throttling"""

    # Determine display names for provider/model
    display_provider = provider or config.AI_PROVIDER
    if display_provider == "openai":
        display_model = model or config.OPENAI_MODEL
    else:
        display_model = model or config.CLAUDE_MODEL

    print(f"\n{'='*70}")
    print(f"🤖 SMART AUTO-THROTTLING PROCESSOR")
    print(f"{'='*70}")
    print(f"   Agents: {num_agents}")
    print(f"   Target posts: {target_posts}")
    print(f"   Mode: {'DRY RUN' if dry_run else 'LIVE UPDATE'}")
    print(f"   Provider: {display_provider.upper()}")
    print(f"   Model: {display_model}")
    print(f"   Auto-throttle: ENABLED")
    print(f"{'='*70}\n")

    if not dry_run:
        confirm = input("⚠️  LIVE MODE - Type 'yes' to confirm: ")
        if confirm.lower() != "yes":
            print("Aborted.")
            return

    usage_monitor = UsageMonitor()

    results = {
        "successful": 0,
        "failed": 0,
        "skipped": 0,
        "rate_limited": 0,
        "total_words_added": 0
    }

    start_time = time.time()
    processed = 0

    def print_status():
        """Print current status"""
        elapsed = time.time() - start_time
        rate = processed / (elapsed / 60) if elapsed > 0 else 0
        usage = usage_monitor.get_status()

        print(f"\r📊 {processed}/{target_posts} | "
              f"✅ {results['successful']} ❌ {results['failed']} | "
              f"RPM: {usage['requests_this_minute']} | "
              f"Tokens: {usage['tokens_this_minute']:,} | "
              f"{rate:.1f}/min", end="", flush=True)

    def agent_worker(agent_id: int):
        """Worker function for each agent"""
        nonlocal processed
        processor = SmartPostProcessor(agent_id, dry_run, usage_monitor,
                                       provider=provider, model=model)

        while processed < target_posts:
            # Check if we should pause all agents
            should_wait, wait_time, reason = usage_monitor.should_throttle()
            if should_wait:
                if wait_time > 30:
                    logger.warning(f"Agent {agent_id} pausing: {reason}, waiting {wait_time}s")
                    pause_event.clear()
                    time.sleep(wait_time)
                    pause_event.set()
                    usage_monitor.consecutive_errors = 0  # Reset after waiting
                else:
                    time.sleep(wait_time)

            post = processor.claim_post()
            if not post:
                logger.info(f"Agent {agent_id}: No more posts")
                break

            result = processor.process_post(post)
            processed += 1

            if result["success"]:
                results["successful"] += 1
                results["total_words_added"] += (result["words_after"] - result["words_before"])
            elif result.get("rate_limited"):
                results["rate_limited"] += 1
                # Global pause when rate limited
                logger.warning(f"Rate limit detected - all agents pausing for 60s")
                pause_event.clear()
                time.sleep(60)
                pause_event.set()
            elif result.get("error") == "skipped":
                results["skipped"] += 1
            else:
                results["failed"] += 1

            print_status()

            # Rate limiting delay
            time.sleep(config.DELAY_BETWEEN_POSTS)

    # Status printer thread
    def status_printer():
        while processed < target_posts:
            time.sleep(30)
            usage = usage_monitor.get_status()
            logger.info(f"Status: {processed}/{target_posts} | "
                       f"RPM: {usage['requests_this_minute']} | "
                       f"Tokens/min: {usage['tokens_this_minute']:,} | "
                       f"Errors: {usage['consecutive_errors']}")

    import threading
    status_thread = threading.Thread(target=status_printer, daemon=True)
    status_thread.start()

    # Run agents
    with ThreadPoolExecutor(max_workers=num_agents) as executor:
        futures = [executor.submit(agent_worker, i) for i in range(num_agents)]

        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                logger.error(f"Agent error: {e}")

    elapsed = time.time() - start_time

    print(f"\n\n{'='*70}")
    print(f"✅ PROCESSING COMPLETE")
    print(f"{'='*70}")
    print(f"   Time:         {elapsed/60:.1f} minutes")
    print(f"   Successful:   {results['successful']}")
    print(f"   Failed:       {results['failed']}")
    print(f"   Skipped:      {results['skipped']}")
    print(f"   Rate Limited: {results['rate_limited']} (auto-recovered)")
    print(f"   Words Added:  {results['total_words_added']}")
    print(f"   Avg Rate:     {processed/(elapsed/60):.1f} posts/min")
    print(f"{'='*70}\n")

    return results


def main():
    parser = argparse.ArgumentParser(description="Smart Auto-Throttling Processor")
    parser.add_argument("--agents", "-a", type=int, default=3, help="Number of agents (default: 3)")
    parser.add_argument("--posts", "-p", type=int, default=100, help="Posts to process (default: 100)")
    parser.add_argument("--live", action="store_true", help="Enable live updates")
    parser.add_argument("--all", action="store_true", help="Process all pending posts")
    parser.add_argument("--provider", choices=["claude", "openai", "gemini"], default=None,
                        help="AI provider: claude, openai, or gemini (default: from config)")
    parser.add_argument("--model", "-m", type=str, default=None,
                        help="Model to use (e.g., gpt-4o, gpt-4o-mini, claude-sonnet-4-20250514)")

    args = parser.parse_args()

    # Check and reset posts that don't meet word threshold
    MIN_WORDS = 1200
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    # Reset completed posts with less than MIN_WORDS
    cursor.execute(f'''
        UPDATE posts
        SET status = 'pending', enhanced_content = NULL, enhanced_word_count = NULL
        WHERE status = 'completed' AND enhanced_word_count < {MIN_WORDS}
    ''')
    reset_count = cursor.rowcount

    # Also reset failed and in_progress
    cursor.execute('UPDATE posts SET status = "pending" WHERE status IN ("failed", "in_progress")')
    reset_count += cursor.rowcount

    conn.commit()

    if reset_count > 0:
        print(f"Reset {reset_count} posts below {MIN_WORDS} words threshold")

    conn.close()

    # Get pending count if --all
    if args.all:
        conn = sqlite3.connect(config.DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM posts WHERE status = 'pending'")
        args.posts = cursor.fetchone()[0]
        conn.close()
        print(f"Processing ALL {args.posts} pending posts...")

    run_smart_processing(
        num_agents=args.agents,
        target_posts=args.posts,
        dry_run=not args.live,
        provider=args.provider,
        model=args.model
    )


if __name__ == "__main__":
    main()
