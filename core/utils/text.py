"""Text processing utilities - ported from old system."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, List

try:
    import curl_cffi.requests as requests
except ImportError:
    import requests

try:
    import aiohttp
except ImportError:
    aiohttp = None

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

try:
    from markdownify import markdownify as md
except ImportError:
    md = None

from ..logging import log
from ..db.helpers import log_error_to_db


def is_image_url(text: str) -> bool:
    """Check if a text string is an image URL.

    Args:
        text: String to check

    Returns:
        True if text is an image URL, False otherwise
    """
    if not text:
        return False

    text_lower = text.strip().lower()

    # Check if it's a URL
    if not (text_lower.startswith('http://') or text_lower.startswith('https://')):
        return False

    # Check for Tidio S3 image URLs (they don't have file extensions)
    # Example: https://tidio-files-prod.s3.eu-west-1.amazonaws.com/.../conversation/...
    if 'tidio-files' in text_lower and 's3' in text_lower:
        return True

    # Check for Tidio CDN URLs
    if 'tidio' in text_lower and '/conversation/' in text_lower:
        return True

    # Check for image file extensions
    image_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg', '.ico']

    # Check if URL ends with image extension or contains image extension followed by query params
    for ext in image_extensions:
        if ext in text_lower:
            # Check if it's at the end or followed by query parameters
            ext_index = text_lower.find(ext)
            if ext_index != -1:
                after_ext = text_lower[ext_index + len(ext):]
                # Valid if it's at the end or followed by query params (?, #)
                if not after_ext or after_ext.startswith('?') or after_ext.startswith('#'):
                    return True

    return False


def clean_markdown(text: str) -> str:
    """Remove any markdown formatting that might have slipped through.

    Args:
        text: Text with potential markdown formatting

    Returns:
        Text with markdown removed
    """
    if not text:
        return text

    # Remove code fences while keeping the inner content readable
    text = text.replace("```", "")
    text = re.sub(r"`{3,}\s*", "", text)

    # Flatten inline code markers but keep their wording
    text = re.sub(r"`([^`]+)`", r"\1", text)

    # Normalise bullet lists to simple dots for readability while preserving structure
    text = re.sub(r"^\s*[-*]\s+", "• ", text, flags=re.MULTILINE)

    # Clean up escaped JSON characters and quotes
    # Remove leading/trailing quotes if present
    text = text.strip()
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1]

    # Replace escaped quotes
    text = text.replace('\\"', '"')
    # Replace escaped backslashes
    text = text.replace('\\\\', '\\')
    # Remove trailing backslashes
    text = text.rstrip('\\')

    return text.strip()


def load_prompt(prompt_path: Optional[str] = None) -> Optional[str]:
    """Load prompt from prompt.md file.

    Args:
        prompt_path: Optional custom path to prompt file

    Returns:
        Prompt text or None if loading failed
    """
    try:
        if prompt_path:
            path = Path(prompt_path)
        else:
            # Look for prompt.md in project root
            path = Path(__file__).parent.parent.parent / "prompt.md"

        if path.exists():
            return path.read_text(encoding='utf-8').strip()
        else:
            if log:
                log.error("Cannot find prompt.md", f"Path: {path}")
            return None
    except FileNotFoundError:
        if log:
            log.error("Cannot find prompt.md", "Please ensure file exists")
        return None
    except Exception as e:
        if log:
            log.error(f"Cannot load AI instructions: {str(e)[:50]}", "Check file permissions")
        return None


async def clean_user_question(messages: list[str], ai_client) -> Optional[str]:
    """Clean and restructure fragmented/gibberish messages into coherent question.

    Uses AI to extract meaningful keywords and restructure into proper question.
    Filters out spam, noise, and gibberish.

    Args:
        messages: List of recent user messages (raw, potentially gibberish)
        ai_client: AI client instance

    Returns:
        Cleaned question string or None if no meaningful content found
    """
    if not messages:
        return None

    # Combine messages
    combined = "\n".join(messages)

    # If already coherent (>10 chars, has spaces, not repetitive), return as-is
    if len(combined) > 10 and ' ' in combined and not re.match(r'^(.)\1{3,}', combined):
        return combined

    # Use AI to clean and restructure
    prompt = """You are a message cleaner for a customer support chatbot.

TASK: Extract meaningful keywords from fragmented/gibberish messages and restructure into a coherent question.

INPUT MESSAGES:
{messages}

RULES:
1. **Ignore noise**: Skip random characters (asdasd, asd, ads, etc.), single letters, numbers
2. **Extract keywords**: Find meaningful words related to CAPTCHA services (recaptcha, hcaptcha, funcaptcha, geetest, turnstile, help, need, price, error, etc.)
3. **Restructure**: Combine keywords into a natural question
4. **If NO meaningful content**: Return "NO_QUESTION"

EXAMPLES:
Input: "asdasd\\nads\\nasd\\nrecaptcha\\nneed\\nhelp\\nasdasd"
Output: "I need help with reCAPTCHA"

Input: "asdasd\\nasd\\nasd\\na\\na\\nsd"
Output: "NO_QUESTION"

Input: "funcaptcha\\nprice\\nhow much"
Output: "How much does FunCaptcha cost?"

Output ONLY the cleaned question or "NO_QUESTION". No explanation."""

    try:
        messages_formatted = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": combined[:500]}  # Limit to 500 chars
        ]

        response = await ai_client.call_chat_completion(messages=messages_formatted)
        cleaned = response.strip() if response else None

        if cleaned and cleaned != "NO_QUESTION" and len(cleaned) > 5:
            if log:
                log.info(
                    f"Question cleaned: \"{combined[:40]}...\" → \"{cleaned[:60]}...\"",
                    ""
                )
            return cleaned
        else:
            if log:
                log.info(
                    f"No meaningful question found in: \"{combined[:40]}...\"",
                    ""
                )
            return None

    except Exception as e:
        if log:
            log.error(f"Question cleaning failed: {str(e)}", "Using original")
        return combined  # Fallback to original


async def convert_image_url_to_base64(image_url: str) -> str:
    """Convert image URL to base64 data URI.

    Args:
        image_url: URL of the image to convert

    Returns:
        Base64 data URI or original URL as fallback
    """
    try:
        def fetch_image():
            try:
                return requests.get(
                    image_url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    },
                    timeout=10,
                    impersonate="chrome" if hasattr(requests, 'impersonate') else None
                )
            except (ImportError, AttributeError, Exception) as e:
                # Fallback to regular requests
                from ..logging import log
                log.debug(f"[TEXT] Chrome impersonation unavailable: {str(e)[:50]}", "Using standard requests")
                import requests as req
                return req.get(
                    image_url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    },
                    timeout=10
                )

        # Fetch image in executor to avoid blocking
        loop = asyncio.get_running_loop()
        response = await loop.run_in_executor(None, fetch_image)

        if response.status_code == 200:
            # Get image content and content type
            image_data = response.content
            content_type = response.headers.get('content-type', 'image/jpeg')

            # Convert to base64
            base64_data = base64.b64encode(image_data).decode('utf-8')

            # Create data URI
            data_uri = f"data:{content_type};base64,{base64_data}"

            if log:
                log.debug("Converted image to base64", f"Image size: {len(base64_data)} chars")
            return data_uri
        else:
            if log:
                log.error(f"Failed to fetch image: HTTP {response.status_code}", "Using original URL as fallback")
            # Log to MongoDB
            log_error_to_db(
                error_type="image",
                error_code="IMAGE_FETCH_FAILED",
                message=f"Failed to fetch image: HTTP {response.status_code}",
                component="text_utils",
                severity="warning",
                details={
                    "image_url": image_url[:200],
                    "status_code": response.status_code
                }
            )
            return image_url  # Fallback to original URL

    except Exception as e:
        if log:
            log.error(f"Image conversion error: {str(e)}", "Using original URL as fallback")
        # Log to MongoDB
        log_error_to_db(
            error_type="image",
            error_code="IMAGE_BASE64_INVALID",
            message=f"Image conversion error: {str(e)[:200]}",
            component="text_utils",
            severity="warning",
            details={
                "image_url": image_url[:200],
                "error_type": type(e).__name__
            }
        )
        return image_url  # Fallback to original URL


def extract_visitor_name(visitor_info: dict) -> str:
    """Extract visitor name from visitor_info with multiple fallbacks.

    Returns visitor name only. Email is handled separately by the logging system.
    Handles both camelCase and snake_case field names from different API versions.

    Args:
        visitor_info: Visitor information dict from API

    Returns:
        Visitor name/identifier string (name only, not "Name (email)")
    """
    # Get email (for fallback only)
    email = visitor_info.get('email', '').strip()

    # Try primary name field
    name = visitor_info.get('name', '').strip()
    if name:
        return name

    # Try firstName/first_name + lastName/last_name combination
    # Handle both camelCase (older API) and snake_case (v2 API) field names
    first_name = (visitor_info.get('firstName', '') or visitor_info.get('first_name', '')).strip()
    last_name = (visitor_info.get('lastName', '') or visitor_info.get('last_name', '')).strip()
    if first_name or last_name:
        full_name = f"{first_name} {last_name}".strip()
        if full_name:
            return full_name

    # Try email as fallback (when no name is available)
    if email:
        return email

    # Default fallback
    return 'Anonymous'


def extract_capsolver_urls(text: str) -> List[str]:
    """Extract Capsolver blog and docs URLs from text.

    Finds URLs matching capsolver.com/blog and capsolver.com/docs patterns.

    Args:
        text: Text to search for Capsolver URLs

    Returns:
        List of Capsolver URLs found, or empty list if none found
    """
    if not text:
        return []

    # Pattern for capsolver.com/blog/* and capsolver.com/docs/*
    pattern = r'https?://(?:www\.)?capsolver\.com/(?:blog|docs)/[^\s]+'

    urls = re.findall(pattern, text, re.IGNORECASE)
    return urls if urls else []


async def fetch_url_as_markdown(
    url: str,
    timeout: int = 5,
    visitor_id: Optional[str] = None,
    debug_enabled: bool = False
) -> Optional[str]:
    """Fetch a URL and convert its HTML content to markdown.

    Asynchronously fetches a webpage, parses HTML with BeautifulSoup,
    and converts to markdown format for AI consumption. Optionally logs
    fetched content to tidio/debug/web_search/ folder.

    Args:
        url: URL to fetch
        timeout: Request timeout in seconds (default: 5)
        visitor_id: Optional visitor ID for debug logging
        debug_enabled: Whether to save fetch to debug folder

    Returns:
        Markdown-formatted content or None if fetch/parsing failed
    """
    if not url:
        return None

    if not aiohttp:
        if log:
            log.warning("URL Fetch", "aiohttp not installed - cannot fetch URL")
        return None

    fetch_start = time.time()
    http_status = None
    markdown_content = None
    error_msg = None

    try:
        # Validate URL format
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url

        # Fetch URL asynchronously
        async with aiohttp.ClientSession() as session:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }

            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)) as response:
                http_status = response.status

                if response.status != 200:
                    error_msg = f"HTTP {response.status}"
                    if log:
                        log.warning("URL Fetch", f"HTTP {response.status} when fetching {url[:50]}...")

                    # Save debug log for failed fetch
                    fetch_duration = int((time.time() - fetch_start) * 1000)
                    _save_web_search_debug(
                        url=url,
                        markdown_content=None,
                        success=False,
                        error=error_msg,
                        visitor_id=visitor_id,
                        fetch_duration_ms=fetch_duration,
                        http_status=http_status,
                        debug_enabled=debug_enabled
                    )
                    return None

                html_content = await response.text()

                # Parse HTML
                if not BeautifulSoup:
                    if log:
                        log.warning("URL Fetch", "BeautifulSoup not installed - cannot parse HTML")

                    error_msg = "BeautifulSoup not installed"
                    fetch_duration = int((time.time() - fetch_start) * 1000)
                    _save_web_search_debug(
                        url=url,
                        markdown_content=None,
                        success=False,
                        error=error_msg,
                        visitor_id=visitor_id,
                        fetch_duration_ms=fetch_duration,
                        http_status=http_status,
                        debug_enabled=debug_enabled
                    )
                    return None

                soup = BeautifulSoup(html_content, 'html.parser')

                # Remove script and style elements
                for script in soup(["script", "style"]):
                    script.decompose()

                # Get text
                text = soup.get_text()

                # Clean up whitespace
                lines = (line.strip() for line in text.splitlines())
                chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
                text = ' '.join(chunk for chunk in chunks if chunk)

                # Convert to markdown if markdownify is available
                if md:
                    try:
                        # Use markdownify to preserve some structure
                        markdown_content = md(html_content, heading_style='atx')
                        # Clean up excessive newlines
                        markdown_content = re.sub(r'\n\n\n+', '\n\n', markdown_content)

                        if log:
                            log.info("URL Fetch", f"Fetched and converted {url[:50]}... | {len(markdown_content)} chars")

                        # Save successful fetch to debug
                        fetch_duration = int((time.time() - fetch_start) * 1000)
                        _save_web_search_debug(
                            url=url,
                            markdown_content=markdown_content,
                            success=True,
                            error=None,
                            visitor_id=visitor_id,
                            fetch_duration_ms=fetch_duration,
                            http_status=http_status,
                            debug_enabled=debug_enabled
                        )
                        return markdown_content

                    except Exception as e:
                        if log:
                            log.warning("URL Fetch", f"Markdownify failed, using plain text: {str(e)[:50]}")
                        # Fall back to plain text
                        markdown_content = text
                        if log:
                            log.info("URL Fetch", f"Fetched {url[:50]}... | {len(markdown_content)} chars")

                        # Save successful fetch to debug (with fallback note)
                        fetch_duration = int((time.time() - fetch_start) * 1000)
                        _save_web_search_debug(
                            url=url,
                            markdown_content=markdown_content,
                            success=True,
                            error=None,
                            visitor_id=visitor_id,
                            fetch_duration_ms=fetch_duration,
                            http_status=http_status,
                            debug_enabled=debug_enabled
                        )
                        return markdown_content
                else:
                    # No markdownify, return plain text
                    markdown_content = text
                    if log:
                        log.info("URL Fetch", f"Fetched {url[:50]}... | {len(markdown_content)} chars")

                    # Save successful fetch to debug
                    fetch_duration = int((time.time() - fetch_start) * 1000)
                    _save_web_search_debug(
                        url=url,
                        markdown_content=markdown_content,
                        success=True,
                        error=None,
                        visitor_id=visitor_id,
                        fetch_duration_ms=fetch_duration,
                        http_status=http_status,
                        debug_enabled=debug_enabled
                    )
                    return markdown_content

    except asyncio.TimeoutError:
        error_msg = f"Timeout after {timeout}s"
        if log:
            log.warning("URL Fetch", f"Timeout fetching {url[:50]}... (>{timeout}s)")

        # Save timeout to debug
        fetch_duration = int((time.time() - fetch_start) * 1000)
        _save_web_search_debug(
            url=url,
            markdown_content=None,
            success=False,
            error=error_msg,
            visitor_id=visitor_id,
            fetch_duration_ms=fetch_duration,
            http_status=http_status,
            debug_enabled=debug_enabled
        )
        return None

    except Exception as e:
        error_msg = str(e)[:50]
        if log:
            log.warning("URL Fetch", f"Error fetching {url[:50]}...: {error_msg}")

        # Save error to debug
        fetch_duration = int((time.time() - fetch_start) * 1000)
        _save_web_search_debug(
            url=url,
            markdown_content=None,
            success=False,
            error=error_msg,
            visitor_id=visitor_id,
            fetch_duration_ms=fetch_duration,
            http_status=http_status,
            debug_enabled=debug_enabled
        )
        return None


def _save_web_search_debug(
    url: str,
    markdown_content: Optional[str],
    success: bool,
    error: Optional[str] = None,
    visitor_id: Optional[str] = None,
    fetch_duration_ms: Optional[int] = None,
    http_status: Optional[int] = None,
    debug_enabled: bool = True
) -> None:
    """Save web search fetch to tidio/debug/web_search/ folder.

    Logs fetched URL content before it's processed by AI, following the same
    pattern as ai_requests/ai_responses logging.

    Args:
        url: URL that was fetched
        markdown_content: Converted markdown content (or None if failed)
        success: Whether fetch succeeded
        error: Error message if failed
        visitor_id: Optional visitor ID for filename (first 8 chars used)
        fetch_duration_ms: Time taken to fetch in milliseconds
        http_status: HTTP status code (200, 404, 500, etc.)
        debug_enabled: Whether debug logging is enabled
    """
    if not debug_enabled:
        return

    try:
        # Create debug directory
        debug_dir = Path(__file__).parent.parent / "debug" / "web_search"
        debug_dir.mkdir(parents=True, exist_ok=True)

        # Create filename with timestamp (same format as ai_requests/ai_responses)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        visitor_suffix = f"_{visitor_id[:8]}" if visitor_id else ""
        filename = f"{visitor_suffix}_{timestamp}_fetch.json" if visitor_id else f"{timestamp}_fetch.json"

        # Prepare debug data
        debug_data = {
            "timestamp": timestamp,
            "visitor_id": visitor_id,
            "url": url,
            "fetch_duration_ms": fetch_duration_ms,
            "success": success,
            "content": {
                "markdown_size": len(markdown_content) if markdown_content else 0,
                "markdown_content": markdown_content if markdown_content else None
            } if success else None,
            "metadata": {
                "http_status": http_status,
                "timeout": 5
            },
            "error": error
        }

        # Write to file
        file_path = debug_dir / filename
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(debug_data, f, indent=2, ensure_ascii=False)

        try:
            if log:
                log.debug(
                    "[WEB_SEARCH_DEBUG] Saved",
                    f"File: {filename} | Size: {len(markdown_content) if markdown_content else 0} chars",
                    visitor_id=visitor_id
                )
        except Exception:
            pass  # Logging failed - continue silently

    except Exception:
        pass  # Debug save failed - don't break main flow


__all__ = [
    "is_image_url",
    "clean_markdown",
    "load_prompt",
    "clean_user_question",
    "convert_image_url_to_base64",
    "extract_visitor_name",
    "extract_capsolver_urls",
    "fetch_url_as_markdown",
]
