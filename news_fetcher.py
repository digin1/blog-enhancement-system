"""
News Fetcher - Search for historical news context based on post date
"""
import logging
import requests
from datetime import datetime
from typing import List, Dict, Optional
from urllib.parse import quote_plus
import time
import re

logger = logging.getLogger(__name__)


class NewsFetcher:
    """Fetch historical news context for blog post enhancement"""

    def __init__(self):
        self.cache: Dict[str, str] = {}  # Cache results by date+topic
        self.rate_limit_delay = 1.0  # Seconds between requests

    def fetch_news_context(
        self,
        publish_date: str,
        title: str,
        content_snippet: str = "",
        max_results: int = 5
    ) -> str:
        """
        Fetch news context for a specific date and topic

        Args:
            publish_date: ISO date string (e.g., "2023-05-15T10:30:00+05:30")
            title: Post title to extract keywords
            content_snippet: First part of content for additional context
            max_results: Maximum news items to return

        Returns:
            Formatted string with news context
        """
        try:
            # Parse date
            date_obj = self._parse_date(publish_date)
            if not date_obj:
                logger.warning(f"Could not parse date: {publish_date}")
                return ""

            # Extract keywords from title
            keywords = self._extract_keywords(title)

            # Create cache key
            cache_key = f"{date_obj.strftime('%Y-%m')}_{'-'.join(keywords[:3])}"
            if cache_key in self.cache:
                logger.debug(f"Using cached news for {cache_key}")
                return self.cache[cache_key]

            # Build search context
            month_year = date_obj.strftime("%B %Y")
            date_str = date_obj.strftime("%Y-%m-%d")

            # Search queries to try
            search_queries = [
                f"{' '.join(keywords[:3])} news {month_year}",
                f"events {month_year}",
                f"India news {month_year}",  # Assuming Indian blog
            ]

            news_items = []

            for query in search_queries[:2]:  # Limit queries
                results = self._search_news(query, date_str)
                news_items.extend(results)
                time.sleep(self.rate_limit_delay)

                if len(news_items) >= max_results:
                    break

            # Format results
            context = self._format_news_context(news_items[:max_results], date_obj)

            # Cache the result
            self.cache[cache_key] = context

            return context

        except Exception as e:
            logger.error(f"Error fetching news context: {e}")
            return ""

    def _parse_date(self, date_string: str) -> Optional[datetime]:
        """Parse various date formats"""
        formats = [
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
        ]

        # Handle timezone offset format
        date_string = re.sub(r"(\+\d{2}):(\d{2})$", r"\1\2", date_string)

        for fmt in formats:
            try:
                return datetime.strptime(date_string, fmt)
            except ValueError:
                continue

        # Try basic parsing
        try:
            return datetime.fromisoformat(date_string.replace("Z", "+00:00"))
        except:
            pass

        return None

    def _extract_keywords(self, title: str) -> List[str]:
        """Extract meaningful keywords from title"""
        # Remove common stop words
        stop_words = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "could", "should", "may", "might", "must", "shall",
            "can", "need", "dare", "ought", "used", "to", "of", "in",
            "for", "on", "with", "at", "by", "from", "as", "into",
            "through", "during", "before", "after", "above", "below",
            "between", "under", "again", "further", "then", "once",
            "here", "there", "when", "where", "why", "how", "all",
            "each", "few", "more", "most", "other", "some", "such",
            "no", "nor", "not", "only", "own", "same", "so", "than",
            "too", "very", "just", "and", "but", "if", "or", "because",
            "until", "while", "this", "that", "these", "those", "what",
            "which", "who", "whom", "about", "it", "its"
        }

        # Clean and tokenize
        words = re.findall(r"\b[a-zA-Z]{3,}\b", title.lower())
        keywords = [w for w in words if w not in stop_words]

        return keywords

    def _search_news(self, query: str, date: str) -> List[Dict]:
        """
        Search for news using web search

        Note: This is a placeholder. In production, you could use:
        - Google Custom Search API
        - News API (newsapi.org)
        - DuckDuckGo search
        - Archive.org newspaper archives
        """
        # For now, return formatted placeholder
        # The actual search will be done by Claude Code's web search capability
        return [{
            "query": query,
            "date": date,
            "note": "Use web search for actual news"
        }]

    def _format_news_context(self, news_items: List[Dict], date: datetime) -> str:
        """Format news items into context string"""
        month_year = date.strftime("%B %Y")
        date_str = date.strftime("%d %B %Y")

        context = f"""
Time Period: {month_year}
Post Date: {date_str}

Historical Context:
- This post was published in {month_year}
- Consider events, trends, and news from this time period
- Reference relevant happenings that readers would have been aware of

Suggested Search Terms for Context:
"""
        for item in news_items:
            if "query" in item:
                context += f"- {item['query']}\n"

        return context

    def get_major_events(self, date: datetime) -> str:
        """Get major world events for a given date/month"""
        month = date.strftime("%B")
        year = date.year

        return f"""
Search for major events in {month} {year}:
- World news and events
- Technology and science developments
- Cultural and entertainment news
- Sports events
- Political developments
- Economic news
"""
