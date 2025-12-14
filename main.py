#!/usr/bin/env python3
"""
Blog Enhancement System
Main orchestration script for enhancing blog posts
"""
import argparse
import logging
import sys
import time
from datetime import datetime

import config
from blogger_client import BloggerClient
from content_enhancer import ContentEnhancer
from progress_tracker import ProgressTracker

# Setup logging
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(config.LOG_FILE),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


def setup_blog_id():
    """Interactive setup to get blog ID"""
    print("\n" + "="*60)
    print("BLOG SETUP")
    print("="*60)

    if config.BLOG_ID:
        print(f"Blog ID already configured: {config.BLOG_ID}")
        return config.BLOG_ID

    print("\nTo find your Blog ID:")
    print("1. Go to Blogger.com")
    print("2. Open your blog dashboard")
    print("3. Look at the URL: blogger.com/blog/posts/BLOG_ID")
    print()

    blog_id = input("Enter your Blog ID: ").strip()

    if blog_id:
        # Update config file
        with open(config.BASE_DIR + "/config.py", "r") as f:
            content = f.read()

        content = content.replace(
            'BLOG_ID = os.getenv("BLOGGER_BLOG_ID", "")',
            f'BLOG_ID = os.getenv("BLOGGER_BLOG_ID", "{blog_id}")'
        )

        with open(config.BASE_DIR + "/config.py", "w") as f:
            f.write(content)

        print(f"Blog ID saved: {blog_id}")
        return blog_id

    return None


def fetch_all_posts(blogger: BloggerClient, tracker: ProgressTracker):
    """Fetch all posts and store in database"""
    logger.info("Fetching all posts from Blogger...")

    try:
        posts = blogger.get_all_posts()
        logger.info(f"Retrieved {len(posts)} posts")

        new_count = 0
        for post in posts:
            if tracker.add_post(post):
                new_count += 1

        logger.info(f"Added {new_count} new posts to database")
        return len(posts)

    except Exception as e:
        logger.error(f"Failed to fetch posts: {e}")
        raise


def process_posts(
    blogger: BloggerClient,
    enhancer: ContentEnhancer,
    tracker: ProgressTracker,
    limit: int = None,
    dry_run: bool = True
):
    """Process pending posts"""
    pending = tracker.get_pending_posts(limit=limit)
    total = len(pending)

    if total == 0:
        logger.info("No pending posts to process")
        return

    logger.info(f"Processing {total} pending posts (dry_run={dry_run})")
    print(f"\n{'='*60}")
    print(f"PROCESSING {total} POSTS")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE UPDATE'}")
    print(f"{'='*60}\n")

    successful = 0
    failed = 0
    skipped = 0

    for i, post in enumerate(pending, 1):
        post_id = post["id"]
        title = post["title"]

        print(f"\n[{i}/{total}] Processing: {title[:50]}...")
        logger.info(f"Processing post {post_id}: {title}")

        # Check if already processed
        if tracker.is_post_processed(post_id):
            logger.info(f"Post {post_id} already processed, skipping")
            skipped += 1
            continue

        # Mark as in progress
        tracker.mark_in_progress(post_id)

        try:
            # Skip very short or very long posts
            content = post["original_content"] or ""
            word_count = len(content.split())

            if word_count < config.MIN_CONTENT_LENGTH:
                tracker.mark_skipped(post_id, "Content too short")
                skipped += 1
                continue

            if word_count > config.MAX_CONTENT_LENGTH:
                tracker.mark_skipped(post_id, "Content too long")
                skipped += 1
                continue

            # Enhance content
            enhanced_html, metadata = enhancer.enhance_post(
                title=title,
                content=content,
                publish_date=post["publish_date"],
                labels=post.get("labels", "")
            )

            if not metadata["enhancement_successful"]:
                tracker.mark_failed(post_id, metadata.get("error", "Enhancement failed"))
                failed += 1
                continue

            # Validate enhancement
            validation = enhancer.validate_enhancement(content, enhanced_html)

            if not validation["is_valid"]:
                issues = ", ".join(validation["issues"])
                tracker.mark_failed(post_id, f"Validation failed: {issues}")
                failed += 1
                continue

            # Update on Blogger (if not dry run)
            enhanced_title = metadata.get("enhanced_title")
            if not dry_run:
                blogger.update_post(post_id, enhanced_html, title=enhanced_title, dry_run=False)

            # Mark complete
            tracker.mark_completed(post_id, enhanced_html, enhanced_title=enhanced_title)
            successful += 1

            if enhanced_title and enhanced_title != title:
                print(f"    ✓ Title: {title[:30]}... -> {enhanced_title[:30]}...")
            print(f"    ✓ Content: {validation['original_words']} -> {validation['enhanced_words']} words")

            # Rate limiting
            time.sleep(config.DELAY_BETWEEN_POSTS)

        except Exception as e:
            logger.error(f"Error processing post {post_id}: {e}")
            tracker.mark_failed(post_id, str(e))
            failed += 1

    # Print summary
    print(f"\n{'='*60}")
    print("PROCESSING COMPLETE")
    print(f"{'='*60}")
    print(f"  Successful: {successful}")
    print(f"  Failed:     {failed}")
    print(f"  Skipped:    {skipped}")
    print(f"{'='*60}\n")

    return {"successful": successful, "failed": failed, "skipped": skipped}


def show_statistics(tracker: ProgressTracker):
    """Display processing statistics"""
    stats = tracker.get_statistics()

    print(f"\n{'='*60}")
    print("PROCESSING STATISTICS")
    print(f"{'='*60}")
    print(f"  Total Posts:    {stats.get('total', 0)}")
    print(f"  Pending:        {stats.get('pending', 0)}")
    print(f"  Completed:      {stats.get('completed', 0)}")
    print(f"  Failed:         {stats.get('failed', 0)}")
    print(f"  Skipped:        {stats.get('skipped', 0)}")
    print(f"  In Progress:    {stats.get('in_progress', 0)}")
    print()
    print(f"  Avg Original Words:  {stats.get('avg_original_words', 0)}")
    print(f"  Avg Enhanced Words:  {stats.get('avg_enhanced_words', 0)}")
    print(f"  Avg Improvement:     +{stats.get('avg_word_improvement', 0)} words")
    print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Blog Enhancement System"
    )
    parser.add_argument(
        "--fetch", action="store_true",
        help="Fetch all posts from Blogger"
    )
    parser.add_argument(
        "--process", action="store_true",
        help="Process pending posts"
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="Limit number of posts to process"
    )
    parser.add_argument(
        "--live", action="store_true",
        help="Actually update posts (disable dry run)"
    )
    parser.add_argument(
        "--stats", action="store_true",
        help="Show processing statistics"
    )
    parser.add_argument(
        "--retry-failed", action="store_true",
        help="Reset failed posts to pending"
    )
    parser.add_argument(
        "--export", type=str,
        help="Export report to CSV file"
    )
    parser.add_argument(
        "--setup", action="store_true",
        help="Run initial setup"
    )

    args = parser.parse_args()

    # Initialize components
    tracker = ProgressTracker()

    print("\n" + "="*60)
    print("BLOG ENHANCEMENT SYSTEM")
    print("="*60)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Setup mode
    if args.setup:
        setup_blog_id()
        print("\nSetup complete. Next steps:")
        print("1. Place credentials.json in the project folder")
        print("2. Run: python main.py --fetch")
        print("3. Run: python main.py --process --limit 5")
        print("4. Review results, then run with --live to update")
        return

    # Statistics only
    if args.stats:
        show_statistics(tracker)
        return

    # Reset failed
    if args.retry_failed:
        count = tracker.reset_failed_posts()
        print(f"Reset {count} failed posts to pending")
        return

    # Export report
    if args.export:
        tracker.export_report(args.export)
        print(f"Report exported to {args.export}")
        return

    # Operations that need Blogger client
    # Use API key for reading, OAuth for writing
    use_api_key = not (args.process and args.live)
    try:
        blogger = BloggerClient(use_api_key=use_api_key)
    except FileNotFoundError as e:
        print(f"\nError: {e}")
        print("\nPlease follow these steps:")
        print("1. Go to Google Cloud Console")
        print("2. Create OAuth 2.0 credentials")
        print("3. Download as credentials.json")
        print(f"4. Place in: {config.CREDENTIALS_FILE}")
        return

    # Fetch posts
    if args.fetch:
        fetch_all_posts(blogger, tracker)
        show_statistics(tracker)

    # Process posts
    if args.process:
        enhancer = ContentEnhancer()
        dry_run = not args.live

        if not dry_run:
            print("\n⚠️  LIVE MODE - Posts will be updated on Blogger!")
            confirm = input("Type 'yes' to confirm: ")
            if confirm.lower() != "yes":
                print("Aborted.")
                return

        process_posts(blogger, enhancer, tracker, limit=args.limit, dry_run=dry_run)
        show_statistics(tracker)

    # If no action specified, show help
    if not any([args.fetch, args.process, args.stats, args.setup, args.retry_failed, args.export]):
        parser.print_help()


if __name__ == "__main__":
    main()
