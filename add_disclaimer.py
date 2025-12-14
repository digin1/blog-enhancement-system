#!/usr/bin/env python3
"""
Add disclaimer to already-enhanced posts and push updates to Blogger
"""
import sqlite3
import argparse
import logging
from blogger_client import BloggerClient
import config

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DISCLAIMER = """
<hr style="margin-top: 40px; margin-bottom: 20px; border: none; border-top: 1px solid #ccc;">
<div style="background-color: #f9f9f9; border-left: 4px solid #0066cc; padding: 15px; margin-top: 20px; font-size: 0.9em; color: #555;">
<p><strong>Editorial Notice:</strong> This article was written to provide historical context and narrative insight into Valentino Rossi's career beyond race results. Information is based on publicly available records and editorial interpretation.</p>
<p><em>AI-assisted content:</em> This article was enhanced using AI writing tools. Content has been curated and compiled from multiple web resources, official race records, and historical archives to provide comprehensive coverage of the topic.</p>
</div>
"""

def get_completed_posts_without_disclaimer():
    """Get all completed posts that don't have the disclaimer yet"""
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    # Find posts that are completed but don't have the disclaimer
    cursor.execute('''
        SELECT id, title, enhanced_content, enhanced_title
        FROM posts
        WHERE status = 'completed'
        AND enhanced_content IS NOT NULL
        AND enhanced_content NOT LIKE '%Editorial Notice:%'
    ''')

    posts = cursor.fetchall()
    conn.close()
    return posts

def update_post_in_db(post_id: str, new_content: str):
    """Update the enhanced content in database"""
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE posts SET enhanced_content = ? WHERE id = ?
    ''', (new_content, post_id))
    conn.commit()
    conn.close()

def main():
    parser = argparse.ArgumentParser(description='Add disclaimer to enhanced posts')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done without making changes')
    parser.add_argument('--limit', type=int, default=0, help='Limit number of posts to process (0 = all)')
    args = parser.parse_args()

    posts = get_completed_posts_without_disclaimer()
    total = len(posts)

    if args.limit > 0:
        posts = posts[:args.limit]

    logger.info(f"Found {total} completed posts without disclaimer")
    logger.info(f"Processing {len(posts)} posts" + (" (dry run)" if args.dry_run else ""))

    if not posts:
        logger.info("No posts need updating")
        return

    if args.dry_run:
        for post_id, title, _, _ in posts:
            logger.info(f"Would update: {title[:50]}...")
        return

    # Initialize Blogger client with OAuth (write access)
    client = BloggerClient(use_api_key=False)

    success = 0
    failed = 0

    for i, (post_id, title, enhanced_content, enhanced_title) in enumerate(posts, 1):
        try:
            logger.info(f"[{i}/{len(posts)}] Updating: {title[:50]}...")

            # Add disclaimer to content
            new_content = enhanced_content + DISCLAIMER

            # Update in database
            update_post_in_db(post_id, new_content)

            # Push to Blogger
            client.update_post(
                post_id=post_id,
                title=enhanced_title or title,
                content=new_content
            )

            success += 1
            logger.info(f"  ✓ Updated successfully")

        except Exception as e:
            failed += 1
            logger.error(f"  ✗ Failed: {e}")

    logger.info(f"\nComplete: {success} updated, {failed} failed")

if __name__ == "__main__":
    main()
