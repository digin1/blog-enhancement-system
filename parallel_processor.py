#!/usr/bin/env python3
"""
Parallel Post Processor - Run multiple agents to process posts concurrently
"""
import argparse
import subprocess
import sys
import time
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
import logging

import config
from blogger_client import BloggerClient
from content_enhancer import ContentEnhancer
from progress_tracker import ProgressTracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [Agent %(thread)d] - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Lock for database operations
db_lock = Lock()


class PostProcessor:
    """Single post processor agent"""

    def __init__(self, agent_id: int, dry_run: bool = True,
                 provider: str = None, model: str = None):
        self.agent_id = agent_id
        self.dry_run = dry_run
        self.enhancer = ContentEnhancer(provider=provider, model=model)
        self.tracker = ProgressTracker()
        # Each agent gets its own Blogger client
        self.blogger = BloggerClient(use_api_key=dry_run)

    def claim_post(self) -> dict:
        """Claim a pending post for processing (thread-safe)"""
        with db_lock:
            conn = sqlite3.connect(config.DATABASE_FILE)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # Find and claim a pending post atomically
            cursor.execute("""
                SELECT id, title, original_content, publish_date, labels
                FROM posts
                WHERE status = 'pending'
                LIMIT 1
            """)
            row = cursor.fetchone()

            if row:
                post = dict(row)
                # Mark as in_progress immediately
                cursor.execute("""
                    UPDATE posts SET status = 'in_progress' WHERE id = ?
                """, (post["id"],))
                conn.commit()
                conn.close()
                logger.info(f"Agent {self.agent_id} claimed post: {post['title'][:50]}...")
                return post

            conn.close()
            return None

    def process_post(self, post: dict) -> dict:
        """Process a single post"""
        post_id = post["id"]
        title = post["title"]
        content = post["original_content"] or ""

        result = {
            "post_id": post_id,
            "title": title,
            "success": False,
            "error": None,
            "words_before": len(content.split()),
            "words_after": 0
        }

        try:
            # Skip very short content
            if len(content.split()) < config.MIN_CONTENT_LENGTH:
                with db_lock:
                    self.tracker.mark_skipped(post_id, "Content too short")
                result["error"] = "Content too short"
                return result

            # Enhance content
            enhanced_html, metadata = self.enhancer.enhance_post(
                title=title,
                content=content,
                publish_date=post["publish_date"],
                labels=post.get("labels", "")
            )

            if not metadata["enhancement_successful"]:
                with db_lock:
                    self.tracker.mark_failed(post_id, metadata.get("error", "Enhancement failed"))
                result["error"] = metadata.get("error", "Enhancement failed")
                return result

            # Validate enhancement
            validation = self.enhancer.validate_enhancement(content, enhanced_html)

            if not validation["is_valid"]:
                issues = ", ".join(validation["issues"])
                with db_lock:
                    self.tracker.mark_failed(post_id, f"Validation failed: {issues}")
                result["error"] = issues
                return result

            # Update on Blogger (if not dry run)
            enhanced_title = metadata.get("enhanced_title")
            if not self.dry_run:
                self.blogger.update_post(post_id, enhanced_html, title=enhanced_title, dry_run=False)

            # Mark complete
            with db_lock:
                self.tracker.mark_completed(post_id, enhanced_html, enhanced_title=enhanced_title)

            result["success"] = True
            result["words_after"] = validation["enhanced_words"]
            result["enhanced_title"] = enhanced_title

            logger.info(f"Agent {self.agent_id} completed: {title[:40]}... "
                        f"({result['words_before']} -> {result['words_after']} words)")

            return result

        except Exception as e:
            logger.error(f"Agent {self.agent_id} error on {post_id}: {e}")
            with db_lock:
                self.tracker.mark_failed(post_id, str(e))
            result["error"] = str(e)
            return result


def run_parallel_processing(num_agents: int, total_posts: int, dry_run: bool,
                            provider: str = None, model: str = None):
    """Run multiple agents in parallel"""
    import config

    # Determine display names for provider/model
    display_provider = provider or config.AI_PROVIDER
    if display_provider == "openai":
        display_model = model or config.OPENAI_MODEL
    else:
        display_model = model or config.CLAUDE_MODEL

    print(f"\n{'='*70}")
    print(f"🚀 PARALLEL POST PROCESSING")
    print(f"{'='*70}")
    print(f"   Agents: {num_agents}")
    print(f"   Posts to process: {total_posts}")
    print(f"   Mode: {'DRY RUN' if dry_run else 'LIVE UPDATE'}")
    print(f"   Provider: {display_provider.upper()}")
    print(f"   Model: {display_model}")
    print(f"{'='*70}\n")

    if not dry_run:
        confirm = input("⚠️  LIVE MODE - Posts will be updated. Type 'yes' to confirm: ")
        if confirm.lower() != "yes":
            print("Aborted.")
            return

    results = {
        "successful": 0,
        "failed": 0,
        "skipped": 0,
        "total_words_added": 0
    }

    start_time = time.time()
    processed = 0

    def agent_worker(agent_id: int):
        """Worker function for each agent"""
        nonlocal processed
        processor = PostProcessor(agent_id, dry_run=dry_run,
                                  provider=provider, model=model)
        agent_results = []

        while processed < total_posts:
            post = processor.claim_post()
            if not post:
                break

            result = processor.process_post(post)
            agent_results.append(result)
            processed += 1

            # Rate limiting per agent
            time.sleep(config.DELAY_BETWEEN_POSTS)

        return agent_results

    # Run agents in parallel
    with ThreadPoolExecutor(max_workers=num_agents) as executor:
        futures = [executor.submit(agent_worker, i) for i in range(num_agents)]

        for future in as_completed(futures):
            try:
                agent_results = future.result()
                for result in agent_results:
                    if result["success"]:
                        results["successful"] += 1
                        results["total_words_added"] += (result["words_after"] - result["words_before"])
                    elif result.get("error", "").startswith("Content too short"):
                        results["skipped"] += 1
                    else:
                        results["failed"] += 1
            except Exception as e:
                logger.error(f"Agent failed: {e}")

    elapsed = time.time() - start_time

    # Print summary
    print(f"\n{'='*70}")
    print(f"✅ PROCESSING COMPLETE")
    print(f"{'='*70}")
    print(f"   Time:       {elapsed:.1f} seconds")
    print(f"   Successful: {results['successful']}")
    print(f"   Failed:     {results['failed']}")
    print(f"   Skipped:    {results['skipped']}")
    print(f"   Words Added: {results['total_words_added']}")
    print(f"{'='*70}\n")

    return results


def main():
    parser = argparse.ArgumentParser(description="Parallel Post Processor")
    parser.add_argument("--agents", "-a", type=int, default=3,
                        help="Number of parallel agents (default: 3)")
    parser.add_argument("--posts", "-p", type=int, default=50,
                        help="Number of posts to process (default: 50)")
    parser.add_argument("--live", action="store_true",
                        help="Actually update posts (disable dry run)")
    parser.add_argument("--provider", choices=["claude", "openai"], default=None,
                        help="AI provider: claude or openai (default: from config)")
    parser.add_argument("--model", "-m", type=str, default=None,
                        help="Model to use (e.g., gpt-4o, gpt-4o-mini, claude-sonnet-4-20250514)")

    args = parser.parse_args()

    run_parallel_processing(
        num_agents=args.agents,
        total_posts=args.posts,
        dry_run=not args.live,
        provider=args.provider,
        model=args.model
    )


if __name__ == "__main__":
    main()
