"""
Blogger API Client with API Key (read) and OAuth (write)
"""
import os
import logging
from typing import Optional, List, Dict, Any
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

import config

logger = logging.getLogger(__name__)


class BloggerClient:
    """Client for interacting with Blogger API v3"""

    def __init__(self, use_api_key: bool = True):
        self.service = None
        self.blog_id = config.BLOG_ID
        self.use_api_key = use_api_key
        self._authenticate()

    def _authenticate(self):
        """Authenticate with API Key (for reading) or OAuth (for writing)"""

        if self.use_api_key and config.API_KEY:
            # Use API key for read-only operations
            logger.info("Using API Key authentication (read-only mode)")
            self.service = build("blogger", "v3", developerKey=config.API_KEY)
            logger.info("Blogger API client initialized with API key")
            return

        # Fall back to OAuth for write operations
        creds = None

        # Load existing token
        if os.path.exists(config.TOKEN_FILE):
            creds = Credentials.from_authorized_user_file(
                config.TOKEN_FILE, config.BLOGGER_SCOPES
            )

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing expired credentials...")
                creds.refresh(Request())
            else:
                if not os.path.exists(config.CREDENTIALS_FILE):
                    raise FileNotFoundError(
                        f"credentials.json not found at {config.CREDENTIALS_FILE}\n"
                        "Please download OAuth credentials from Google Cloud Console."
                    )
                logger.info("Starting OAuth flow...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    config.CREDENTIALS_FILE, config.BLOGGER_SCOPES
                )
                print("\n" + "="*60)
                print("GOOGLE AUTHENTICATION REQUIRED")
                print("="*60)
                creds = flow.run_local_server(
                    port=8080,
                    open_browser=True,
                    success_message="Authentication successful! You can close this window."
                )

            # Save credentials
            with open(config.TOKEN_FILE, "w") as token:
                token.write(creds.to_json())
            logger.info(f"Credentials saved to {config.TOKEN_FILE}")

        self.service = build("blogger", "v3", credentials=creds)
        logger.info("Blogger API client authenticated with OAuth")

    def get_blog_info(self) -> Dict[str, Any]:
        """Get blog information"""
        try:
            blog = self.service.blogs().getByUrl(url=config.BLOG_URL).execute()
            self.blog_id = blog["id"]
            logger.info(f"Blog ID: {self.blog_id}, Name: {blog.get('name')}")
            return blog
        except HttpError as e:
            logger.error(f"Failed to get blog info: {e}")
            raise

    def get_all_posts(self, status: str = "LIVE") -> List[Dict[str, Any]]:
        """
        Fetch all posts from the blog with pagination

        Args:
            status: Post status filter (live, draft, scheduled)

        Returns:
            List of all posts
        """
        all_posts = []
        page_token = None

        if not self.blog_id:
            self.get_blog_info()

        logger.info(f"Fetching all posts from blog {self.blog_id}...")

        while True:
            try:
                request = self.service.posts().list(
                    blogId=self.blog_id,
                    status=status,
                    maxResults=500,  # Maximum allowed
                    pageToken=page_token,
                    fetchBodies=True,
                    fetchImages=True
                )
                response = request.execute()

                posts = response.get("items", [])
                all_posts.extend(posts)
                logger.info(f"Fetched {len(posts)} posts (total: {len(all_posts)})")

                page_token = response.get("nextPageToken")
                if not page_token:
                    break

            except HttpError as e:
                logger.error(f"Error fetching posts: {e}")
                raise

        logger.info(f"Total posts fetched: {len(all_posts)}")
        return all_posts

    def get_post(self, post_id: str) -> Dict[str, Any]:
        """Get a single post by ID"""
        try:
            if not self.blog_id:
                self.get_blog_info()

            post = self.service.posts().get(
                blogId=self.blog_id,
                postId=post_id,
                fetchBody=True,
                fetchImages=True
            ).execute()
            return post
        except HttpError as e:
            logger.error(f"Error fetching post {post_id}: {e}")
            raise

    def update_post(
        self,
        post_id: str,
        content: str,
        title: Optional[str] = None,
        labels: Optional[List[str]] = None,
        dry_run: bool = None
    ) -> Dict[str, Any]:
        """
        Update a post's content

        Args:
            post_id: The post ID to update
            content: New HTML content
            title: Optional new title
            labels: Optional labels to set
            dry_run: Override config.DRY_RUN if specified

        Returns:
            Updated post data
        """
        is_dry_run = dry_run if dry_run is not None else config.DRY_RUN
        if is_dry_run:
            logger.info(f"[DRY RUN] Would update post {post_id}")
            return {"id": post_id, "dry_run": True}

        try:
            if not self.blog_id:
                self.get_blog_info()

            body = {"content": content}
            if title:
                body["title"] = title
            if labels:
                body["labels"] = labels

            updated = self.service.posts().patch(
                blogId=self.blog_id,
                postId=post_id,
                body=body
            ).execute()

            logger.info(f"Successfully updated post {post_id}")
            return updated

        except HttpError as e:
            logger.error(f"Error updating post {post_id}: {e}")
            raise

    def revert_post(self, post_id: str, original_content: str) -> Dict[str, Any]:
        """Revert a post to its original content"""
        logger.info(f"Reverting post {post_id} to original content")
        return self.update_post(post_id, original_content)
