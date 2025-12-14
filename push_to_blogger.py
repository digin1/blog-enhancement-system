#!/usr/bin/env python3
"""
Push enhanced content (with disclaimer) to Blogger
Only pushes posts that haven't been successfully pushed yet
"""
import sqlite3
import argparse
import logging
import time
import os
from blogger_client import BloggerClient
import config

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

PUSHED_TRACKER_FILE = "pushed_disclaimer.txt"

def load_pushed_ids():
    """Load set of post IDs that have been successfully pushed"""
    if not os.path.exists(PUSHED_TRACKER_FILE):
        return set()
    with open(PUSHED_TRACKER_FILE, 'r') as f:
        return set(line.strip() for line in f if line.strip())

def save_pushed_id(post_id: str):
    """Append a successfully pushed post ID to tracker"""
    with open(PUSHED_TRACKER_FILE, 'a') as f:
        f.write(f"{post_id}\n")

def get_posts_needing_push():
    """Get posts with disclaimer in DB that haven't been pushed yet"""
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute('''
        SELECT id, title, enhanced_content, enhanced_title
        FROM posts
        WHERE status = 'completed'
        AND enhanced_content IS NOT NULL
        AND enhanced_content LIKE '%Editorial Notice:%'
    ''')

    all_posts = cursor.fetchall()
    conn.close()

    # Filter out already pushed posts
    pushed_ids = load_pushed_ids()
    posts_to_push = [p for p in all_posts if p[0] not in pushed_ids]

    logger.info(f"Total with disclaimer: {len(all_posts)}, Already pushed: {len(pushed_ids)}, Need to push: {len(posts_to_push)}")
    return posts_to_push

def main():
    parser = argparse.ArgumentParser(description='Push disclaimer updates to Blogger')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done')
    parser.add_argument('--limit', type=int, default=0, help='Limit number of posts (0 = all)')
    parser.add_argument('--delay', type=float, default=1.5, help='Delay between requests (seconds)')
    parser.add_argument('--reset', action='store_true', help='Reset tracker and push all posts again')
    args = parser.parse_args()

    if args.reset and os.path.exists(PUSHED_TRACKER_FILE):
        os.remove(PUSHED_TRACKER_FILE)
        logger.info("Reset tracker file")

    posts = get_posts_needing_push()

    if args.limit > 0:
        posts = posts[:args.limit]

    logger.info(f"Processing {len(posts)} posts" + (" (dry run)" if args.dry_run else ""))

    if not posts:
        logger.info("No posts need pushing")
        return

    if args.dry_run:
        for post_id, title, _, _ in posts:
            logger.info(f"Would push: {title[:50]}...")
        return

    # Initialize Blogger client with OAuth (write access)
    client = BloggerClient(use_api_key=False)

    success = 0
    failed = 0

    for i, (post_id, title, enhanced_content, enhanced_title) in enumerate(posts, 1):
        try:
            logger.info(f"[{i}/{len(posts)}] Pushing: {title[:50]}...")

            # Push to Blogger
            client.update_post(
                post_id=post_id,
                title=enhanced_title or title,
                content=enhanced_content
            )

            # Track successful push
            save_pushed_id(post_id)
            success += 1
            logger.info(f"  ✓ Pushed successfully")

            # Rate limiting delay
            if i < len(posts):
                time.sleep(args.delay)

        except Exception as e:
            failed += 1
            logger.error(f"  ✗ Failed: {e}")

    logger.info(f"\nComplete: {success} pushed, {failed} failed")

if __name__ == "__main__":
    main()
