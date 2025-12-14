#!/usr/bin/env python3
"""
Rollback Script - Restore original content for enhanced posts
"""
import argparse
import logging
import sys

import config
from blogger_client import BloggerClient
from progress_tracker import ProgressTracker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def rollback_post(blogger: BloggerClient, tracker: ProgressTracker, post_id: str):
    """Rollback a single post to original content"""
    original = tracker.get_original_content(post_id)

    if not original:
        logger.error(f"No original content found for post {post_id}")
        return False

    try:
        blogger.update_post(post_id, original)
        logger.info(f"Successfully rolled back post {post_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to rollback post {post_id}: {e}")
        return False


def rollback_all(blogger: BloggerClient, tracker: ProgressTracker):
    """Rollback all completed posts to original content"""
    with tracker._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, title FROM posts
            WHERE status = 'completed' AND original_content IS NOT NULL
        """)
        posts = cursor.fetchall()

    total = len(posts)
    if total == 0:
        print("No completed posts to rollback")
        return

    print(f"\n⚠️  WARNING: This will rollback {total} posts to original content!")
    confirm = input("Type 'ROLLBACK' to confirm: ")

    if confirm != "ROLLBACK":
        print("Aborted.")
        return

    success = 0
    failed = 0

    for post in posts:
        post_id = post["id"]
        title = post["title"]
        print(f"Rolling back: {title[:50]}...")

        if rollback_post(blogger, tracker, post_id):
            success += 1
            # Update status back to pending
            with tracker._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE posts
                    SET status = 'pending', enhanced_content = NULL
                    WHERE id = ?
                """, (post_id,))
                conn.commit()
        else:
            failed += 1

    print(f"\nRollback complete: {success} successful, {failed} failed")


def list_completed(tracker: ProgressTracker):
    """List all completed posts"""
    with tracker._get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, title, processed_at, original_word_count, enhanced_word_count
            FROM posts
            WHERE status = 'completed'
            ORDER BY processed_at DESC
        """)
        posts = cursor.fetchall()

    if not posts:
        print("No completed posts found")
        return

    print(f"\n{'ID':<20} {'Title':<40} {'Original':<10} {'Enhanced':<10}")
    print("-" * 80)

    for post in posts:
        title = post["title"][:37] + "..." if len(post["title"]) > 40 else post["title"]
        print(f"{post['id']:<20} {title:<40} {post['original_word_count']:<10} {post['enhanced_word_count']:<10}")

    print(f"\nTotal: {len(posts)} completed posts")


def main():
    parser = argparse.ArgumentParser(
        description="Rollback enhanced blog posts to original content"
    )
    parser.add_argument(
        "--post-id", type=str,
        help="Rollback a specific post by ID"
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Rollback all completed posts"
    )
    parser.add_argument(
        "--list", action="store_true",
        help="List all completed posts"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would be rolled back without making changes"
    )

    args = parser.parse_args()

    tracker = ProgressTracker()

    if args.list:
        list_completed(tracker)
        return

    if args.dry_run:
        print("DRY RUN MODE - No changes will be made")
        config.DRY_RUN = True

    blogger = BloggerClient()

    if args.post_id:
        rollback_post(blogger, tracker, args.post_id)
    elif args.all:
        rollback_all(blogger, tracker)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
