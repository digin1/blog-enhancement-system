#!/usr/bin/env python3
"""
Spam Comment Remover for Blogger
Identifies and removes spam comments from blog posts
"""
import argparse
import re
import sqlite3
from datetime import datetime
from typing import List, Dict
import logging

from blogger_client import BloggerClient
import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class SpamDetector:
    """Detect spam comments using various patterns"""

    def __init__(self):
        # Spam keywords (case insensitive)
        self.spam_keywords = [
            # Promotional
            "buy now", "click here", "free money", "earn money", "make money",
            "work from home", "online casino", "betting", "gambling",
            "viagra", "cialis", "pharmacy", "pills", "medication",
            "weight loss", "lose weight", "diet pills",
            "crypto", "bitcoin", "investment opportunity", "forex",
            "seo services", "web design", "marketing services",

            # Scam patterns
            "congratulations you won", "you have been selected",
            "claim your prize", "lottery winner", "million dollars",
            "nigerian prince", "inheritance", "beneficiary",

            # Adult content
            "xxx", "porn", "sex", "dating site", "hot girls", "singles",

            # Generic spam
            "check out my", "visit my website", "follow me",
            "subscribe to my", "check my profile",
            "nice post visit", "great article check",
        ]

        # Spam URL patterns
        self.spam_url_patterns = [
            r"bit\.ly", r"tinyurl", r"goo\.gl", r"t\.co",  # URL shorteners
            r"\.ru/", r"\.cn/", r"\.tk/", r"\.ml/",  # Suspicious TLDs
            r"casino", r"poker", r"betting", r"slot",
            r"pharmacy", r"pills", r"viagra",
            r"replica", r"cheap.*buy",
        ]

        # Suspicious patterns
        self.suspicious_patterns = [
            r"(.)\1{5,}",  # Repeated characters (aaaaaaa)
            r"[A-Z]{10,}",  # All caps words
            r"https?://\S+\s*https?://\S+",  # Multiple URLs
            r"\$\d+[,\d]*\s*(per|a)\s*(day|week|month|hour)",  # Money promises
            r"call\s*\+?\d{10,}",  # Phone numbers
            r"whatsapp\s*\+?\d+",  # WhatsApp spam
        ]

        # Compile patterns
        self.compiled_url_patterns = [re.compile(p, re.I) for p in self.spam_url_patterns]
        self.compiled_suspicious = [re.compile(p, re.I) for p in self.suspicious_patterns]

    def is_spam(self, comment: Dict) -> tuple:
        """
        Check if a comment is spam
        Returns (is_spam: bool, reason: str, score: int)
        """
        content = comment.get("content", "").lower()
        author = comment.get("author", {}).get("displayName", "").lower()

        score = 0
        reasons = []

        # Check spam keywords
        for keyword in self.spam_keywords:
            if keyword in content:
                score += 20
                reasons.append(f"keyword: {keyword}")
                if score >= 50:
                    break

        # Check URL patterns
        for pattern in self.compiled_url_patterns:
            if pattern.search(content):
                score += 30
                reasons.append(f"spam URL pattern")
                break

        # Check suspicious patterns
        for pattern in self.compiled_suspicious:
            if pattern.search(content):
                score += 25
                reasons.append("suspicious pattern")
                break

        # Check for too many URLs
        url_count = len(re.findall(r"https?://", content))
        if url_count > 3:
            score += 20
            reasons.append(f"{url_count} URLs")

        # Very short generic comments
        if len(content) < 20 and any(word in content for word in ["nice", "good", "great", "awesome", "thanks"]):
            # Check if it has a URL - then it's likely spam
            if "http" in content:
                score += 40
                reasons.append("short comment with URL")

        # Anonymous or suspicious author names
        suspicious_names = ["admin", "guest", "anonymous", "user", "test"]
        if any(name in author for name in suspicious_names):
            score += 10
            reasons.append("suspicious author name")

        # Check for non-English characters mixed with spam keywords
        if re.search(r"[^\x00-\x7F]", content) and any(kw in content for kw in ["http", "www", ".com"]):
            score += 15
            reasons.append("mixed script with URL")

        is_spam = score >= 50
        reason = "; ".join(reasons[:3]) if reasons else "clean"

        return is_spam, reason, score


class SpamRemover:
    """Remove spam comments from Blogger"""

    def __init__(self, dry_run: bool = True):
        self.blogger = BloggerClient(use_api_key=False)  # Need OAuth for deletion
        self.detector = SpamDetector()
        self.dry_run = dry_run
        self.db_path = config.DATABASE_FILE.replace(".db", "_spam.db")
        self._init_db()

    def _init_db(self):
        """Initialize spam tracking database"""
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS spam_comments (
                id TEXT PRIMARY KEY,
                post_id TEXT,
                author TEXT,
                content TEXT,
                spam_score INTEGER,
                reason TEXT,
                status TEXT DEFAULT 'pending',
                detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                deleted_at TIMESTAMP
            )
        """)
        conn.commit()
        conn.close()

    def fetch_comments(self, post_id: str = None) -> List[Dict]:
        """Fetch comments from blog or specific post"""
        try:
            service = self.blogger.service

            if post_id:
                # Fetch comments for specific post
                request = service.comments().list(
                    blogId=config.BLOG_ID,
                    postId=post_id,
                    maxResults=500,
                    status="LIVE"
                )
            else:
                # Fetch all comments from blog
                request = service.comments().listByBlog(
                    blogId=config.BLOG_ID,
                    maxResults=500,
                    status="LIVE"
                )

            comments = []
            while request:
                response = request.execute()
                comments.extend(response.get("items", []))
                request = service.comments().listByBlog_next(request, response)
                if not request:
                    break

            logger.info(f"Fetched {len(comments)} comments")
            return comments

        except Exception as e:
            logger.error(f"Error fetching comments: {e}")
            return []

    def scan_for_spam(self, comments: List[Dict]) -> List[Dict]:
        """Scan comments and identify spam"""
        spam_comments = []

        for comment in comments:
            is_spam, reason, score = self.detector.is_spam(comment)

            if is_spam:
                spam_comment = {
                    "id": comment.get("id"),
                    "post_id": comment.get("post", {}).get("id"),
                    "author": comment.get("author", {}).get("displayName", "Unknown"),
                    "content": comment.get("content", "")[:500],
                    "published": comment.get("published"),
                    "score": score,
                    "reason": reason
                }
                spam_comments.append(spam_comment)

                # Save to database
                self._save_spam(spam_comment)

        logger.info(f"Found {len(spam_comments)} spam comments")
        return spam_comments

    def _save_spam(self, spam: Dict):
        """Save spam comment to database"""
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT OR REPLACE INTO spam_comments
            (id, post_id, author, content, spam_score, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
        """, (
            spam["id"],
            spam["post_id"],
            spam["author"],
            spam["content"],
            spam["score"],
            spam["reason"]
        ))
        conn.commit()
        conn.close()

    def delete_comment(self, post_id: str, comment_id: str) -> bool:
        """Delete a spam comment"""
        if self.dry_run:
            logger.info(f"[DRY RUN] Would delete comment {comment_id}")
            return True

        try:
            service = self.blogger.service
            service.comments().delete(
                blogId=config.BLOG_ID,
                postId=post_id,
                commentId=comment_id
            ).execute()

            # Update database
            conn = sqlite3.connect(self.db_path)
            conn.execute("""
                UPDATE spam_comments
                SET status = 'deleted', deleted_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (comment_id,))
            conn.commit()
            conn.close()

            logger.info(f"Deleted comment {comment_id}")
            return True

        except Exception as e:
            logger.error(f"Error deleting comment {comment_id}: {e}")
            return False

    def delete_all_spam(self, spam_comments: List[Dict]) -> Dict:
        """Delete all identified spam comments"""
        results = {"deleted": 0, "failed": 0}

        for spam in spam_comments:
            if self.delete_comment(spam["post_id"], spam["id"]):
                results["deleted"] += 1
            else:
                results["failed"] += 1

        return results

    def get_pending_spam(self) -> List[Dict]:
        """Get pending spam comments from database"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM spam_comments
            WHERE status = 'pending'
            ORDER BY spam_score DESC
        """)

        results = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return results

    def get_stats(self) -> Dict:
        """Get spam removal statistics"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM spam_comments WHERE status = 'pending'")
        pending = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM spam_comments WHERE status = 'deleted'")
        deleted = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM spam_comments")
        total = cursor.fetchone()[0]

        conn.close()

        return {"pending": pending, "deleted": deleted, "total": total}


def print_spam_list(spam_comments: List[Dict]):
    """Pretty print spam comments"""
    print(f"\n{'='*70}")
    print(f"🚫 SPAM COMMENTS DETECTED: {len(spam_comments)}")
    print(f"{'='*70}\n")

    for i, spam in enumerate(spam_comments, 1):
        print(f"{i}. Score: {spam['score']} | Author: {spam['author']}")
        print(f"   Reason: {spam['reason']}")
        content_preview = spam['content'][:100].replace('\n', ' ')
        print(f"   Content: {content_preview}...")
        print(f"   ID: {spam['id']}")
        print("-" * 70)


def main():
    parser = argparse.ArgumentParser(description="Spam Comment Remover")
    parser.add_argument("--scan", action="store_true", help="Scan for spam comments")
    parser.add_argument("--delete", action="store_true", help="Delete detected spam")
    parser.add_argument("--live", action="store_true", help="Actually delete (not dry run)")
    parser.add_argument("--post", type=str, help="Scan specific post ID")
    parser.add_argument("--stats", action="store_true", help="Show spam statistics")
    parser.add_argument("--list", action="store_true", help="List pending spam")
    parser.add_argument("--threshold", type=int, default=50, help="Spam score threshold (default: 50)")

    args = parser.parse_args()

    remover = SpamRemover(dry_run=not args.live)

    if args.stats:
        stats = remover.get_stats()
        print(f"\n📊 Spam Statistics:")
        print(f"   Pending: {stats['pending']}")
        print(f"   Deleted: {stats['deleted']}")
        print(f"   Total:   {stats['total']}")
        return

    if args.list:
        pending = remover.get_pending_spam()
        print_spam_list(pending)
        return

    if args.scan:
        print("🔍 Scanning for spam comments...")
        comments = remover.fetch_comments(post_id=args.post)
        spam = remover.scan_for_spam(comments)
        print_spam_list(spam)

        if spam and not args.delete:
            print(f"\n💡 To delete these comments, run:")
            print(f"   python spam_remover.py --delete --live")

    if args.delete:
        pending = remover.get_pending_spam()

        if not pending:
            print("✅ No pending spam comments to delete")
            return

        print(f"\n🗑️  Deleting {len(pending)} spam comments...")

        if not args.live:
            print("   (DRY RUN - use --live to actually delete)")

        results = remover.delete_all_spam(pending)

        print(f"\n✅ Results:")
        print(f"   Deleted: {results['deleted']}")
        print(f"   Failed:  {results['failed']}")


if __name__ == "__main__":
    main()
