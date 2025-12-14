#!/usr/bin/env python3
"""
Fix blockquotes with double quotation marks in already-updated posts
"""
import sqlite3
import re
import logging
from blogger_client import BloggerClient
import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def fix_blockquote_content(content: str) -> str:
    """Remove quotation marks from inside blockquote tags"""
    # Pattern to match blockquote with quotes inside
    # <blockquote>"text"</blockquote> -> <blockquote>text</blockquote>
    patterns = [
        (r'<blockquote>\s*"([^"]+)"\s*</blockquote>', r'<blockquote>\1</blockquote>'),
        (r'<blockquote>\s*\'([^\']+)\'\s*</blockquote>', r'<blockquote>\1</blockquote>'),
        (r'<blockquote>\s*"([^"]+)"\s*</blockquote>', r'<blockquote>\1</blockquote>'),  # Smart quotes
        (r'<blockquote>\s*"', '<blockquote>'),  # Opening quote
        (r'"\s*</blockquote>', '</blockquote>'),  # Closing quote
    ]

    fixed = content
    for pattern, replacement in patterns:
        fixed = re.sub(pattern, replacement, fixed, flags=re.DOTALL)

    return fixed


def main():
    conn = sqlite3.connect(config.DATABASE_FILE)
    cursor = conn.cursor()

    # Find posts with double-quoted blockquotes
    cursor.execute('''
        SELECT id, title, enhanced_content
        FROM posts
        WHERE status = 'completed' AND enhanced_content IS NOT NULL
    ''')

    posts_to_fix = []
    for row in cursor.fetchall():
        post_id, title, content = row
        if content and ('<blockquote>"' in content or "<blockquote>'" in content or '<blockquote>"' in content):
            fixed_content = fix_blockquote_content(content)
            if fixed_content != content:
                posts_to_fix.append((post_id, title, fixed_content))

    if not posts_to_fix:
        print("No posts need fixing!")
        return

    print(f"\nFound {len(posts_to_fix)} posts to fix:")
    for post_id, title, _ in posts_to_fix:
        print(f"  - {title[:60]}...")

    # Initialize Blogger client with OAuth
    blogger = BloggerClient(use_api_key=False)

    print(f"\nFixing {len(posts_to_fix)} posts...")

    fixed_count = 0
    for post_id, title, fixed_content in posts_to_fix:
        try:
            # Update on Blogger
            blogger.update_post(post_id, fixed_content, dry_run=False)

            # Update in database
            cursor.execute('''
                UPDATE posts SET enhanced_content = ? WHERE id = ?
            ''', (fixed_content, post_id))
            conn.commit()

            fixed_count += 1
            logger.info(f"Fixed: {title[:50]}...")

        except Exception as e:
            logger.error(f"Error fixing {post_id}: {e}")

    print(f"\n✓ Fixed {fixed_count}/{len(posts_to_fix)} posts")
    conn.close()


if __name__ == "__main__":
    main()
