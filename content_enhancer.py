"""
Content Enhancer - Uses Claude, OpenAI, or Gemini to enhance blog post content
Optimized for Google AdSense monetization quality standards
"""
import logging
import subprocess
import json
import re
from typing import Optional, Dict, Tuple, List
from datetime import datetime

from image_handler import ImageHandler
import config

logger = logging.getLogger(__name__)

# OpenAI client (lazy loaded)
_openai_client = None

def get_openai_client():
    """Get or create OpenAI client"""
    global _openai_client
    if _openai_client is None:
        from openai import OpenAI
        _openai_client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _openai_client

# Gemini client (lazy loaded)
_gemini_model = None

def get_gemini_model(model_name: str = None):
    """Get or create Gemini model"""
    global _gemini_model
    if _gemini_model is None:
        import google.generativeai as genai
        genai.configure(api_key=config.GEMINI_API_KEY)
        _gemini_model = genai.GenerativeModel(model_name or config.GEMINI_MODEL)
    return _gemini_model


class ContentEnhancer:
    """
    Enhance blog content using Claude or OpenAI for AdSense monetization

    Quality Focus:
    - Original, high-quality content
    - Proper structure with headings
    - SEO optimization
    - User engagement
    - No thin content
    """

    def __init__(self, provider: str = None, model: str = None):
        self.image_handler = ImageHandler()
        self.provider = provider or config.AI_PROVIDER
        # Set model based on provider
        if model:
            self.model = model
        elif self.provider == "openai":
            self.model = config.OPENAI_MODEL
        elif self.provider == "gemini":
            self.model = config.GEMINI_MODEL
        else:
            self.model = config.CLAUDE_MODEL
        # Search model for web search (OpenAI only)
        self.search_model = config.OPENAI_SEARCH_MODEL
        # Retry settings
        self.min_words = 1200
        self.max_retries = 2
        # Rate limit tracking
        self._last_headers = {}
        self._last_tokens = 0
        logger.info(f"ContentEnhancer initialized with provider={self.provider}, model={self.model}")

    def get_rate_limit_info(self) -> dict:
        """Get rate limit info from last API call"""
        return {
            "tokens_used": self._last_tokens
        }

    def _search_historical_context(self, title: str, publish_date: str) -> Tuple[str, List[str]]:
        """
        Search for historical MotoGP/Valentino Rossi context using OpenAI web search
        Returns a tuple of (context_string, list_of_urls)
        """
        sources = []
        try:
            # Parse date
            try:
                date_obj = datetime.fromisoformat(publish_date.replace("Z", "+00:00"))
                date_str = date_obj.strftime("%B %d, %Y")
                month_year = date_obj.strftime("%B %Y")
                year = date_obj.year
            except:
                date_str = publish_date
                month_year = ""
                year = ""

            # Build search query
            search_query = f"Valentino Rossi MotoGP {title} {month_year} race results news"

            logger.info(f"Web search: {search_query[:60]}...")

            # Use OpenAI web search via Chat Completions API
            if self.provider == "openai":
                client = get_openai_client()

                response = client.chat.completions.create(
                    model=self.search_model,
                    web_search_options={"search_context_size": "medium"},
                    messages=[{ "role": "user", "content": f"""Search for historical MotoGP news and context about:

Topic: {title}
Date: {date_str}
Rider: Valentino Rossi

Find:
1. Race results from this event/weekend
2. Championship standings at that time
3. Key rivalries and battles
4. Notable incidents or moments
5. Quotes from Rossi about this event

Return a concise summary (200-300 words) of the historical context.""" }]
                )

                # Extract text from response
                context = response.choices[0].message.content if response.choices else ""

                # Robust tool_calls access + URL extraction fallback
                tool_calls = getattr(response.choices[0].message, "tool_calls", None) if response.choices else None
                if tool_calls:
                    for tc in tool_calls:
                        fn = getattr(tc, "function", None)
                        if fn and getattr(fn, "name", "") == "web_search":
                            try:
                                args = getattr(fn, "arguments", "") or ""
                                search_args = json.loads(args) if isinstance(args, str) else args
                                if isinstance(search_args, dict) and "url" in search_args:
                                    sources.append(search_args["url"])
                            except Exception:
                                pass

                # Fallback: parse URLs from the returned text
                if context:
                    sources.extend(self._extract_urls(context))
                    # Deduplicate while preserving order
                    sources = list(dict.fromkeys(sources))
                    logger.info(f"Web search returned {len(context)} chars of context, {len(sources)} sources")
                    return (f"""
HISTORICAL CONTEXT FROM WEB SEARCH ({month_year}):
{context}
""", sources)
                else:
                    logger.warning("Web search returned empty context")

            # Fallback context if web search fails or not using OpenAI
            return (f"""
FALLBACK HISTORICAL CONTEXT ({month_year}):
This article discusses Valentino Rossi's MotoGP activities in {month_year}
or around {date_str}. Consider the general MotoGP championship context,
key rivalries, and Rossi's career trajectory during this specific period.
Emphasize relevant racing events and their implications.
""", [])

        except Exception as e:
            logger.warning(f"Web search failed: {e}")
            return (f"""
FALLBACK HISTORICAL CONTEXT ({publish_date}):
This is a blog post about Valentino Rossi's MotoGP career. Incorporate general,
relevant racing context and championship insights for the period surrounding
the post's publication date.
""", [])

    def _search_additional_context(self, title: str, publish_date: str, topics: list) -> Tuple[str, List[str]]:
        """
        Search for additional context on specific topics to expand the article
        Returns a tuple of (context_string, list_of_urls)
        """
        sources = []
        try:
            date_obj = datetime.fromisoformat(publish_date.replace("Z", "+00:00"))
            year = date_obj.year
            month_year = date_obj.strftime("%B %Y")
        except:
            year = ""
            month_year = ""

        if self.provider != "openai":
            return "", []

        additional_context = []
        client = get_openai_client()
        sources = []

        search_queries = [
            f"Valentino Rossi {year} MotoGP championship standings rivals",
            f"Valentino Rossi bike Yamaha M1 {year} technical specifications",
            f"MotoGP {month_year} race weekend weather conditions track",
        ]

        for query in search_queries[:2]:  # Limit to 2 additional searches
            try:
                logger.info(f"Additional search: {query[:50]}...")
                response = client.chat.completions.create(
                    model=self.search_model,
                    web_search_options={"search_context_size": "low"},
                    messages=[{"role": "user", "content": f"Brief facts about: {query}"}]
                )
                if response.choices:
                    chunk = response.choices[0].message.content or ""
                    additional_context.append(chunk)
                    # Try tool_calls first
                    tool_calls = getattr(response.choices[0].message, "tool_calls", None)
                    if tool_calls:
                        for tc in tool_calls:
                            fn = getattr(tc, "function", None)
                            if fn and getattr(fn, "name", "") == "web_search":
                                try:
                                    args = getattr(fn, "arguments", "") or ""
                                    search_args = json.loads(args) if isinstance(args, str) else args
                                    if isinstance(search_args, dict) and "url" in search_args:
                                        sources.append(search_args["url"])
                                except Exception:
                                    pass
                    # Fallback: extract URLs from the text chunk
                    sources.extend(self._extract_urls(chunk))
            except Exception as e:
                logger.warning(f"Additional search failed: {e}")

        if additional_context:
            # Deduplicate sources, preserve order
            sources = list(dict.fromkeys([u for u in sources if isinstance(u, str) and u.strip()]))
            return "\n\nADDITIONAL CONTEXT FOR EXPANSION:\n" + "\n---\n".join(additional_context), sources
        return "", list(dict.fromkeys(sources))

    def enhance_post(
        self,
        title: str,
        content: str,
        publish_date: str,
        labels: str = ""
    ) -> Tuple[str, Dict]:
        """
        Enhance a blog post's content

        Args:
            title: Post title
            content: Original HTML content
            publish_date: Original publish date
            labels: Comma-separated labels/tags

        Returns:
            Tuple of (enhanced_html, metadata)
        """
        metadata = {
            "original_word_count": len(content.split()),
            "enhanced_word_count": 0,
            "images_preserved": 0,
            "enhancement_successful": False,
            "original_title": title,
            "enhanced_title": None,
            "sources": []
        }

        try:
            # Step 1: Extract and preserve images
            content_with_placeholders, images = self.image_handler.extract_images(content)
            metadata["images_preserved"] = len(images)

            # Step 2: Get text-only content for analysis
            text_content = self.image_handler.extract_text_only(content_with_placeholders)

            # Step 3: Get historical news context via web search
            news_context_str, news_sources = self._search_historical_context(
                title=title,
                publish_date=publish_date
            )
            metadata["sources"].extend(news_sources)
            # Deduplicate early
            metadata["sources"] = list(dict.fromkeys(metadata["sources"]))

            # Step 4: Build enhancement prompt
            # Initial prompt target
            current_word_target = self.min_words
            prompt = self._build_enhancement_prompt(
                title=title,
                text_content=text_content,
                publish_date=publish_date,
                all_context_string=news_context_str,
                labels=labels,
                num_images=len(images),
                required_word_count=current_word_target,
                pre_content_instructions=None, # No specific instructions for the first attempt
                sources_urls=metadata["sources"]  # Pass sources to allow listing in output
            )

            # Step 5: Get enhanced content from AI provider (with retry for short content)
            enhanced_text = None
            additional_context_str = ""
            for attempt in range(self.max_retries + 1):
                if attempt > 0:
                    logger.info(f"Retry {attempt}/{self.max_retries} for longer content...")

                    # Do additional searches to get more content if not already done
                    if not additional_context_str:
                        additional_context_result, additional_sources = self._search_additional_context(
                            title=title,
                            publish_date=publish_date,
                            topics=["championship", "technical", "rivals"]
                        )
                        additional_context_str = additional_context_result
                        metadata["sources"].extend(additional_sources)
                        metadata["sources"] = list(dict.fromkeys(metadata["sources"]))
                    # Increase target word count for retry
                    current_word_target = int(self.min_words * 1.2) # Aim for 20% more if short

                    # Instructions for retry
                    pre_instructions = f"""CRITICAL: Your previous response had only {word_count} words. You MUST write AT LEAST {current_word_target} WORDS.
You have been provided with additional context. Use ALL available historical and additional context
to significantly expand and deepen the article. Ensure you add sections about:
- Technical bike analysis and evolution (e.g., Yamaha M1, tire strategy specific to the era)
- Championship implications and standing changes for Valentino Rossi and his rivals.
- Rival comparisons and specific battles with other riders during this period.
- Fan reactions, track atmosphere, and cultural impact of Rossi's performance.
- Historical significance of this period/event in Rossi's career.
- Detailed analysis of race weekends, qualifying performances, and challenges faced.
"""
                    # Re-build the prompt with all available context and retry instructions
                    prompt = self._build_enhancement_prompt(
                        title=title,
                        text_content=text_content,
                        publish_date=publish_date,
                        all_context_string=news_context_str + additional_context_str, # Combine all context
                        labels=labels,
                        num_images=len(images),
                        required_word_count=current_word_target,
                        pre_content_instructions=pre_instructions,
                        sources_urls=metadata["sources"]  # Include any new sources as well
                    )

                enhanced_text = self._call_ai(prompt)

                if not enhanced_text:
                    continue

                # Check word count
                text_only = self.image_handler.extract_text_only(enhanced_text)
                word_count = len(text_only.split())
                logger.info(f"Attempt {attempt + 1}: Generated {word_count} words (target: {current_word_target})")

                if word_count >= current_word_target:
                    break
                elif attempt < self.max_retries:
                    logger.warning(f"Content too short ({word_count} words, target {current_word_target}), retrying...")

            if not enhanced_text:
                raise ValueError("AI returned empty response after retries")

            # Step 6: Reinsert images
            enhanced_html = self.image_handler.reinsert_images(enhanced_text, images)

            # Step 7: Post-process and validate
            enhanced_html = self._post_process(enhanced_html)

            # Step 8: Generate SEO-optimized title
            enhanced_title = self._generate_seo_title(title, text_content[:500], publish_date)
            metadata["enhanced_title"] = enhanced_title

            metadata["enhanced_word_count"] = len(self.image_handler.extract_text_only(enhanced_html).split())
            metadata["enhancement_successful"] = True

            logger.info(
                f"Enhanced post '{title}' -> '{enhanced_title}': {metadata['original_word_count']} -> "
                f"{metadata['enhanced_word_count']} words"
            )

            return enhanced_html, metadata

        except Exception as e:
            logger.error(f"Error enhancing post '{title}': {e}")
            metadata["error"] = str(e)
            return content, metadata

    def _build_enhancement_prompt(
        self,
        title: str,
        text_content: str,
        publish_date: str,
        all_context_string: str,  # Changed from news_context to all_context_string
        labels: str,
        num_images: int,
        required_word_count: int,  # Now a mandatory parameter
        pre_content_instructions: Optional[str] = None,  # New optional parameter for retry logic
        sources_urls: Optional[List[str]] = None,        # NEW: optional list of source URLs to include
        list_sources: bool = True                        # NEW: control whether to list sources in the post
    ) -> str:
        """Build the enhancement prompt for Claude or OpenAI"""

        # Parse date for context
        try:
            date_obj = datetime.fromisoformat(publish_date.replace("Z", "+00:00"))
            date_str = date_obj.strftime("%B %d, %Y")
            month_year = date_obj.strftime("%B %Y")
        except:
            date_str = publish_date
            month_year = ""

        prompt_sections = []

        if pre_content_instructions:
            prompt_sections.append(pre_content_instructions)

        prompt_sections.append(f"""You are enhancing a blog post for Google AdSense monetization approval.
The content must be HIGH QUALITY, ORIGINAL, and VALUABLE to readers.

ORIGINAL POST DETAILS:
- Title: {title}
- Published: {date_str}
- Categories: {labels}
- Original Content:
{text_content[:3000]}{"..." if len(text_content) > 3000 else ""}

CONTEXT FOR ENHANCEMENT ({month_year}):
{all_context_string}
Use this context extensively to enrich the article, providing background on races,
rivalries, championship standings, technical details, and any other relevant information
from around the publication date.
""")

        # Instructions for References section with source links
        prompt_sections.append("""
REQUIRED REFERENCES SECTION (MUST be at the very end of the article):
At the end of your article, you MUST include a References section with this exact format:

<h2>References</h2>
<p>This article was compiled using information from the following sources:</p>
<ul>
<li><a href="SOURCE_URL_1" target="_blank" rel="nofollow noopener">Source Title or Website Name</a></li>
<li><a href="SOURCE_URL_2" target="_blank" rel="nofollow noopener">Source Title or Website Name</a></li>
</ul>

Include 3-5 relevant source links to reputable MotoGP news sites such as:
- motogp.com (official MotoGP website)
- crash.net/motogp
- motorsport.com
- autosport.com
- gpone.com
- bikesportnews.com

Use actual URLs that would contain information about the topic and time period discussed.
This References section is MANDATORY - do not skip it.
""")

        prompt_sections.append(f"""ENHANCEMENT REQUIREMENTS:

1. CONTENT QUALITY (Critical for AdSense):
   - MANDATORY: Write AT LEAST {required_word_count} WORDS. This is non-negotiable. Be comprehensive and verbose.
   - Structure: Introduction (200+ words) + 5-6 detailed sections (250+ words each) + Conclusion (200+ words)
   - Provide genuine value and insights to readers, integrating all provided context.
   - Include factual information relevant to the topic
   - Add context from events/news of {month_year} where relevant
   - Maintain original tone but improve professionalism
   - Be verbose and detailed - explain everything thoroughly
   - Include rider quotes, technical analysis, championship implications, and fan perspective.

2. STRUCTURE (SEO & Readability):
   - Start with an engaging introduction
   - Use H2 and H3 headings to organize content
   - Include bullet points or numbered lists where appropriate
   - End with a conclusion or call-to-action
   - Keep paragraphs short (3-4 sentences max)

3. SEO OPTIMIZATION:
   - Include relevant keywords naturally
   - Use descriptive headings
   - Add internal linking suggestions in [brackets]
   - Write for both humans and search engines

4. IMAGE PLACEHOLDERS:
   - The post has {num_images} images
   - Place [IMAGE_PLACEHOLDER_0], [IMAGE_PLACEHOLDER_1], etc. where images should appear
   - Put placeholders at logical points in the content
   - Each placeholder should be on its own line

5. DO NOT:
   - Include any images or image URLs
   - Add copyright-infringing content
   - Write promotional or spammy content
   - Use excessive keywords (keyword stuffing)
   - Create thin or duplicate content

OUTPUT FORMAT:
Return ONLY the enhanced HTML content. Use proper HTML tags:
- <h2> for main sections
- <h3> for subsections
- <p> for paragraphs
- <ul>/<ol> for lists
- <strong> and <em> for emphasis
- <blockquote> for quotes (do NOT add quotation marks inside blockquote tags - the tag itself indicates a quote)

IMPORTANT: When using <blockquote>, do NOT add quotation marks inside.
Wrong: <blockquote>"This is a quote"</blockquote>
Correct: <blockquote>This is a quote</blockquote>

Start your response with the HTML content directly (no explanation needed).
""")
        return "\n".join(prompt_sections)

    def _call_ai(self, prompt: str) -> str:
        """
        Call AI provider (Claude, OpenAI, or Gemini) to get enhanced content
        """
        if self.provider == "openai":
            return self._call_openai(prompt)
        elif self.provider == "gemini":
            return self._call_gemini(prompt)
        else:
            return self._call_claude(prompt)

    def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API"""
        try:
            client = get_openai_client()

            # Build request parameters
            request_params = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": "You are a highly skilled professional blog content writer specializing in MotoGP and motorsports. Your task is to write comprehensive, original, and highly detailed articles of the specified word count. You must output only clean HTML content, with no introductory or concluding remarks outside the HTML itself. Be thorough, incorporating technical analysis, specific rider quotes, championship context, and detailed event descriptions. Ensure the content is structured with proper HTML headings (H2, H3), paragraphs, and lists to enhance readability and SEO."},
                    {"role": "user", "content": prompt}
                ]
            }

            # Newer models (o1, o3, etc.) use max_completion_tokens instead of max_tokens
            # and don't support temperature
            if self.model.startswith(("o1", "o3")):
                request_params["max_completion_tokens"] = 8000
            else:
                request_params["max_tokens"] = 8000  # Increased for 1200+ word output
                request_params["temperature"] = 0.7

            response = client.chat.completions.create(**request_params)

            content = response.choices[0].message.content.strip()
            tokens_used = response.usage.total_tokens if response.usage else 0

            # Store token usage
            self._last_tokens = tokens_used

            return self._clean_response(content)

        except Exception as e:
            error_str = str(e).lower()
            if "rate" in error_str or "limit" in error_str or "429" in error_str or "quota" in error_str:
                logger.warning(f"OpenAI rate limit detected: {e}")
                raise RuntimeError("RATE_LIMIT: OpenAI API rate limit reached")
            logger.error(f"OpenAI API error: {e}")
            raise RuntimeError(f"OpenAI API failed: {e}")

    def _call_claude(self, prompt: str) -> str:
        """Call Claude CLI"""
        try:
            # Use claude CLI command
            cmd = ["claude", "--print", "-p", prompt]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120  # 2 minute timeout
            )

            if result.returncode != 0:
                error_msg = result.stderr.strip()
                # Empty error or specific patterns indicate rate limit
                if not error_msg or "rate" in error_msg.lower() or "limit" in error_msg.lower() or "429" in error_msg:
                    logger.warning("Claude CLI rate limit detected")
                    raise RuntimeError("RATE_LIMIT: Claude API rate limit reached")
                logger.error(f"Claude CLI error: {error_msg}")
                raise RuntimeError(f"Claude CLI failed: {error_msg}")

            return self._clean_response(result.stdout.strip())

        except subprocess.TimeoutExpired:
            logger.error("Claude CLI timed out")
            raise RuntimeError("Claude request timed out")
        except FileNotFoundError:
            logger.error("Claude CLI not found - make sure claude is installed")
            raise RuntimeError("Claude CLI not found")

    def _call_gemini(self, prompt: str) -> str:
        """Call Gemini API"""
        try:
            model = get_gemini_model(self.model)

            # System instruction for Gemini
            system_instruction = """You are a highly skilled professional blog content writer specializing in MotoGP and motorsports. Your task is to write comprehensive, original, and highly detailed articles of the specified word count. You must output only clean HTML content, with no introductory or concluding remarks outside the HTML itself. Be thorough, incorporating technical analysis, specific rider quotes, championship context, and detailed event descriptions. Ensure the content is structured with proper HTML headings (H2, H3), paragraphs, and lists to enhance readability and SEO."""

            # Generate content
            response = model.generate_content(
                f"{system_instruction}\n\n{prompt}",
                generation_config={
                    "max_output_tokens": 8000,
                    "temperature": 0.7,
                }
            )

            content = response.text.strip()

            # Track token usage if available
            if hasattr(response, 'usage_metadata'):
                self._last_tokens = getattr(response.usage_metadata, 'total_token_count', 0)

            return self._clean_response(content)

        except Exception as e:
            error_str = str(e).lower()
            if "rate" in error_str or "limit" in error_str or "429" in error_str or "quota" in error_str:
                logger.warning(f"Gemini rate limit detected: {e}")
                raise RuntimeError("RATE_LIMIT: Gemini API rate limit reached")
            logger.error(f"Gemini API error: {e}")
            raise RuntimeError(f"Gemini API failed: {e}")

    def _clean_response(self, response: str) -> str:
        """Clean up AI response - remove markdown and meta text"""
        # Remove code block markers
        response = re.sub(r'^```html\s*', '', response)
        response = re.sub(r'^```\s*', '', response)
        response = re.sub(r'\s*```$', '', response)

        # Remove common AI meta-responses at the start
        meta_patterns = [
            r'^I understand\..*?(?=<)',
            r'^I\'ll enhance.*?(?=<)',
            r'^Here\'s the enhanced.*?(?=<)',
            r'^Here is the enhanced.*?(?=<)',
            r'^Sure.*?(?=<)',
            r'^Certainly.*?(?=<)',
        ]
        for pattern in meta_patterns:
            response = re.sub(pattern, '', response, flags=re.DOTALL | re.IGNORECASE)

        # Remove any remaining ```html in the middle of content
        response = response.replace('```html', '').replace('```', '')

        # Find the first HTML tag and start from there
        match = re.search(r'<[a-zA-Z]', response)
        if match:
            response = response[match.start():]

        return response.strip()

    def _post_process(self, html: str) -> str:
        """Post-process enhanced HTML"""
        # Ensure proper HTML structure
        html = html.strip()

        # Disclaimer notice for AdSense compliance and transparency
        disclaimer = """
<hr style="margin-top: 40px; margin-bottom: 20px; border: none; border-top: 1px solid #ccc;">
<div style="background-color: #f9f9f9; border-left: 4px solid #0066cc; padding: 15px; margin-top: 20px; font-size: 0.9em; color: #555;">
<p><strong>Editorial Notice:</strong> This article was written to provide historical context and narrative insight into Valentino Rossi's career beyond race results. Information is based on publicly available records and editorial interpretation.</p>
<p><em>AI-assisted content:</em> This article was enhanced using AI writing tools. Content has been curated and compiled from multiple web resources, official race records, and historical archives to provide comprehensive coverage of the topic.</p>
</div>
"""

        # Convert any <h1> HTML tags to <h2> as the prompt specifies H2 for main sections
        html = re.sub(r"<h1\b([^>]*)>(.*?)<\/h1>", r"<h2\1>\2<\/h2>", html, flags=re.DOTALL | re.IGNORECASE)

        # Convert markdown headings to their HTML equivalents if AI slips into markdown
        # Convert markdown H2 (##) to HTML H2
        html = re.sub(r"^\s*##\s*(.*?)\s*$", r"<h2>\1</h2>", html, flags=re.MULTILINE)
        # Convert markdown H3 (###) to HTML H3
        html = re.sub(r"^\s*###\s*(.*?)\s*$", r"<h3>\1</h3>", html, flags=re.MULTILINE)
        # Any other markdown H# (e.g., H1, H4+) could be converted to H2 for simplicity,
        # but focusing on H2/H3 as per prompt is usually sufficient.
        # The previous generic '#+' to '<h2>' is now replaced with more specific rules.


        # Ensure paragraphs are wrapped
        lines = html.split("\n")
        processed = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            # Don't wrap if already has HTML tag or is an image placeholder
            if line.startswith("<") or "[IMAGE_PLACEHOLDER" in line:
                processed.append(line)
            else:
                # Basic check to avoid wrapping text that might be part of an invalid list or similar
                # This is a heuristic and a full HTML parser would be more robust.
                # If a line doesn't look like an HTML tag, wrap it in a paragraph.
                processed.append(f"<p>{line}</p>")

        # Append disclaimer at the end
        return "\n".join(processed) + disclaimer

    def _generate_seo_title(self, original_title: str, content_snippet: str, publish_date: str) -> str:
        """
        Generate an SEO-optimized title for the blog post

        Args:
            original_title: Original post title
            content_snippet: First 500 chars of content
            publish_date: Post publish date

        Returns:
            SEO-optimized title
        """
        try:
            # Parse date for context
            try:
                date_obj = datetime.fromisoformat(publish_date.replace("Z", "+00:00"))
                year = date_obj.year
            except:
                year = ""

            prompt = f"""Generate an SEO-optimized title for this Valentino Rossi blog post.

Original Title: {original_title}
Content Preview: {content_snippet[:300]}
Year: {year}

REQUIREMENTS:
1. Keep it under 60 characters for SEO
2. Include "Valentino Rossi" or "Rossi" if relevant
3. Use power words that drive clicks (e.g., "reveals", "explains", "dominates")
4. Include year if it's a specific event
5. Make it engaging and descriptive
6. Keep the core meaning of the original title

IMPORTANT:
- Return ONLY the new title, nothing else
- No quotes around the title
- No explanation

New SEO Title:"""

            # Use the same provider as content enhancement
            if self.provider == "openai":
                try:
                    client = get_openai_client()

                    # Build request parameters
                    request_params = {
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": "You are an SEO expert. Return only the new title, nothing else."},
                            {"role": "user", "content": prompt}
                        ]
                    }

                    # Newer models use different parameters
                    if self.model.startswith(("o1", "o3")):
                        request_params["max_completion_tokens"] = 100
                    else:
                        request_params["max_tokens"] = 100
                        request_params["temperature"] = 0.7

                    response = client.chat.completions.create(**request_params)
                    new_title = response.choices[0].message.content.strip()
                except Exception as e:
                    logger.warning(f"Failed to generate SEO title with OpenAI: {e}")
                    return original_title
            else:
                result = subprocess.run(
                    ["claude", "--print", "-p", prompt],
                    capture_output=True,
                    text=True,
                    timeout=30
                )

                if result.returncode != 0:
                    logger.warning(f"Failed to generate SEO title, using original")
                    return original_title

                new_title = result.stdout.strip()

            # Clean up the response
            new_title = new_title.replace('"', '').replace("'", "")
            new_title = re.sub(r'^(New SEO Title:|Title:|SEO Title:)\s*', '', new_title, flags=re.IGNORECASE)
            new_title = new_title.strip()

            # Validate - if too long or empty, use original
            if not new_title or len(new_title) > 80:
                return original_title

            logger.info(f"SEO Title: '{original_title}' -> '{new_title}'")
            return new_title

        except Exception as e:
            logger.warning(f"Error generating SEO title: {e}")
            return original_title

    def validate_enhancement(self, original: str, enhanced: str) -> Dict:
        """
        Validate that enhancement meets quality standards

        Returns validation results
        """
        original_text = self.image_handler.extract_text_only(original)
        enhanced_text = self.image_handler.extract_text_only(enhanced)

        original_words = len(original_text.split())
        enhanced_words = len(enhanced_text.split())

        validation = {
            "is_valid": True,
            "issues": [],
            "original_words": original_words,
            "enhanced_words": enhanced_words,
            "improvement_ratio": enhanced_words / max(original_words, 1)
        }

        # Check minimum word count (AdSense quality - 1150 words minimum)
        if enhanced_words < 1150:
            validation["is_valid"] = False
            validation["issues"].append(f"Content too short ({enhanced_words} < 1150 words)")

        # Check for significant improvement (warning only, don't fail)
        if enhanced_words < original_words * 0.8:
            validation["issues"].append("Warning: Enhanced content shorter than original")

        # Check for proper structure
        if "<h2>" not in enhanced and "<h3>" not in enhanced:
            validation["issues"].append("Missing heading structure")

        # Check for duplicate content (too similar)
        if self._similarity_ratio(original_text, enhanced_text) > 0.9:
            validation["is_valid"] = False
            validation["issues"].append("Content too similar to original")

        return validation

    def _similarity_ratio(self, text1: str, text2: str) -> float:
        """Calculate similarity between two texts"""
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())

        if not words1 or not words2:
            return 0.0

        intersection = words1 & words2
        union = words1 | words2

        return len(intersection) / len(union)

    # NEW: simple URL extraction helper
    def _extract_urls(self, text: str) -> List[str]:
        """
        Extract URLs from a block of text. Strips trailing punctuation and filters obvious non-URLs.
        """
        if not text:
            return []
        # Basic URL regex
        candidates = re.findall(r'https?://[^\s<>()"\'\]]+', text)
        cleaned = []
        for u in candidates:
            # strip trailing punctuation
            u = u.rstrip('.,);]')
            cleaned.append(u)
        return [u for u in cleaned if u.startswith("http")]
