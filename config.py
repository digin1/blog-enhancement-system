"""
Configuration for Blog Enhancement System
Loads settings from environment variables (.env file)
"""
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Blog Configuration
BLOG_ID = os.getenv("BLOGGER_BLOG_ID", "")
BLOG_URL = os.getenv("BLOG_URL", "")
API_KEY = os.getenv("BLOGGER_API_KEY", "")

# AI Provider Configuration
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai")  # "claude", "openai", or "gemini"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_SEARCH_MODEL = os.getenv("OPENAI_SEARCH_MODEL", "gpt-4o-mini-search-preview")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
DATABASE_FILE = os.path.join(BASE_DIR, "progress.db")
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "enhancement.log")

# API Scopes
BLOGGER_SCOPES = ["https://www.googleapis.com/auth/blogger"]

# Processing Configuration
DRY_RUN = False  # Set to True to preview changes without updating posts
BATCH_SIZE = 50  # Posts to process per batch
DELAY_BETWEEN_POSTS = 2  # Seconds between API calls
MAX_RETRIES = 3  # Retry failed posts

# Enhancement Settings
MIN_CONTENT_LENGTH = 5  # Minimum words to process
MAX_CONTENT_LENGTH = 50000  # Skip extremely long posts

# Logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")  # DEBUG, INFO, WARNING, ERROR

# Ensure logs directory exists
os.makedirs(LOG_DIR, exist_ok=True)
