"""
Progress Tracker - SQLite database for tracking post enhancement status
Tracks which posts have been processed to avoid re-enhancement
"""
import sqlite3
import logging
from datetime import datetime
from typing import List, Dict, Optional, Any
from contextlib import contextmanager

import config

logger = logging.getLogger(__name__)


class ProgressTracker:
    """Track enhancement progress using SQLite database"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or config.DATABASE_FILE
        self._init_database()

    def _init_database(self):
        """Initialize database with required tables"""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Main posts table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS posts (
                    id TEXT PRIMARY KEY,
                    title TEXT,
                    enhanced_title TEXT,
                    url TEXT,
                    publish_date TEXT,
                    original_content TEXT,
                    enhanced_content TEXT,
                    original_word_count INTEGER,
                    enhanced_word_count INTEGER,
                    status TEXT DEFAULT 'pending',
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    processed_at TIMESTAMP,
                    labels TEXT,
                    sources TEXT
                )
            """)

            # Add enhanced_title column if it doesn't exist (for existing databases)
            try:
                cursor.execute("ALTER TABLE posts ADD COLUMN enhanced_title TEXT")
            except:
                pass  # Column already exists

            # Index for faster status queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_status ON posts(status)
            """)

            # Enhancement history table (for tracking multiple attempts)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS enhancement_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id TEXT,
                    attempt_number INTEGER,
                    status TEXT,
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (post_id) REFERENCES posts(id)
                )
            """)

            # Processing statistics table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS processing_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    total_posts INTEGER,
                    processed INTEGER,
                    successful INTEGER,
                    failed INTEGER,
                    skipped INTEGER
                )
            """)

            conn.commit()
            logger.info(f"Database initialized at {self.db_path}")

    @contextmanager
    def _get_connection(self):
        """Get database connection with context manager"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def add_post(self, post: Dict[str, Any]) -> bool:
        """
        Add a post to tracking database

        Args:
            post: Blogger post data

        Returns:
            True if added, False if already exists
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Check if post already exists
            cursor.execute("SELECT id, status FROM posts WHERE id = ?", (post["id"],))
            existing = cursor.fetchone()

            if existing:
                logger.debug(f"Post {post['id']} already in database with status: {existing['status']}")
                return False

            # Calculate word count
            content = post.get("content", "")
            word_count = len(content.split()) if content else 0

            # Get labels as comma-separated string
            labels = ",".join(post.get("labels", []))

            cursor.execute("""
                INSERT INTO posts (id, title, url, publish_date, original_content,
                                   original_word_count, status, labels)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
            """, (
                post["id"],
                post.get("title", ""),
                post.get("url", ""),
                post.get("published", ""),
                content,
                word_count,
                labels
            ))

            conn.commit()
            logger.debug(f"Added post {post['id']} to database")
            return True

    def is_post_processed(self, post_id: str) -> bool:
        """Check if a post has already been successfully processed"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT status FROM posts WHERE id = ? AND status = 'completed'",
                (post_id,)
            )
            return cursor.fetchone() is not None

    def get_pending_posts(self, limit: int = None) -> List[Dict]:
        """Get all pending posts for processing"""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            query = """
                SELECT id, title, url, publish_date, original_content, labels
                FROM posts
                WHERE status = 'pending'
                ORDER BY publish_date DESC
            """
            if limit:
                query += f" LIMIT {limit}"

            cursor.execute(query)
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_failed_posts(self) -> List[Dict]:
        """Get all failed posts for retry"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, title, url, publish_date, original_content, error_message, labels
                FROM posts
                WHERE status = 'failed'
                ORDER BY processed_at DESC
            """)
            return [dict(row) for row in cursor.fetchall()]

    def mark_in_progress(self, post_id: str):
        """Mark a post as currently being processed"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE posts
                SET status = 'in_progress', processed_at = ?
                WHERE id = ?
            """, (datetime.now().isoformat(), post_id))
            conn.commit()

    def mark_completed(self, post_id: str, enhanced_content: str, enhanced_title: str = None):
        """Mark a post as successfully enhanced"""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            word_count = len(enhanced_content.split()) if enhanced_content else 0

            cursor.execute("""
                UPDATE posts
                SET status = 'completed',
                    enhanced_content = ?,
                    enhanced_title = ?,
                    enhanced_word_count = ?,
                    processed_at = ?,
                    error_message = NULL
                WHERE id = ?
            """, (enhanced_content, enhanced_title, word_count, datetime.now().isoformat(), post_id))

            # Log to history
            cursor.execute("""
                INSERT INTO enhancement_history (post_id, attempt_number, status)
                SELECT ?, COALESCE(MAX(attempt_number), 0) + 1, 'completed'
                FROM enhancement_history WHERE post_id = ?
            """, (post_id, post_id))

            conn.commit()
            logger.info(f"Post {post_id} marked as completed")

    def mark_failed(self, post_id: str, error_message: str):
        """Mark a post as failed"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE posts
                SET status = 'failed',
                    error_message = ?,
                    processed_at = ?
                WHERE id = ?
            """, (error_message, datetime.now().isoformat(), post_id))

            # Log to history
            cursor.execute("""
                INSERT INTO enhancement_history (post_id, attempt_number, status, error_message)
                SELECT ?, COALESCE(MAX(attempt_number), 0) + 1, 'failed', ?
                FROM enhancement_history WHERE post_id = ?
            """, (post_id, error_message, post_id))

            conn.commit()
            logger.warning(f"Post {post_id} marked as failed: {error_message}")

    def mark_skipped(self, post_id: str, reason: str):
        """Mark a post as skipped (won't be processed)"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE posts
                SET status = 'skipped',
                    error_message = ?,
                    processed_at = ?
                WHERE id = ?
            """, (reason, datetime.now().isoformat(), post_id))
            conn.commit()
            logger.info(f"Post {post_id} skipped: {reason}")

    def get_original_content(self, post_id: str) -> Optional[str]:
        """Get original content for rollback"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT original_content FROM posts WHERE id = ?",
                (post_id,)
            )
            row = cursor.fetchone()
            return row["original_content"] if row else None

    def get_statistics(self) -> Dict[str, int]:
        """Get processing statistics"""
        with self._get_connection() as conn:
            cursor = conn.cursor()

            stats = {}

            # Count by status
            cursor.execute("""
                SELECT status, COUNT(*) as count
                FROM posts
                GROUP BY status
            """)
            for row in cursor.fetchall():
                stats[row["status"]] = row["count"]

            # Total
            cursor.execute("SELECT COUNT(*) as total FROM posts")
            stats["total"] = cursor.fetchone()["total"]

            # Average word count improvement
            cursor.execute("""
                SELECT
                    AVG(enhanced_word_count - original_word_count) as avg_improvement,
                    AVG(original_word_count) as avg_original,
                    AVG(enhanced_word_count) as avg_enhanced
                FROM posts
                WHERE status = 'completed'
            """)
            row = cursor.fetchone()
            if row:
                stats["avg_word_improvement"] = int(row["avg_improvement"] or 0)
                stats["avg_original_words"] = int(row["avg_original"] or 0)
                stats["avg_enhanced_words"] = int(row["avg_enhanced"] or 0)

            return stats

    def reset_failed_posts(self):
        """Reset all failed posts to pending for retry"""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE posts
                SET status = 'pending', error_message = NULL
                WHERE status = 'failed'
            """)
            count = cursor.rowcount
            conn.commit()
            logger.info(f"Reset {count} failed posts to pending")
            return count

    def export_report(self, filepath: str):
        """Export processing report to CSV"""
        import csv

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, title, url, publish_date, status,
                       original_word_count, enhanced_word_count,
                       processed_at, error_message
                FROM posts
                ORDER BY processed_at DESC
            """)

            with open(filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Post ID", "Title", "URL", "Publish Date", "Status",
                    "Original Words", "Enhanced Words", "Processed At", "Error"
                ])
                for row in cursor.fetchall():
                    writer.writerow(list(row))

        logger.info(f"Report exported to {filepath}")
