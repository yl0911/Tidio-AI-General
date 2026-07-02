"""Message formatting utilities - ported from old system."""

from __future__ import annotations

from datetime import datetime
from typing import List, Dict, Any

from .text import is_image_url, convert_image_url_to_base64
from ..logging import log
from ..db.helpers import log_error_to_db


def format_conversation(
    messages: List[Dict[str, Any]],
    exclude_last_n: int = 0,
    operator_bot_id: int = 2655733,
    operator_joyce_id: int = 2654895,
    operator_lola_id: int = 3397168,
    include_full_timestamp: bool = True
) -> str:
    """Format conversation messages for display.

    Args:
        messages: All messages in the conversation
        exclude_last_n: Number of messages to exclude from the end (for avoiding duplicates)
        operator_bot_id: Bot operator ID
        operator_joyce_id: Joyce operator ID
        operator_lola_id: Lola operator ID
        include_full_timestamp: If True, format as "[YYYY-MM-DD HH:MM:SS] Sender: message"
                                If False, format as "Sender (HH:MM:SS): message" (legacy)

    Returns:
        Formatted conversation string
    """
    # Include ALL messages - no artificial limits
    # This ensures AI receives complete conversation context

    # If we need to exclude messages, remove them before processing
    if exclude_last_n > 0:
        messages_to_format = messages[:-exclude_last_n] if len(messages) > exclude_last_n else []
    else:
        messages_to_format = messages

    recent_messages = messages_to_format

    conversation = []
    for msg in recent_messages:
        # Defensive check: skip if message is not a dict (API sometimes returns int in list)
        if not isinstance(msg, dict):
            continue

        try:
            msg_type = msg.get('type', '')
            message_content = msg.get('message', {})
            time_sent = msg.get('time_sent', 0)

            # Convert timestamp to time string (full or short format)
            if time_sent:
                if include_full_timestamp:
                    # Full format: [YYYY-MM-DD HH:MM:SS]
                    time_str = datetime.fromtimestamp(time_sent).strftime('%Y-%m-%d %H:%M:%S')
                else:
                    # Legacy format: (HH:MM:SS)
                    time_str = datetime.fromtimestamp(time_sent).strftime('%H:%M:%S')
            else:
                if include_full_timestamp:
                    time_str = '1970-01-01 00:00:00'
                else:
                    time_str = '00:00:00'

            # Extract text from message
            text = None
            if isinstance(message_content, dict):
                content_type = message_content.get('type', '')

                # FILTER: Skip internal operator notes (not visible to visitors or AI)
                if content_type == 'internalText':
                    continue  # Skip this message entirely

                # CRITICAL FIX: Include system messages for complete context
                # Previously filtered these out - now we preserve them
                # This includes: operatorOpenConversation, operatorJoinConversation, operatorTransferConversation, etc.
                if content_type in ['operatorOpenConversation', 'operatorLeaveConversation',
                                   'operatorJoinConversation', 'operatorTransferConversation',
                                   'operatorStatusChange', 'conversationStatusChange']:
                    # Include system events in output with descriptive format
                    text = f"[{content_type}]"

                elif content_type == 'text':
                    # Replace embedded newlines with escaped version to prevent message truncation
                    # When messages contain \n, they must not be confused with message separators
                    text = message_content.get('message', '').replace('\n', '\\n')
                elif content_type == 'url':
                    # Handle image/URL messages from Tidio
                    text = message_content.get('url', '')
                elif content_type == 'file':
                    # Handle file attachments
                    text = message_content.get('url', '') or message_content.get('name', '')
                elif content_type == 'formResponse':
                    # Handle form responses (defensive check for malformed data)
                    form_response = message_content.get('formResponse', {})
                    if isinstance(form_response, dict):
                        form_data = form_response.get('data', [])
                        if isinstance(form_data, list):
                            text = "Form Response: " + ", ".join([f"{item.get('name', '')}: {item.get('value', '')}" for item in form_data if isinstance(item, dict)])
                        else:
                            text = "Form Response: [Invalid data structure]"
                    else:
                        text = "Form Response: [Invalid formResponse structure]"
                elif content_type == 'buttons':
                    text = message_content.get('message', '') + " [Button options shown]"
                else:
                    text = str(message_content)
            else:
                text = str(message_content)

            # Determine the sender in the format expected by analyze_message
            if msg_type == 'visitor':
                sender = "Visitor"
            elif msg_type == 'operator':
                operator_id = msg.get('operator_id', 0)
                # Check if it's the bot or human operators
                if operator_id == operator_bot_id:
                    sender = "Bot"
                elif operator_id in [operator_joyce_id, operator_lola_id]:
                    sender = "Operator"
                else:
                    sender = "Bot" if msg.get('auto') == '1' else "Operator"
            elif msg_type == 'log':
                # Log messages show system events
                sender = "System"
            else:
                # Include other message types with their type as sender
                sender = f"[{msg_type}]"

            if text and text.strip():  # Only add non-empty messages
                if include_full_timestamp:
                    # New format: [DATE TIME] Sender: message
                    conversation.append(f"[{time_str}] {sender}: {text}")
                else:
                    # Legacy format: Sender (TIME): message
                    conversation.append(f"{sender} ({time_str}): {text}")

        except Exception as e:
            # Skip malformed messages instead of crashing
            continue

    return "\n".join(conversation)


def format_timestamp(timestamp: float) -> str:
    """Format Unix timestamp to HH:MM:SS string.

    Args:
        timestamp: Unix timestamp

    Returns:
        Formatted time string
    """
    if timestamp:
        return datetime.fromtimestamp(timestamp).strftime('%H:%M:%S')
    return '00:00:00'


def format_service_name(topic: str) -> str:
    """Format service/captcha names with proper capitalization and spacing.

    Converts various formats (underscores, spaces, mixed case) to proper display format.
    Examples:
        - "recaptcha_v3" → "ReCaptcha V3"
        - "recaptcha v2" → "ReCaptcha V2"
        - "hcaptcha_enterprise" → "hCaptcha Enterprise"
        - "datadome" → "DataDome"
        - "pricing" → "pricing" (non-service terms unchanged)

    Args:
        topic: Raw topic string from AI or keyword matching

    Returns:
        Formatted topic string with proper capitalization
    """
    if not topic:
        return topic

    # Normalize: convert to lowercase and replace underscores with spaces for comparison
    normalized = topic.lower().replace('_', ' ')

    # Mapping of normalized forms to properly formatted names
    # Primary: direct service names
    service_map = {
        # ReCaptcha variants
        "recaptcha v3": "ReCaptcha V3",
        "recaptcha v2": "ReCaptcha V2",
        "recaptcha enterprise": "ReCaptcha Enterprise",
        "recaptcha": "reCAPTCHA",

        # hCaptcha variants
        "hcaptcha enterprise": "hCaptcha Enterprise",
        "hcaptcha": "hCaptcha",

        # FunCaptcha
        "funcaptcha": "FunCaptcha",

        # GeeTest variants
        "geetest v4": "GeeTest V4",
        "geetest": "GeeTest",

        # Turnstile / Cloudflare
        "cloudflare turnstile": "Cloudflare Turnstile",
        "turnstile": "Cloudflare Turnstile",

        # DataDome variants
        "datadome enterprise": "DataDome Enterprise",
        "datadome": "DataDome",

        # Other services
        "akamai": "Akamai",
        "imperva": "Imperva",
        "incapsula": "Imperva",
        "perimeter x": "PerimeterX",
        "perimeterx": "PerimeterX",
        "kasada": "Kasada",
        "aws waf": "AWS WAF",
        "aws": "AWS WAF",
        "cloudflare": "Cloudflare",

        # Generic topics (keep as-is)
        "pricing": "pricing",
        "troubleshooting": "troubleshooting",
        "general help": "general help",
    }

    # Check if normalized version matches any known service
    if normalized in service_map:
        return service_map[normalized]

    # If no exact match, try partial matching for compound topics
    # e.g., "imperva, akamai, datadome" → "Imperva, Akamai, DataDome"
    if "," in normalized:
        parts = [part.strip() for part in normalized.split(",")]
        formatted_parts = [format_service_name(part) for part in parts]
        return ", ".join(formatted_parts)

    # Return original if no match found (preserve case from input if it's not a known service)
    return topic


async def convert_messages_to_openai_format(
    messages: List[Dict[str, Any]],
    operator_bot_id: int = 2655733,
    operator_joyce_id: int = 2654895,
    operator_lola_id: int = 3397168,
    visitor_id: str = None,
    visitor_name: str = None,
    visitor_email: str = None
) -> List[Dict[str, Any]]:
    """Convert filtered messages to OpenAI chat format with multimodal support.

    Each message becomes a separate object with proper role designation.
    Image URLs are converted to base64 data URIs for AI vision capabilities.

    Args:
        messages: Filtered list of message dicts (timestamp-filtered)
        operator_bot_id: Bot operator ID
        operator_joyce_id: Joyce operator ID
        operator_lola_id: Lola operator ID
        visitor_id: Optional visitor ID for logging
        visitor_name: Optional visitor name
        visitor_email: Optional visitor email

    Returns:
        List of OpenAI format message dicts with multimodal support:
        [
            {"role": "user", "content": "visitor message"},
            {"role": "user", "content": [{"type": "text", "text": "..."}, {"type": "image_url", "image_url": {...}}]},
            {"role": "assistant", "content": "bot message"},
            ...
        ]
    """
    openai_messages = []

    if not messages:
        return openai_messages

    for msg in messages:
        # Defensive check: skip if message is not a dict
        if not isinstance(msg, dict):
            continue

        try:
            msg_type = msg.get('type', '')
            message_content = msg.get('message', {})

            # Skip system/log messages
            if msg_type in ['log', 'system']:
                continue

            # Extract text from message
            text = None
            if isinstance(message_content, dict):
                # Skip if this is a system message based on content type
                content_type = message_content.get('type', '')
                if content_type in ['operatorOpenConversation', 'operatorLeaveConversation',
                                   'operatorJoinConversation', 'operatorTransferConversation',
                                   'operatorStatusChange', 'conversationStatusChange']:
                    continue

                # Track if this is an image message (for multimodal handling)
                is_image_message = False
                image_base64 = None

                if content_type == 'text':
                    text = message_content.get('message', '')
                    # CHECK: Is this text actually an image URL? (Tidio sends images as text!)
                    if text and is_image_url(text):
                        is_image_message = True
                        try:
                            log.system("[IMAGE]", f"Converting TEXT image URL to base64: {text[:80]}...")
                            image_base64 = await convert_image_url_to_base64(text)
                            if image_base64:
                                log.success("[IMAGE]", f"Text image base64 conversion complete: {len(image_base64)} chars")
                            else:
                                # Fallback if conversion returns empty
                                log.warning("[IMAGE]", f"Text image base64 conversion returned empty, using URL as text")
                                is_image_message = False
                                text = f"[Image: {text}]"
                        except Exception as e:
                            # Fallback: send URL as text if conversion fails
                            log.warning("[IMAGE]", f"Text image base64 conversion failed: {str(e)[:100]}, using URL as text")
                            # Log to MongoDB
                            log_error_to_db(
                                error_type="image",
                                error_code="IMAGE_BASE64_INVALID",
                                message=f"Text image base64 conversion failed: {str(e)[:200]}",
                                component="formatting",
                                severity="warning",
                                visitor_id=visitor_id,
                                details={"image_url": text[:200] if text else None, "error_type": type(e).__name__}
                            )
                            is_image_message = False
                            text = f"[Image: {text}]"
                elif content_type == 'url':
                    url = message_content.get('url', '')
                    if is_image_url(url):
                        # Convert image URL to base64 for AI vision
                        is_image_message = True
                        try:
                            log.system("[IMAGE]", f"Converting Tidio image to base64: {url[:80]}...")
                            image_base64 = await convert_image_url_to_base64(url)
                            if image_base64:
                                log.success("[IMAGE]", f"Base64 conversion complete: {len(image_base64)} chars")
                            else:
                                # Fallback if conversion returns empty
                                log.warning("[IMAGE]", f"Base64 conversion returned empty, using URL as text")
                                is_image_message = False
                                text = f"[Image: {url}]"
                        except Exception as e:
                            # Fallback: send URL as text if conversion fails
                            log.warning("[IMAGE]", f"Base64 conversion failed: {str(e)[:100]}, using URL as text")
                            # Log to MongoDB
                            log_error_to_db(
                                error_type="image",
                                error_code="IMAGE_BASE64_INVALID",
                                message=f"URL type base64 conversion failed: {str(e)[:200]}",
                                component="formatting",
                                severity="warning",
                                visitor_id=visitor_id,
                                details={"image_url": url[:200] if url else None, "error_type": type(e).__name__}
                            )
                            is_image_message = False
                            text = f"[Image: {url}]"
                    else:
                        text = url
                elif content_type == 'file':
                    url = message_content.get('url', '') or message_content.get('name', '')
                    if url and is_image_url(url):
                        # Convert image file URL to base64 for AI vision
                        is_image_message = True
                        try:
                            log.system("[IMAGE]", f"Converting file image to base64: {url[:80]}...")
                            image_base64 = await convert_image_url_to_base64(url)
                            if image_base64:
                                log.success("[IMAGE]", f"File base64 conversion complete: {len(image_base64)} chars")
                            else:
                                is_image_message = False
                                text = f"[File: {url}]"
                        except Exception as e:
                            log.warning("[IMAGE]", f"File base64 conversion failed: {str(e)[:100]}")
                            # Log to MongoDB
                            log_error_to_db(
                                error_type="image",
                                error_code="IMAGE_BASE64_INVALID",
                                message=f"File type base64 conversion failed: {str(e)[:200]}",
                                component="formatting",
                                severity="warning",
                                visitor_id=visitor_id,
                                details={"image_url": url[:200] if url else None, "error_type": type(e).__name__}
                            )
                            is_image_message = False
                            text = f"[File: {url}]"
                    else:
                        text = url or message_content.get('name', '')
                elif content_type == 'formResponse':
                    form_response = message_content.get('formResponse', {})
                    if isinstance(form_response, dict):
                        form_data = form_response.get('data', [])
                        if isinstance(form_data, list):
                            text = "Form Response: " + ", ".join([
                                f"{item.get('name', '')}: {item.get('value', '')}"
                                for item in form_data if isinstance(item, dict)
                            ])
                        else:
                            text = "Form Response: [Invalid data structure]"
                    else:
                        text = "Form Response: [Invalid formResponse structure]"
                elif content_type == 'buttons':
                    text = message_content.get('message', '') + " [Button options shown]"
                elif content_type == 'html':
                    # Email reply - extract the message content
                    text = message_content.get('message', '')
                    # Add subject if available for context
                    subject = message_content.get('subject', '')
                    if subject and text:
                        text = f"[Email Reply - Subject: {subject}]\n{text}"
                else:
                    text = str(message_content)
            else:
                text = str(message_content)

            # Skip if no content (text or image)
            if not is_image_message and (not text or not text.strip()):
                continue

            # Determine the role and operator name based on sender
            operator_name = "Unknown"
            if msg_type == 'visitor':
                role = "user"
                operator_name = "Visitor"
            elif msg_type == 'operator':
                operator_id = msg.get('operator_id', 0)
                # Check if it's the bot or human operators
                if operator_id == operator_bot_id:
                    role = "assistant"
                    operator_name = "Workflow"
                elif operator_id == operator_joyce_id:
                    role = "assistant"
                    operator_name = "Joyce"
                elif operator_id == operator_lola_id:
                    role = "assistant"
                    operator_name = "Lola"
                else:
                    # Default based on auto flag or unknown
                    role = "assistant" if msg.get('auto') == '1' else "assistant"
                    operator_name = "Workflow" if msg.get('auto') == '1' else "Unknown Operator"
            else:
                # Skip unknown message types
                continue

            # Add message to OpenAI format list
            if is_image_message and image_base64:
                # CRITICAL: Validate base64 is actually a data URI (not external URL)
                if not image_base64.startswith("data:image"):
                    # Invalid base64 (external URL slipped through), fall back to text description
                    log.warning("[IMAGE]", f"Invalid base64 format (not data URI), using text fallback")
                    openai_messages.append({
                        "role": role,
                        "content": f"[{operator_name} sent an image]"
                    })
                # CRITICAL: OpenAI API only allows images in "user" role messages
                # Assistant messages with images cause schema validation errors
                elif role == "assistant":
                    # Convert operator/bot images to text description
                    log.system("[IMAGE]", f"Converting {operator_name} image to text (images not allowed in assistant role)")
                    openai_messages.append({
                        "role": role,
                        "content": f"[{operator_name} sent an image]"
                    })
                else:
                    # Build multimodal content array for visitor images only
                    # Format: "Username sent an image: " + image
                    sender_label = visitor_name if visitor_name and msg_type == 'visitor' else operator_name
                    content_array = [
                        {"type": "text", "text": f"{sender_label} sent an image: "},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_base64,
                                "detail": "high"
                            }
                        }
                    ]
                    openai_messages.append({
                        "role": role,
                        "content": content_array
                    })
            elif text and text.strip():
                # Regular text message
                openai_messages.append({
                    "role": role,
                    "content": text.strip() if text else ""
                })

        except Exception:
            # Skip malformed messages instead of crashing
            continue

    return openai_messages


__all__ = [
    "format_conversation",
    "format_timestamp",
    "format_service_name",
    "convert_messages_to_openai_format",
]
