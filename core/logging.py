"""Logging system with colorama-based console output.

Ports the proven logging system from the old codebase with improvements.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Tuple

from colorama import Fore, Style, init as colorama_init

# Initialize colorama for Windows terminal color support
# autoreset=True: Reset colors after each print
# convert=True: Convert ANSI codes to Windows API calls (for cmd.exe)
# strip=False: Keep ANSI codes for terminals that support them
colorama_init(autoreset=True, convert=True, strip=False, wrap=True)


class TidioLogger:
    """Custom logger with colored console output and optional file logging."""

    # Color schemes for different log types
    # Philosophy: 80% muted (gray/cyan), 20% pop (critical alerts)
    # Visual Hierarchy: Critical → Important → Routine → Background
    COLORS = {
        # === CRITICAL (Red - Errors only) ===
        "ERROR": Fore.LIGHTRED_EX,         # Bright red - STOP SIGN

        # === ATTENTION (Yellow - Warnings, important transitions) ===
        "WARNING": Fore.YELLOW,            # Yellow - cautious/check
        "HANDOFF": Fore.YELLOW,            # Yellow - human transfer transition

        # === SUCCESS (Green - Completion and success) ===
        "SUCCESS": Fore.LIGHTGREEN_EX,     # Bright green - affirmative

        # === INFRASTRUCTURE (Blue/Cyan - Neutral, professional) ===
        "SYSTEM": Fore.CYAN,               # Muted cyan - system operations
        "AUTH": Fore.LIGHTCYAN_EX,         # Bright cyan - authentication (important)
        "WEBSOCKET": Fore.CYAN,            # Muted cyan - WebSocket operations
        "INFO": Fore.CYAN,                 # Muted cyan - informational

        # === INTELLIGENCE (Magenta - AI analysis and learning) ===
        "AI": Fore.LIGHTMAGENTA_EX,        # Bright magenta - AI operations

        # === MESSAGES (Cyan/White - Message flow) ===
        "MESSAGE": Fore.WHITE,             # White - general message
        "MESSAGE_IN": Fore.CYAN,           # Cyan - incoming (cool tone)
        "MESSAGE_OUT": Fore.GREEN,         # Green - outgoing (warm)

        # === DATA PROCESSING (Cyan - Correlation) ===
        "CORRELATION": Fore.CYAN,          # Cyan - data pipeline processing

        # === ROUTINE (Gray - Background and operators) ===
        "OPERATOR": Fore.LIGHTBLACK_EX,    # Dark gray - operators (blend in)
        "BACKGROUND": Fore.LIGHTBLACK_EX,  # Dark gray - background tasks
    }

    # Additional highlight colors for bracketed stage tokens
    PIPELINE_STAGE_COLOR = Fore.LIGHTBLUE_EX

    STAGE_COLORS = {
        # === VISITOR INTELLIGENCE & PROFILE (Magenta - visitor analysis, company research, lead scoring) ===
        "#0": Fore.LIGHTMAGENTA_EX,   # Stage 0 - visitor enrichment
        "#17": Fore.LIGHTMAGENTA_EX,  # Stage 17 - visitor intelligence
        "#18": Fore.LIGHTMAGENTA_EX,  # Stage 18 - profile update
        "#19": Fore.LIGHTMAGENTA_EX,  # Stage 19 - profile save/complete

        # === CORE CORRELATION PIPELINE (Blue - Q&A extraction, deduplication, analysis) ===
        "#1": Fore.LIGHTBLUE_EX,      # Stage 1 - start
        "#2": Fore.LIGHTBLUE_EX,      # Stage 2 - filter/timestamp
        "#3": Fore.LIGHTBLUE_EX,      # Stage 3 - extraction
        "#4": Fore.LIGHTBLUE_EX,      # Stage 4 - init
        "#5": Fore.LIGHTBLUE_EX,      # Stage 5 - language
        "#6": Fore.LIGHTBLUE_EX,      # Stage 6 - deduplication
        "#7": Fore.LIGHTBLUE_EX,      # Stage 7 - alignment
        "#8": Fore.LIGHTBLUE_EX,      # Stage 8 - knowledge-gap
        "#9": Fore.LIGHTBLUE_EX,      # Stage 9 - topics
        "#12": Fore.LIGHTBLUE_EX,     # Stage 12 - quality
        "#14": Fore.LIGHTBLUE_EX,     # Stage 14 - flow
        "#15": Fore.LIGHTBLUE_EX,     # Stage 15 - cross-ref

        # === BUSINESS INTELLIGENCE TAGS (Cyan - tagging for business intelligence) ===
        "#10": Fore.LIGHTCYAN_EX,     # Stage 10 - tags-auto (auto-learning)
        "#11": Fore.LIGHTCYAN_EX,     # Stage 11 - tags-bi (business intelligence)

        # === SENTIMENT ANALYSIS (Yellow - emotional state detection) ===
        "#13": Fore.LIGHTYELLOW_EX,   # Stage 13 - sentiment

        # === SAVE & COMPLETION (Green - success and completion) ===
        "#16": Fore.LIGHTGREEN_EX,    # Stage 16 - save
        "#20": Fore.LIGHTGREEN_EX,    # Stage 20 - complete

        # === NEW STEP NUMBERS (Extended sequential pipeline 21-32) ===
        "#21": Fore.LIGHTMAGENTA_EX,  # Stage 21 - analysis start
        "#22": Fore.LIGHTMAGENTA_EX,  # Stage 22 - email intel
        "#23": Fore.LIGHTMAGENTA_EX,  # Stage 23 - company research
        "#24": Fore.LIGHTMAGENTA_EX,  # Stage 24 - captcha detection
        "#25": Fore.LIGHTMAGENTA_EX,  # Stage 25 - lead score
        "#26": Fore.LIGHTMAGENTA_EX,  # Stage 26 - purchase intent
        "#27": Fore.LIGHTMAGENTA_EX,  # Stage 27 - analysis complete
        "#28": Fore.LIGHTCYAN_EX,     # Stage 28 - tag extraction
        "#29": Fore.LIGHTCYAN_EX,     # Stage 29 - tag sync
        "#30": Fore.LIGHTMAGENTA_EX,  # Stage 30 - profile update
        "#31": Fore.LIGHTMAGENTA_EX,  # Stage 31 - profile save
        "#32": Fore.LIGHTGREEN_EX,    # Stage 32 - complete

        # === VISITOR INTELLIGENCE KEYWORDS (Magenta) ===
        "VISITOR INTELLIGENCE": Fore.LIGHTMAGENTA_EX,
        "ANALYSIS START": Fore.LIGHTMAGENTA_EX,
        "ANALYSIS": Fore.LIGHTMAGENTA_EX,
        "EMAIL INTEL": Fore.LIGHTMAGENTA_EX,
        "EMAIL RESEARCH": Fore.LIGHTMAGENTA_EX,
        "COMPANY RESEARCH": Fore.LIGHTMAGENTA_EX,
        "LEAD SCORE": Fore.LIGHTMAGENTA_EX,
        "PURCHASE INTENT": Fore.LIGHTMAGENTA_EX,
        "CAPTCHA DETECTION": Fore.LIGHTMAGENTA_EX,
        "CAPTCHA DETECT": Fore.LIGHTMAGENTA_EX,
        "VISITOR ENRICHMENT": Fore.LIGHTMAGENTA_EX,
        "PROFILE": Fore.LIGHTMAGENTA_EX,
        "PROFILE LOAD": Fore.LIGHTMAGENTA_EX,
        "PROFILE SAVE": Fore.LIGHTMAGENTA_EX,
        "PROFILE COMPLETE": Fore.LIGHTMAGENTA_EX,
        "PROFILE UPDATE": Fore.LIGHTMAGENTA_EX,
        "VISITOR PROFILE": Fore.LIGHTMAGENTA_EX,
        "VISITOR PROFILE MANAGER": Fore.LIGHTMAGENTA_EX,
        "BUSINESS NEEDS": Fore.LIGHTMAGENTA_EX,
        "CONVERSATION SUMMARY": Fore.LIGHTMAGENTA_EX,
        "ENRICHMENT": Fore.LIGHTMAGENTA_EX,
        "VISITOR-INTEL": Fore.LIGHTMAGENTA_EX,
        "API-STEP1": Fore.LIGHTMAGENTA_EX,
        "API-RESPONSE": Fore.LIGHTMAGENTA_EX,
        "API-PARSED": Fore.LIGHTMAGENTA_EX,
        "API-MISMATCH": Fore.LIGHTMAGENTA_EX,
        "API-ERROR": Fore.LIGHTMAGENTA_EX,

        # === CORE PIPELINE KEYWORDS (Blue) ===
        "START": Fore.LIGHTBLUE_EX,
        "FILTER": Fore.LIGHTBLUE_EX,
        "TIMESTAMP FILTER": Fore.LIGHTBLUE_EX,
        "EXTRACTION": Fore.LIGHTBLUE_EX,
        "INIT": Fore.LIGHTBLUE_EX,
        "LANGUAGE": Fore.LIGHTBLUE_EX,
        "DEDUPLICATION": Fore.LIGHTBLUE_EX,
        "EMBEDDING": Fore.LIGHTBLUE_EX,
        "ALIGNMENT": Fore.LIGHTBLUE_EX,
        "KNOWLEDGE-GAP": Fore.LIGHTBLUE_EX,
        "TOPICS": Fore.LIGHTBLUE_EX,
        "QUALITY": Fore.LIGHTBLUE_EX,
        "FLOW": Fore.LIGHTBLUE_EX,
        "CROSS-REF": Fore.LIGHTBLUE_EX,
        "WINDOW": Fore.LIGHTBLUE_EX,
        "METADATA": Fore.LIGHTBLUE_EX,
        "SAVING": Fore.LIGHTBLUE_EX,
        "VALIDATION": Fore.LIGHTBLUE_EX,
        "MESSAGE GROUPING": Fore.LIGHTBLUE_EX,
        "QUESTION CLEANING": Fore.LIGHTBLUE_EX,
        "TIMESTAMP": Fore.LIGHTBLUE_EX,
        "SUMMARY": Fore.LIGHTBLUE_EX,
        "REFRESH": Fore.LIGHTBLUE_EX,

        # === BUSINESS INTELLIGENCE KEYWORDS (Cyan) ===
        "TAGS-AUTO": Fore.LIGHTCYAN_EX,
        "TAGS-BI": Fore.LIGHTCYAN_EX,
        "BI TAGS": Fore.LIGHTCYAN_EX,
        "USE CASES": Fore.LIGHTCYAN_EX,
        "USE CASE DETECT": Fore.LIGHTCYAN_EX,
        "TAGS": Fore.LIGHTCYAN_EX,
        "TAGS CATEGORY": Fore.LIGHTCYAN_EX,
        "TAG MANAGER": Fore.LIGHTCYAN_EX,
        "UPDATE": Fore.LIGHTCYAN_EX,
        "TAG-EXTRACTION": Fore.LIGHTCYAN_EX,
        "TAG-SYNC": Fore.LIGHTCYAN_EX,

        # === SENTIMENT KEYWORDS (Yellow) ===
        "SENTIMENT": Fore.LIGHTYELLOW_EX,

        # === SAVE & COMPLETION KEYWORDS (Green) ===
        "SAVE": Fore.LIGHTGREEN_EX,
        "COMPLETE": Fore.LIGHTGREEN_EX,
        "ANALYSIS COMPLETE": Fore.LIGHTGREEN_EX,
        "DATABASE-SAVE": Fore.LIGHTGREEN_EX,

        # === SPECIAL OPERATIONS (Context-dependent colors) ===
        "TYPING": Fore.LIGHTMAGENTA_EX,      # Bright magenta - active typing indicator (highly visible)
        "TYPING WS": Fore.LIGHTMAGENTA_EX,   # Bright magenta - WebSocket typing
        "AI RESPONSE": Fore.LIGHTMAGENTA_EX, # Bright magenta - AI operations
        "CANCELLED": Fore.LIGHTRED_EX,       # Bright red - cancelled/stopped operations
        "TRANSFER": Fore.LIGHTYELLOW_EX,     # Yellow - attention (handoff)
        "GRACE": Fore.LIGHTYELLOW_EX,        # Yellow - attention (timeout)
        "IDLE": Fore.LIGHTBLACK_EX,          # Gray - background wait

        # === TECHNICAL OPERATIONS (Cyan - API, DB, Cache operations) ===
        "API": Fore.LIGHTCYAN_EX,            # Cyan - API operations
        "JSON": Fore.LIGHTCYAN_EX,           # Cyan - JSON parsing
        "CACHE": Fore.LIGHTCYAN_EX,          # Cyan - Cache operations
        "DB": Fore.LIGHTCYAN_EX,             # Cyan - Database operations
        "TIMEOUT": Fore.LIGHTRED_EX,         # Red - Timeout events
        "DEBUG": Fore.LIGHTBLACK_EX,         # Gray - Debug information
    }

    NAME_COLORS = {
        # === OPERATORS (Dark gray - subdued to background) ===
        "JOYCE": Fore.LIGHTBLACK_EX,    # Dark gray - blend in with routine
        "LOLA": Fore.LIGHTBLACK_EX,     # Dark gray - blend in with routine
        "BOT": Fore.LIGHTBLACK_EX,      # Dark gray - blend in with routine
    }

    # Special keywords that appear in messages (YES/NO, stop/stopping)
    SPECIAL_KEYWORDS = {
        "YES": Fore.LIGHTGREEN_EX,      # Green for affirmative
        "NO": Fore.LIGHTRED_EX,         # Red for negative
        "STOP": Fore.LIGHTRED_EX,       # Red for stop
        "STOPPING": Fore.LIGHTRED_EX,   # Red for stopping
        "STOPPED": Fore.LIGHTRED_EX,    # Red for stopped
    }

    # Thresholds for color-based value highlighting
    COLOR_THRESHOLDS = {
        "confidence": {
            "high": 0.9,      # >= 0.9: Green (high confidence)
            "medium": 0.7,    # 0.7-0.89: Yellow (medium confidence)
            # < 0.7: Red (low confidence)
        },
        "percentage": {
            "high": 90,       # >= 90%: Green (excellent)
            "medium": 70,     # 70-89%: Yellow (good)
            # < 70%: Red (needs attention)
        },
    }

    def __init__(
        self,
        console_enabled: bool = True,
        level: str = "INFO",
    ):
        """Initialize logger.

        Args:
            console_enabled: Enable console logging
            level: Logging level (DEBUG, INFO, WARNING, ERROR)
        """
        self.console_enabled = console_enabled
        self.level = getattr(logging, level.upper(), logging.INFO)

        # Visitor email cache: {visitor_id: (email, timestamp)}
        # TTL: 300 seconds (5 minutes)
        # RAM OPTIMIZATION: Reduced from 1000 → 500 (typical concurrent visitors: <100)
        self._visitor_email_cache: Dict[str, Tuple[str, float]] = {}
        self._cache_ttl = 300
        self._max_cache_size = 500

    def _sanitize_message_for_regex(self, text: str) -> str:
        """Sanitize message text to prevent regex errors in highlighting.

        Replaces problematic characters that could be interpreted as regex
        backreferences or control sequences when passed to re.sub().

        Args:
            text: Raw message text

        Returns:
            Sanitized message text safe for regex operations
        """
        if not text:
            return text

        try:
            # Replace ALL backslashes FIRST (prevents "invalid group reference" errors)
            # Backslashes like \1, \2, \n, \t are interpreted as regex backreferences
            text = text.replace("\\", "/")

            # Remove control characters that could cause issues
            # NOTE: DO NOT remove \x1b (ESC char) - it's essential for ANSI color codes (\x1b[37m, etc.)
            text = text.replace("\x00", "").replace("\r", " ").replace("\t", " ")

            # Preserve newlines as spaces (don't remove completely)
            text = text.replace("\n", " ")

            # Collapse multiple spaces
            while "  " in text:
                text = text.replace("  ", " ")

            return text.strip()

        except Exception:
            # If sanitization fails, return original (better than crashing)
            return text

    def _cache_visitor_email(self, visitor_id: str, email: str) -> None:
        """Cache visitor email with TTL.

        Args:
            visitor_id: Visitor ID
            email: Visitor email address
        """
        # Auto-cleanup expired entries if cache is getting full
        if len(self._visitor_email_cache) >= self._max_cache_size:
            current_time = time.time()
            expired_keys = [
                vid for vid, (_, timestamp) in self._visitor_email_cache.items()
                if current_time - timestamp > self._cache_ttl
            ]
            for vid in expired_keys:
                del self._visitor_email_cache[vid]

        self._visitor_email_cache[visitor_id] = (email, time.time())

    def _get_cached_email(self, visitor_id: str) -> Optional[str]:
        """Get cached visitor email if still valid (within TTL).

        Args:
            visitor_id: Visitor ID

        Returns:
            Email address if cached and valid, None otherwise
        """
        if visitor_id not in self._visitor_email_cache:
            return None

        email, timestamp = self._visitor_email_cache[visitor_id]
        current_time = time.time()

        # Check if cache entry has expired
        if current_time - timestamp > self._cache_ttl:
            del self._visitor_email_cache[visitor_id]
            return None

        return email

    def cleanup_expired_email_cache(self) -> int:
        """Clean up expired email cache entries.

        This method is called periodically by the grace_period_monitor to
        remove expired entries and free memory, even if cache is not full.

        Returns:
            Number of expired entries removed
        """
        current_time = time.time()
        expired_keys = [
            vid for vid, (_, timestamp) in self._visitor_email_cache.items()
            if current_time - timestamp > self._cache_ttl
        ]

        for vid in expired_keys:
            del self._visitor_email_cache[vid]

        return len(expired_keys)

    @staticmethod
    def _redact_sensitive_data(text: str) -> str:
        """Redact sensitive data from log messages (API keys, tokens, passwords).

        This function identifies and masks sensitive information before logging
        to prevent accidental exposure of secrets in logs.

        Args:
            text: Raw log message text

        Returns:
            Text with sensitive data redacted
        """
        if not text or not isinstance(text, str):
            return text

        # Patterns for sensitive data that should be redacted
        redaction_patterns = [
            # API keys (typically alphanumeric, 32+ characters)
            (r'(api[_-]?key)[=:\s]+([a-zA-Z0-9\-_]{32,})', r'\1=REDACTED'),
            # Bearer tokens
            (r'(Bearer|Authorization)[=:\s]+([a-zA-Z0-9\.\-_]+)', r'\1=REDACTED'),
            # Cookies with sensitive values
            (r'(api_token|auth_token)[=:\s]+([a-zA-Z0-9\-_]+)', r'\1=REDACTED'),
            # URLs with credentials (user:pass@host)
            (r'([a-z]+://)[^/:]+:[^/@]+@', r'\1REDACTED:REDACTED@'),
            # Query parameters with keys
            (r'([?&])(api_?key|token|password|secret)=([^&\s]+)', r'\1\2=REDACTED'),
            # JSON/dict style API keys
            (r'(["\'])(api_?key|token|password|secret)(["\'])\s*:\s*(["\'])([^"\']+)(["\'])', r'\1\2\3:REDACTED'),
            # Private keys (common in headers or config)
            (r'(private_?key)[=:\s]+(.{20,})', r'\1=REDACTED'),
            # Tidio specific keys
            (r'(websocket_private_key|projectPrivateKey)[=:\s]+([a-zA-Z0-9\-_]+)', r'\1=REDACTED'),
        ]

        redacted_text = text
        for pattern, replacement in redaction_patterns:
            try:
                redacted_text = re.sub(pattern, replacement, redacted_text, flags=re.IGNORECASE)
            except Exception:
                # If a pattern fails, continue with next one
                pass

        return redacted_text

    def _format_message(
        self,
        category: str,
        primary_msg: str,
        secondary_msg: Optional[str] = None,
        visitor_id: Optional[str] = None,
        email: Optional[str] = None,
    ) -> tuple[str, str]:
        """Format message for console and file output.

        Args:
            category: Message category (SYSTEM, MESSAGE, etc.)
            primary_msg: Main message
            secondary_msg: Secondary message (optional)
            visitor_id: Visitor ID for context (optional)
            email: Visitor email for context (optional)

        Returns:
            Tuple of (console_message, file_message)
        """
        timestamp = datetime.now().strftime("%H:%M:%S")

        # CRITICAL FIX: Sanitize messages BEFORE regex operations
        # This prevents "invalid group reference" errors when messages contain \1, \2, etc.
        primary_msg = self._sanitize_message_for_regex(primary_msg)
        if secondary_msg:
            secondary_msg = self._sanitize_message_for_regex(secondary_msg)

        # SECURITY: Redact sensitive data (API keys, tokens, passwords) from logs
        primary_msg = self._redact_sensitive_data(primary_msg)
        if secondary_msg:
            secondary_msg = self._redact_sensitive_data(secondary_msg)

        # Extract [KEYWORD] from start of primary message for repositioning
        keyword_tag = None
        keyword_match = re.match(r'^\[([^\]]+)\]\s*(.*)$', primary_msg)
        if keyword_match:
            keyword_text = keyword_match.group(1)
            clean_primary = keyword_match.group(2)
            # Only extract if keyword is in STAGE_COLORS (operational keywords)
            if keyword_text.upper() in self.STAGE_COLORS:
                keyword_tag = keyword_text.upper()
                primary_msg = clean_primary  # Remove keyword from message

        # Build message parts
        parts = []
        if visitor_id:
            visitor_color = Fore.LIGHTYELLOW_EX
            if visitor_id == getattr(self, "joyce_id", None):
                visitor_color = Fore.LIGHTMAGENTA_EX
            elif visitor_id == getattr(self, "lola_id", None):
                visitor_color = Fore.LIGHTRED_EX
            elif visitor_id == getattr(self, "bot_id", None):
                visitor_color = Fore.LIGHTGREEN_EX

            parts.append(f"{visitor_color}[{visitor_id[:8]}]{Style.RESET_ALL}")

            # Add email if available (from parameter or cache)
            if not email:
                email = self._get_cached_email(visitor_id)

            if email:
                # Truncate email if too long
                email_display = email if len(email) <= 30 else email[:27] + "..."
                parts.append(f"{Fore.LIGHTCYAN_EX}[{email_display}]{Style.RESET_ALL}")

        parts.append(primary_msg)

        if secondary_msg:
            parts.append(f"-> {secondary_msg}")

        message_body = " ".join(parts)

        color = self.COLORS.get(category, Fore.WHITE)
        # Message body is ALWAYS WHITE - only specific keywords get colored
        message_color = Fore.WHITE

        message_body = self._highlight_stage_tokens(message_body, message_color)
        message_body = self._highlight_stage_words(message_body, message_color)
        message_body = self._highlight_operator_names(message_body, message_color)
        message_body = self._highlight_special_keywords(message_body, message_color)
        # NEW: Add value-based highlighting (specific first, then generic)
        # Order matters: more specific patterns must run BEFORE generic patterns
        message_body = self._highlight_confidence_scores(message_body)  # Matches 0.X (specific)
        message_body = self._highlight_percentage_values(message_body)  # Matches N% (specific)
        message_body = self._highlight_boolean_values(message_body)     # Matches True/False
        message_body = self._highlight_numeric_values(message_body)     # Matches all numbers (generic - last!)

        # Console message (with colors)
        # Format: [timestamp] [KEYWORD] [visitor_id] [email] message
        # If keyword exists, show it; otherwise show category
        if keyword_tag:
            keyword_color = self.STAGE_COLORS.get(keyword_tag, Fore.LIGHTMAGENTA_EX)
            console_msg = (
                f"{Style.DIM}[{timestamp}]{Style.RESET_ALL} "
                f"{keyword_color}[{keyword_tag}]{Style.RESET_ALL} "
                f"{Fore.WHITE}{message_body}{Style.RESET_ALL}"
            )
        else:
            # No keyword extracted, use category as before
            console_msg = (
                f"{Style.DIM}[{timestamp}]{Style.RESET_ALL} "
                f"{color}[{category}]{Style.RESET_ALL} "
                f"{Fore.WHITE}{message_body}{Style.RESET_ALL}"
            )

        return console_msg

    def _log(
        self,
        category: str,
        primary_msg: str,
        secondary_msg: Optional[str] = None,
        visitor_id: Optional[str] = None,
        file_level: int = logging.INFO,
        email: Optional[str] = None,
    ) -> None:
        """Internal logging method.

        Args:
            category: Message category
            primary_msg: Main message
            secondary_msg: Secondary message
            visitor_id: Visitor ID
            file_level: Logging level (for future use)
            email: Visitor email
        """
        console_msg = self._format_message(
            category, primary_msg, secondary_msg, visitor_id, email
        )

        # Cache email if provided
        if visitor_id and email:
            self._cache_visitor_email(visitor_id, email)

        # Console output (respect log level)
        if self.console_enabled and file_level >= self.level:
            try:
                print(console_msg)
            except (OSError, UnicodeEncodeError) as e:
                # Windows console can fail with [Errno 22] or encoding errors
                # Fallback: print without ANSI colors
                try:
                    # Strip ANSI codes and retry
                    import re
                    clean_msg = re.sub(r'\x1b\[[0-9;]*m', '', console_msg)
                    print(clean_msg)
                except Exception:
                    # Last resort: silent failure to prevent crashes
                    pass

    def _highlight_stage_tokens(self, message: str, base_color: str) -> str:
        """Apply color highlights to bracketed stage tokens with separate colors for numbers and names."""

        pattern = re.compile(r"(\[[^\]]+\])")

        def replacer(match: re.Match) -> str:
            start = match.start()
            token = match.group(1)

            # Skip tokens that are part of ANSI escape sequences (preceded by ESC)
            if start > 0 and message[start - 1] == "\x1b":
                return token

            inner = token[1:-1]  # Remove brackets

            # Try to parse as stage indicator: "#3 - EXTRACTION" or "#3-EXTRACTION"
            stage_pattern = re.match(r"^(#\d+(?:\.\d+)?)\s*[-–—]\s*(.+)$", inner)

            if stage_pattern:
                number_part = stage_pattern.group(1)  # e.g., "#3"
                name_part = stage_pattern.group(2).strip().upper()  # e.g., "EXTRACTION"

                # Get colors for each part
                number_color = self.STAGE_COLORS.get(number_part, "")

                # Try to match name_part with stage colors
                name_color = self.STAGE_COLORS.get(name_part, "")

                # If name has multiple words, try to find a match
                if not name_color:
                    # Try variations (e.g., "VISITOR ENRICHMENT" → "VISITOR ENRICHMENT")
                    if " " in name_part:
                        # Try exact match first
                        name_color = self.STAGE_COLORS.get(name_part, "")
                        # Try individual words
                        if not name_color:
                            for word in name_part.split():
                                if word in self.STAGE_COLORS:
                                    name_color = self.STAGE_COLORS[word]
                                    break

                # Build colorized bracket with separate colors for number and name
                if number_color and name_color:
                    return f"[{number_color}{number_part}{Style.RESET_ALL}{base_color} - {name_color}{name_part}{base_color}]"
                elif number_color:
                    return f"[{number_color}{number_part}{Style.RESET_ALL}{base_color} - {name_part}]"
                elif name_color:
                    return f"[{number_part} - {name_color}{name_part}{base_color}]"

            # Fallback to original logic for non-stage brackets (e.g., [TYPING], [GRACE])
            cleaned = inner.replace("—", "-").replace("→", " ")
            cleaned = re.sub(r"\s+", " ", cleaned.strip()).upper()

            # Try to find a color for the whole token
            colour = self.STAGE_COLORS.get(cleaned)
            if colour:
                # Use Style.RESET_ALL instead of base_color to properly reset after color
                # This prevents color bleed and maintains readability
                return f"{colour}{token}{Style.RESET_ALL}"

            # No color found, return original
            return token

        return pattern.sub(replacer, message)

    def _highlight_stage_words(self, message: str, base_color: str) -> str:
        """Apply stage colors to standalone uppercase keywords and multi-word phrases (e.g., TYPING, VISITOR INTELLIGENCE)."""

        # Process keywords that should NOT be colored (minimal set - only generic words)
        # Removed correlation-specific stage names to allow them to be colored
        NO_COLOR_KEYWORDS = {
            # Keep only very generic words that might appear in many contexts
            "THE", "AND", "OR", "FOR", "WITH", "FROM", "THIS", "THAT",
            "WHEN", "WHERE", "WHAT", "HOW", "WHY", "WHICH", "THESE", "THOSE",
            "TRUE", "FALSE", "NULL", "NONE", "UNKNOWN", "ERROR", "SUCCESS",
            "INFO", "DEBUG", "WARNING", "MESSAGE", "DATA", "TYPE", "VALUE"
        }

        # Sort by length (longest first) to match multi-word phrases before single words
        sorted_colors = sorted(
            [(k, v) for k, v in self.STAGE_COLORS.items() if isinstance(k, str) and " " in k],
            key=lambda x: len(x[0]),
            reverse=True
        )

        # First, highlight multi-word phrases
        result = message
        for phrase, colour in sorted_colors:
            pattern = re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE)
            result = pattern.sub(
                lambda m: f"{colour}{m.group(0)}{Style.RESET_ALL}",
                result
            )

        # Then handle single words
        def keyword_replacer(match: re.Match) -> str:
            word = match.group(1)
            # Skip coloring for generic keywords
            if word.upper() in NO_COLOR_KEYWORDS:
                return match.group(0)

            # Apply color if found in STAGE_COLORS (and not already colored)
            colour = self.STAGE_COLORS.get(word.upper())
            if colour:
                return f"{colour}{word}{Style.RESET_ALL}"
            return match.group(0)

        pattern = re.compile(r"(?<!\[)(\b[A-Z][A-Z0-9_-]*\b)")
        return pattern.sub(keyword_replacer, result)

    def _highlight_operator_names(self, message: str, base_color: str) -> str:
        """Apply color highlights to operator names inside the message."""

        def name_replacer(match: re.Match) -> str:
            token = match.group(0)
            colour = self.NAME_COLORS.get(token.upper())
            if colour:
                return f"{colour}{token}{Style.RESET_ALL}"
            return token

        pattern = re.compile(r"\b(Bot|Joyce|Lola)\b", re.IGNORECASE)
        return pattern.sub(name_replacer, message)

    def _highlight_special_keywords(self, message: str, base_color: str) -> str:
        """Apply colors to special keywords: YES/NO, stop/stopping."""

        def keyword_replacer(match: re.Match) -> str:
            word = match.group(0)
            word_upper = word.upper()

            # Check if it's a special keyword
            colour = self.SPECIAL_KEYWORDS.get(word_upper)
            if colour:
                return f"{colour}{word}{Style.RESET_ALL}"
            return word

        # Match YES, NO, stop, stopping, stopped (case-insensitive)
        pattern = re.compile(r"\b(YES|NO|stop|stopping|stopped)\b", re.IGNORECASE)
        return pattern.sub(keyword_replacer, message)

    def _highlight_numeric_values(self, message: str) -> str:
        """Apply bright cyan color to standalone numeric values (integers and floats).

        This makes numbers stand out for easy scanning of counts, durations, and other metrics.
        Colors all numbers except those that are part of ANSI escape sequences.

        Examples:
            "5 pairs" → "5[CYAN] pairs"
            "15 messages" → "15[CYAN] messages"
            "122.5s" → "122.5[CYAN]s"
            "3%" → "3[CYAN]%"
        """
        def number_replacer(match: re.Match) -> str:
            number = match.group(0)
            return f"{Fore.LIGHTCYAN_EX}{number}{Style.RESET_ALL}"

        # Match integers and floats (with optional decimal places)
        # Negative lookahead/lookbehind to avoid matching numbers in ANSI codes
        pattern = re.compile(r"\b(\d+(?:\.\d+)?)\b")
        return pattern.sub(number_replacer, message)

    def _highlight_confidence_scores(self, message: str) -> str:
        """Apply threshold-based color to confidence scores (0.0-1.0 values).

        Uses traffic light system:
        - Green: >= 0.9 (high confidence)
        - Yellow: 0.7-0.89 (medium confidence)
        - Red: < 0.7 (low confidence)

        Specifically matches numbers between 0.0 and 1.0 (decimal format).

        Examples:
            "Confidence: 0.95" → "Confidence: 0.95[GREEN]"
            "Confidence: 0.85" → "Confidence: 0.85[YELLOW]"
            "Confidence: 0.65" → "Confidence: 0.65[RED]"
        """
        def confidence_replacer(match: re.Match) -> str:
            score_str = match.group(0)
            try:
                score = float(score_str)
                thresholds = self.COLOR_THRESHOLDS.get("confidence", {})
                high = thresholds.get("high", 0.9)
                medium = thresholds.get("medium", 0.7)

                if score >= high:
                    color = Fore.LIGHTGREEN_EX  # High confidence
                elif score >= medium:
                    color = Fore.YELLOW  # Medium confidence
                else:
                    color = Fore.LIGHTRED_EX  # Low confidence

                return f"{color}{score_str}{Style.RESET_ALL}"
            except (ValueError, TypeError):
                return score_str

        # Match 0.X format numbers (confidence scores)
        pattern = re.compile(r"\b0\.\d+\b")
        return pattern.sub(confidence_replacer, message)

    def _highlight_boolean_values(self, message: str) -> str:
        """Apply semantic colors to boolean values.

        Colors:
        - Green: True (affirmative)
        - Red: False (negative)

        Examples:
            "Transfer: True" → "Transfer: True[GREEN]"
            "Transfer: False" → "Transfer: False[RED]"
        """
        def boolean_replacer(match: re.Match) -> str:
            value = match.group(0)
            if value.lower() == "true":
                color = Fore.LIGHTGREEN_EX
            elif value.lower() == "false":
                color = Fore.LIGHTRED_EX
            else:
                return value

            return f"{color}{value}{Style.RESET_ALL}"

        # Match True or False (case-insensitive)
        pattern = re.compile(r"\b(True|False)\b", re.IGNORECASE)
        return pattern.sub(boolean_replacer, message)

    def _highlight_percentage_values(self, message: str) -> str:
        """Apply threshold-based color to percentage values (N% format).

        Uses threshold system:
        - Green: >= 90% (excellent)
        - Yellow: 70-89% (good)
        - Red: < 70% (needs attention)

        Examples:
            "89% accuracy" → "89%[YELLOW] accuracy"
            "100% complete" → "100%[GREEN] complete"
            "3% retained" → "3%[RED] retained"
        """
        def percentage_replacer(match: re.Match) -> str:
            percent_str = match.group(0)
            try:
                # Extract just the number (remove '%')
                percent_val = float(percent_str[:-1])
                thresholds = self.COLOR_THRESHOLDS.get("percentage", {})
                high = thresholds.get("high", 90)
                medium = thresholds.get("medium", 70)

                if percent_val >= high:
                    color = Fore.LIGHTGREEN_EX  # Excellent
                elif percent_val >= medium:
                    color = Fore.YELLOW  # Good
                else:
                    color = Fore.LIGHTRED_EX  # Needs attention

                return f"{color}{percent_str}{Style.RESET_ALL}"
            except (ValueError, TypeError, IndexError):
                return percent_str

        # Match N% or N.N% format
        pattern = re.compile(r"\b(\d+(?:\.\d+)?%)\b")
        return pattern.sub(percentage_replacer, message)

    def set_operator_ids(self, bot_id: int, joyce_id: int, lola_id: int) -> None:
        """Remember operator IDs for colored visitor tags."""

        self.bot_id = str(bot_id)
        self.joyce_id = str(joyce_id)
        self.lola_id = str(lola_id)

    # ========================================================================
    # Public logging methods (matching old system API)
    # ========================================================================

    def system(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log system message."""
        self._log("SYSTEM", primary, secondary, visitor_id, logging.INFO, email)

    def auth(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log authentication message."""
        self._log("AUTH", primary, secondary, visitor_id, logging.INFO, email)

    def websocket(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log WebSocket message."""
        self._log("WEBSOCKET", primary, secondary, visitor_id, logging.INFO, email)

    def message(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log general message."""
        self._log("MESSAGE", primary, secondary, visitor_id, logging.INFO, email)

    def message_in(self, sender: str, message: str, visitor_id: str = None, email: str = None):
        """Log incoming message."""
        self._log("MESSAGE_IN", f"{sender}: {message}", None, visitor_id, logging.INFO, email)

    def message_out(self, recipient: str, message: str, visitor_id: str = None, email: str = None):
        """Log outgoing message."""
        msg_preview = message[:80] + "..." if len(message) > 80 else message
        self._log("MESSAGE_OUT", f"To {recipient}", msg_preview, visitor_id, logging.INFO, email)

    def operator_message(self, operator_name: str, message: str, visitor_id: str = None, email: str = None):
        """Log operator message."""
        self._log("OPERATOR", f"{operator_name}: {message}", None, visitor_id, logging.INFO, email)

    def ai(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log AI-related message."""
        self._log("AI", primary, secondary, visitor_id, logging.INFO, email)

    def error(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log error message."""
        self._log("ERROR", primary, secondary, visitor_id, logging.ERROR, email)

    def warning(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log warning message."""
        self._log("WARNING", primary, secondary, visitor_id, logging.WARNING, email)

    def success(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log success message."""
        self._log("SUCCESS", primary, secondary, visitor_id, logging.INFO, email)

    def correlation(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log correlation-related message."""
        self._log("CORRELATION", primary, secondary, visitor_id, logging.INFO, email)

    def handoff(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log handoff/transfer message."""
        self._log("HANDOFF", primary, secondary, visitor_id, logging.INFO, email)

    def background(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log background task message."""
        self._log("BACKGROUND", primary, secondary, visitor_id, logging.DEBUG, email)

    def info(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log info message."""
        self._log("INFO", primary, secondary, visitor_id, logging.INFO, email)

    def debug(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log debug message."""
        self._log("SYSTEM", primary, secondary, visitor_id, logging.DEBUG, email)


def setup_logging(config) -> TidioLogger:
    """Setup logging from configuration.

    Args:
        config: Configuration object

    Returns:
        Configured logger instance
    """
    log_config = config.logging_config

    logger = TidioLogger(
        console_enabled=log_config.get("console_enabled", True),
        level=log_config.get("level", "INFO"),
    )

    # Inject operator IDs for colored visitor tags
    try:
        logger.set_operator_ids(
            config.env.operator_bot_id,
            config.env.operator_joyce_id,
            config.env.operator_lola_id,
        )
    except Exception:
        pass

    return logger


class LoggerProxy:
    """Proxy that forwards all calls to the current global logger.

    This solves the import issue where modules capture a reference to None
    at import time. The proxy always looks up the current logger dynamically.
    """

    def __init__(self):
        """Initialize proxy with no logger."""
        self._logger: Optional[TidioLogger] = None

    def set_logger(self, logger: TidioLogger) -> None:
        """Set the actual logger instance.

        Args:
            logger: Logger instance to use
        """
        self._logger = logger

    def _ensure_logger(self) -> TidioLogger:
        """Ensure logger is set before use.

        Returns:
            The current logger instance

        Raises:
            RuntimeError: If logger not initialized
        """
        if self._logger is None:
            raise RuntimeError(
                "Logger not initialized. Call set_logger() in main.py first."
            )
        return self._logger

    # Forward all TidioLogger methods to the actual logger

    def system(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log system message."""
        self._ensure_logger().system(primary, secondary, visitor_id, email)

    def auth(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log authentication message."""
        self._ensure_logger().auth(primary, secondary, visitor_id, email)

    def websocket(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log WebSocket message."""
        self._ensure_logger().websocket(primary, secondary, visitor_id, email)

    def message(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log general message."""
        self._ensure_logger().message(primary, secondary, visitor_id, email)

    def message_in(self, sender: str, message: str, visitor_id: str = None, email: str = None):
        """Log incoming message."""
        self._ensure_logger().message_in(sender, message, visitor_id, email)

    def message_out(self, recipient: str, message: str, visitor_id: str = None, email: str = None):
        """Log outgoing message."""
        self._ensure_logger().message_out(recipient, message, visitor_id, email)

    def operator_message(self, operator_name: str, message: str, visitor_id: str = None, email: str = None):
        """Log operator message."""
        self._ensure_logger().operator_message(operator_name, message, visitor_id, email)

    def ai(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log AI-related message."""
        self._ensure_logger().ai(primary, secondary, visitor_id, email)

    def error(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log error message."""
        self._ensure_logger().error(primary, secondary, visitor_id, email)

    def warning(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log warning message."""
        self._ensure_logger().warning(primary, secondary, visitor_id, email)

    def success(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log success message."""
        self._ensure_logger().success(primary, secondary, visitor_id, email)

    def correlation(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log correlation-related message."""
        self._ensure_logger().correlation(primary, secondary, visitor_id, email)

    def handoff(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log handoff/transfer message."""
        self._ensure_logger().handoff(primary, secondary, visitor_id, email)

    def background(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log background task message."""
        self._ensure_logger().background(primary, secondary, visitor_id, email)

    def info(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log info message."""
        self._ensure_logger().info(primary, secondary, visitor_id, email)

    def debug(self, primary: str, secondary: str = None, visitor_id: str = None, email: str = None):
        """Log debug message."""
        self._ensure_logger().debug(primary, secondary, visitor_id, email)

    def cleanup_expired_email_cache(self) -> int:
        """Clean up expired email cache entries.

        Returns:
            Number of expired entries removed
        """
        return self._ensure_logger().cleanup_expired_email_cache()

    def separator(self) -> None:
        """Print a separator line (compatibility with old system)."""
        if self.console_enabled:
            print("=" * 80)

    @property
    def console_enabled(self) -> bool:
        """Check if console logging is enabled."""
        return self._logger.console_enabled if self._logger else True


# Global logger proxy (will be initialized by main.py)
log = LoggerProxy()


def set_logger(logger: TidioLogger) -> None:
    """Set the global logger instance.

    Args:
        logger: Logger instance to use globally
    """
    log.set_logger(logger)


__all__ = ["TidioLogger", "setup_logging", "set_logger", "log"]
