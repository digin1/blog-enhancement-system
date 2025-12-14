#!/usr/bin/env python3
"""
Post Agent - Track and manage blog post enhancement status
Provides real-time visibility into post processing
"""
import argparse
import sqlite3
from datetime import datetime
from typing import List, Dict, Optional
import config


class PostAgent:
    """Agent for tracking and managing blog posts"""

    def __init__(self):
        self.conn = sqlite3.connect(config.DATABASE_FILE)
        self.conn.row_factory = sqlite3.Row

    def get_status_summary(self) -> Dict:
        """Get summary of all post statuses"""
        cursor = self.conn.cursor()

        summary = {
            "total": 0,
            "pending": 0,
            "in_progress": 0,
            "completed": 0,
            "failed": 0,
            "skipped": 0
        }

        cursor.execute("SELECT status, COUNT(*) as count FROM posts GROUP BY status")
        for row in cursor.fetchall():
            summary[row["status"]] = row["count"]
            summary["total"] += row["count"]

        # Get word count stats
        cursor.execute("""
            SELECT
                AVG(original_word_count) as avg_original,
                AVG(enhanced_word_count) as avg_enhanced,
                SUM(enhanced_word_count - original_word_count) as total_improvement
            FROM posts WHERE status = 'completed'
        """)
        row = cursor.fetchone()
        if row:
            summary["avg_original_words"] = int(row["avg_original"] or 0)
            summary["avg_enhanced_words"] = int(row["avg_enhanced"] or 0)
            summary["total_word_improvement"] = int(row["total_improvement"] or 0)

        return summary

    def list_posts(self, status: str = None, limit: int = 20) -> List[Dict]:
        """List posts with optional status filter"""
        cursor = self.conn.cursor()

        query = """
            SELECT id, title, enhanced_title, status, original_word_count,
                   enhanced_word_count, processed_at, error_message, sources
            FROM posts
        """
        params = []

        if status:
            query += " WHERE status = ?"
            params.append(status)

        query += " ORDER BY processed_at DESC NULLS LAST LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]

    def get_post_details(self, post_id: str) -> Optional[Dict]:
        """Get detailed information about a specific post"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT * FROM posts WHERE id = ?
        """, (post_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    def get_recent_completions(self, limit: int = 10) -> List[Dict]:
        """Get recently completed posts"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, title, enhanced_title, original_word_count, enhanced_word_count, processed_at
            FROM posts
            WHERE status = 'completed'
            ORDER BY processed_at DESC
            LIMIT ?
        """, (limit,))
        return [dict(row) for row in cursor.fetchall()]

    def get_failed_posts(self) -> List[Dict]:
        """Get all failed posts with error messages"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, title, error_message, processed_at
            FROM posts
            WHERE status = 'failed'
            ORDER BY processed_at DESC
        """)
        return [dict(row) for row in cursor.fetchall()]

    def search_posts(self, query: str) -> List[Dict]:
        """Search posts by title"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, title, enhanced_title, status, processed_at
            FROM posts
            WHERE title LIKE ? OR enhanced_title LIKE ?
            LIMIT 20
        """, (f"%{query}%", f"%{query}%"))
        return [dict(row) for row in cursor.fetchall()]

    def get_processing_history(self, hours: int = 24) -> List[Dict]:
        """Get processing history for the last N hours"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT
                strftime('%Y-%m-%d %H:00', processed_at) as hour,
                COUNT(*) as count,
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as successful,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed
            FROM posts
            WHERE processed_at > datetime('now', ?)
            GROUP BY hour
            ORDER BY hour DESC
        """, (f"-{hours} hours",))
        return [dict(row) for row in cursor.fetchall()]

    def close(self):
        self.conn.close()


def print_status_dashboard(agent: PostAgent):
    """Print a nice dashboard of post statuses"""
    summary = agent.get_status_summary()

    print("\n" + "=" * 70)
    print("📊 BLOG POST ENHANCEMENT DASHBOARD")
    print("=" * 70)

    # Status bars
    total = summary["total"] or 1
    completed_pct = (summary["completed"] / total) * 100
    pending_pct = (summary["pending"] / total) * 100

    print(f"\n📈 Progress: {summary['completed']}/{summary['total']} ({completed_pct:.1f}%)")

    # Visual progress bar
    bar_width = 50
    completed_bars = int((summary["completed"] / total) * bar_width)
    print(f"   [{'█' * completed_bars}{'░' * (bar_width - completed_bars)}]")

    print(f"\n📋 Status Breakdown:")
    print(f"   ✅ Completed:   {summary['completed']:>5}")
    print(f"   ⏳ Pending:     {summary['pending']:>5}")
    print(f"   🔄 In Progress: {summary['in_progress']:>5}")
    print(f"   ❌ Failed:      {summary['failed']:>5}")
    print(f"   ⏭️  Skipped:     {summary['skipped']:>5}")

    print(f"\n📝 Word Count Stats:")
    print(f"   Avg Original:    {summary.get('avg_original_words', 0):>6} words")
    print(f"   Avg Enhanced:    {summary.get('avg_enhanced_words', 0):>6} words")
    print(f"   Total Added:     {summary.get('total_word_improvement', 0):>6} words")

    print("=" * 70)


def print_post_list(posts: List[Dict], title: str = "Posts"):
    """Print a formatted list of posts"""
    print(f"\n📑 {title}")
    print("-" * 70)

    if not posts:
        print("   No posts found.")
        return

    for post in posts:
        status_icon = {
            "completed": "✅",
            "pending": "⏳",
            "in_progress": "🔄",
            "failed": "❌",
            "skipped": "⏭️"
        }.get(post.get("status", ""), "❓")

        title_display = post.get("title", "")[:50]
        enhanced_title = post.get("enhanced_title")

        print(f"   {status_icon} {title_display}...")

        if enhanced_title and enhanced_title != post.get("title"):
            print(f"      → {enhanced_title[:50]}...")

        if post.get("original_word_count") and post.get("enhanced_word_count"):
            print(f"      📊 {post['original_word_count']} → {post['enhanced_word_count']} words")

        if post.get("error_message"):
            print(f"      ⚠️  {post['error_message'][:60]}")

        if post.get("sources"):
            print(f"      🔗 Sources: {post['sources'][:60]}")

        print()


def main():
    parser = argparse.ArgumentParser(description="Blog Post Enhancement Agent")
    parser.add_argument("--status", "-s", action="store_true", help="Show status dashboard")
    parser.add_argument("--list", "-l", choices=["all", "pending", "completed", "failed", "skipped"],
                        help="List posts by status")
    parser.add_argument("--recent", "-r", type=int, metavar="N", help="Show N recent completions")
    parser.add_argument("--failed", "-f", action="store_true", help="Show failed posts")
    parser.add_argument("--search", "-q", type=str, metavar="QUERY", help="Search posts by title")
    parser.add_argument("--history", "-H", type=int, metavar="HOURS", help="Show processing history")
    parser.add_argument("--post", "-p", type=str, metavar="ID", help="Show details for specific post")
    parser.add_argument("--limit", type=int, default=20, help="Limit number of results")

    args = parser.parse_args()

    agent = PostAgent()

    try:
        if args.status or not any([args.list, args.recent, args.failed, args.search, args.history, args.post]):
            print_status_dashboard(agent)

        if args.list:
            status = None if args.list == "all" else args.list
            posts = agent.list_posts(status=status, limit=args.limit)
            print_post_list(posts, f"{args.list.upper()} Posts")

        if args.recent:
            posts = agent.get_recent_completions(limit=args.recent)
            print_post_list(posts, f"Recent {args.recent} Completions")

        if args.failed:
            posts = agent.get_failed_posts()
            print_post_list(posts, "Failed Posts")

        if args.search:
            posts = agent.search_posts(args.search)
            print_post_list(posts, f"Search Results for '{args.search}'")

        if args.history:
            history = agent.get_processing_history(hours=args.history)
            print(f"\n📅 Processing History (Last {args.history} hours)")
            print("-" * 50)
            for h in history:
                print(f"   {h['hour']}: {h['successful']} completed, {h['failed']} failed")

        if args.post:
            post = agent.get_post_details(args.post)
            if post:
                print(f"\n📄 Post Details: {post['id']}")
                print("-" * 70)
                print(f"   Title:          {post['title']}")
                if post.get('enhanced_title'):
                    print(f"   Enhanced Title: {post['enhanced_title']}")
                print(f"   Status:         {post['status']}")
                print(f"   URL:            {post['url']}")
                print(f"   Published:      {post['publish_date']}")
                print(f"   Original Words: {post['original_word_count']}")
                print(f"   Enhanced Words: {post['enhanced_word_count']}")
                if post.get('error_message'):
                    print(f"   Error:          {post['error_message']}")
                if post.get('sources'):
                    print(f"   Sources:        {post['sources']}")
            else:
                print(f"Post {args.post} not found")

    finally:
        agent.close()


if __name__ == "__main__":
    main()
