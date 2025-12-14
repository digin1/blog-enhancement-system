"""
Image Handler - Extract and preserve images from blog posts
"""
import re
import logging
from typing import List, Tuple, Dict
from bs4 import BeautifulSoup
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ImageInfo:
    """Store information about an extracted image"""
    index: int
    html: str
    src: str
    alt: str
    position: int  # Approximate character position in original text


class ImageHandler:
    """Handle image extraction and reinsertion for blog posts"""

    PLACEHOLDER_PATTERN = r"\[IMAGE_PLACEHOLDER_(\d+)\]"

    def __init__(self):
        self.images: List[ImageInfo] = []

    def extract_images(self, html_content: str) -> Tuple[str, List[ImageInfo]]:
        """
        Extract images from HTML and replace with placeholders

        Args:
            html_content: Original HTML content with images

        Returns:
            Tuple of (text_with_placeholders, list_of_images)
        """
        self.images = []
        soup = BeautifulSoup(html_content, "html.parser")

        # Find all images
        img_tags = soup.find_all("img")
        logger.debug(f"Found {len(img_tags)} images in content")

        for idx, img in enumerate(img_tags):
            # Store image info
            image_info = ImageInfo(
                index=idx,
                html=str(img),
                src=img.get("src", ""),
                alt=img.get("alt", ""),
                position=html_content.find(str(img))
            )
            self.images.append(image_info)

            # Create placeholder
            placeholder = soup.new_tag("p")
            placeholder.string = f"[IMAGE_PLACEHOLDER_{idx}]"
            img.replace_with(placeholder)

        # Get text content (for enhancement)
        result_html = str(soup)
        logger.info(f"Extracted {len(self.images)} images, created placeholders")

        return result_html, self.images

    def extract_text_only(self, html_content: str) -> str:
        """
        Extract plain text from HTML for analysis

        Args:
            html_content: HTML content

        Returns:
            Plain text without HTML tags
        """
        soup = BeautifulSoup(html_content, "html.parser")

        # Remove script and style elements
        for element in soup(["script", "style"]):
            element.decompose()

        # Get text
        text = soup.get_text(separator="\n", strip=True)
        return text

    def reinsert_images(self, enhanced_html: str, images: List[ImageInfo] = None) -> str:
        """
        Replace placeholders with original images

        Args:
            enhanced_html: Enhanced HTML content with placeholders
            images: List of images to insert (uses self.images if not provided)

        Returns:
            HTML content with images restored
        """
        if images is None:
            images = self.images

        result = enhanced_html

        for image in images:
            placeholder = f"[IMAGE_PLACEHOLDER_{image.index}]"
            # Wrap image in a div for proper formatting
            image_html = f'<div class="separator" style="clear: both; text-align: center;">{image.html}</div>'
            result = result.replace(placeholder, image_html)

        # Also handle cases where placeholder might be in a <p> tag
        result = re.sub(
            r"<p>\s*\[IMAGE_PLACEHOLDER_(\d+)\]\s*</p>",
            lambda m: self._get_image_html(int(m.group(1)), images),
            result
        )

        logger.info(f"Reinserted {len(images)} images into enhanced content")
        return result

    def _get_image_html(self, index: int, images: List[ImageInfo]) -> str:
        """Get image HTML by index"""
        for img in images:
            if img.index == index:
                return f'<div class="separator" style="clear: both; text-align: center;">{img.html}</div>'
        return ""

    def preserve_image_attributes(self, html_content: str) -> str:
        """
        Ensure all image attributes are preserved (lazy loading, data attributes, etc.)

        Args:
            html_content: HTML content

        Returns:
            HTML with preserved image attributes
        """
        soup = BeautifulSoup(html_content, "html.parser")

        for img in soup.find_all("img"):
            # Preserve common Blogger image attributes
            preserved_attrs = [
                "src", "alt", "title", "width", "height",
                "data-original-width", "data-original-height",
                "class", "style", "border", "data-src"
            ]
            # Keep all existing attributes
            # This ensures no data is lost

        return str(soup)

    def get_image_positions_for_content(
        self,
        original_text: str,
        enhanced_text: str,
        images: List[ImageInfo]
    ) -> Dict[int, int]:
        """
        Calculate optimal positions for images in enhanced content
        based on relative positions in original content

        Args:
            original_text: Original plain text
            enhanced_text: Enhanced plain text
            images: List of images

        Returns:
            Dict mapping image index to position in enhanced text
        """
        positions = {}

        original_length = len(original_text) or 1
        enhanced_length = len(enhanced_text) or 1

        for img in images:
            # Calculate relative position (0-1)
            relative_pos = img.position / original_length
            # Map to enhanced content
            new_pos = int(relative_pos * enhanced_length)
            positions[img.index] = new_pos

        return positions
