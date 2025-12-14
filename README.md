# Blog Enhancement System

AI-powered blog post enhancement system for Blogger. Automatically enhances blog posts with improved content, SEO optimization, and proper structure using Claude, OpenAI, or Google Gemini.

## Features

- **Multi-AI Provider Support**: Use Claude, OpenAI (GPT-4), or Google Gemini
- **Web Search Integration**: Fetches historical context for posts using OpenAI's search
- **Smart Processing**: Auto-throttling parallel processor with rate limit handling
- **Image Preservation**: Maintains all original images during enhancement
- **SEO Optimization**: Generates SEO-friendly titles and structured content
- **Progress Tracking**: SQLite database tracks processing status
- **Blogger API Integration**: Direct read/write to Blogger via API
- **Spam Removal**: Built-in spam comment detection and removal
- **Rollback Support**: Revert posts to original content if needed

## Requirements

- Python 3.8+
- Blogger blog with API access
- API key from at least one AI provider:
  - OpenAI API key, or
  - Google Gemini API key, or
  - Claude CLI installed and authenticated

## Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/blog-enhancement-system.git
   cd blog-enhancement-system
   ```

2. **Create virtual environment**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment**
   ```bash
   cp .env.example .env
   # Edit .env with your API keys and settings
   ```

5. **Set up Google OAuth (for write operations)**
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project or select existing
   - Enable the Blogger API v3
   - Create OAuth 2.0 credentials (Desktop application)
   - Download the JSON file and save as `credentials.json`

## Configuration

Edit `.env` file with your settings:

```env
# AI Provider (claude, openai, or gemini)
AI_PROVIDER=openai

# OpenAI
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini

# Blogger
BLOGGER_BLOG_ID=your_blog_id
BLOGGER_API_KEY=your_api_key
```

See `.env.example` for all available options.

## Usage

### Fetch Posts from Blogger
```bash
python main.py --fetch
```

### Process Posts with AI Enhancement
```bash
# Using OpenAI
python smart_processor.py --provider openai

# Using Gemini
python smart_processor.py --provider gemini --model gemini-2.0-flash

# Using Claude
python smart_processor.py --provider claude

# Process specific number of posts
python smart_processor.py --provider openai --posts 50

# Process all pending posts
python smart_processor.py --provider openai --all
```

### Push Enhanced Posts to Blogger
```bash
python push_to_blogger.py
```

### Other Utilities

```bash
# Remove spam comments
python spam_remover.py --scan
python spam_remover.py --delete --live

# Rollback posts to original
python rollback.py --post-id POST_ID

# Fix blockquote formatting
python fix_blockquotes.py
```

## Project Structure

```
blog-enhancement-system/
├── config.py              # Configuration loader
├── main.py                # Main orchestration
├── blogger_client.py      # Blogger API client
├── content_enhancer.py    # AI enhancement logic
├── smart_processor.py     # Parallel processing
├── progress_tracker.py    # Database tracking
├── image_handler.py       # Image preservation
├── push_to_blogger.py     # Push updates
├── spam_remover.py        # Spam removal
├── rollback.py            # Rollback utility
├── requirements.txt       # Dependencies
├── .env.example           # Environment template
└── README.md              # Documentation
```

## How It Works

1. **Fetch**: Downloads posts from Blogger API and stores in SQLite database
2. **Enhance**: AI processes each post with:
   - Web search for historical context
   - Content expansion to 1200+ words
   - SEO-optimized title generation
   - Proper HTML structure (H2, H3 headings)
   - Image placeholder management
   - References section with source links
   - Editorial notice disclaimer
3. **Push**: Updates enhanced content back to Blogger

## Rate Limiting

The system includes intelligent rate limit handling:
- Exponential backoff with jitter
- Auto-recovery from rate limits
- Configurable delays between requests
- Progress saves on interruption

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## License

MIT License - See LICENSE file for details.

## Disclaimer

This tool is designed for legitimate blog enhancement. Ensure compliance with:
- AI provider terms of service
- Google Blogger terms of service
- Content originality requirements
- AdSense policies (if applicable)

## Support

For issues and feature requests, please open a GitHub issue.
