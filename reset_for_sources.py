#!/usr/bin/env python3
"""
Reset posts without Context and Sources section for reprocessing
"""
import sqlite3
import argparse
import logging
import config

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def get_posts_without_sources():
    """Get completed posts missing the Context and Sources section"""
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute('''
        SELECT id, title
        FROM posts
        WHERE status = 'completed'
        AND enhanced_content NOT LIKE '%Context and Sources%'
    ''')

    posts = cursor.fetchall()
    conn.close()
    return posts

def reset_posts(post_ids: list):
    """Reset posts to pending status for reprocessing"""
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    cursor.execute(f'''
        UPDATE posts
        SET status = 'pending',
            enhanced_content = NULL,
            enhanced_word_count = NULL,
            enhanced_title = NULL,
            processed_at = NULL
        WHERE id IN ({','.join('?' * len(post_ids))})
    ''', post_ids)

    affected = cursor.rowcount
    conn.commit()
    conn.close()
    return affected

def main():
    parser = argparse.ArgumentParser(description='Reset posts without sources for reprocessing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done')
    parser.add_argument('--limit', type=int, default=0, help='Limit number of posts to reset (0 = all)')
    args = parser.parse_args()

    posts = get_posts_without_sources()
    total = len(posts)

    if args.limit > 0:
        posts = posts[:args.limit]

    logger.info(f"Found {total} posts without 'Context and Sources' section")
    logger.info(f"Will reset {len(posts)} posts" + (" (dry run)" if args.dry_run else ""))

    if not posts:
        logger.info("No posts need resetting")
        return

    if args.dry_run:
        for post_id, title in posts[:20]:
            logger.info(f"Would reset: {title[:60]}...")
        if len(posts) > 20:
            logger.info(f"... and {len(posts) - 20} more")
        return

    post_ids = [p[0] for p in posts]
    affected = reset_posts(post_ids)

    logger.info(f"\nReset {affected} posts to 'pending' status")
    logger.info("Run smart_processor.py to reprocess them with sources")

if __name__ == "__main__":
    main()
