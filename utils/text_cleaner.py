import re
import logging
import unicodedata
from typing import Optional

logger = logging.getLogger("gh_crawler")

class TextCleaner:
    """
    Production-grade text sanitizer.
    Prepares raw GitHub text (issues, commits, readmes) for Vector Embeddings.
    """

    # 1. Code Blocks (Triple backticks)
    _CODE_BLOCK_PATTERN = re.compile(r"```[\s\S]*?```", re.MULTILINE)

    # 2. Inline Code (Single backtick)
    _INLINE_CODE_PATTERN = re.compile(r"`[^`\n]+`")

    # 3. HTML Tags
    _HTML_TAG_PATTERN = re.compile(r"<[^>]+>")

    # 4. URLs
    _URL_PATTERN = re.compile(r"http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+")

    # 5. Emails
    _EMAIL_PATTERN = re.compile(r"[\w\.-]+@[\w\.-]+\.\w+")

    # 6. GitHub Mentions & References (FIXED)
    # Replaced variable lookbehind with negative lookbehind (?<!\w)
    # Matches @user or #123 only if NOT preceded by a word character
    _MENTION_PATTERN = re.compile(r"(?<!\w)(?:@[\w-]+|#\d+)")

    # 7. Markdown Links: [Text](url)
    _MARKDOWN_LINK_PATTERN = re.compile(r"!{0,1}\[([^\]]+)\]\([^\)]+\)")

    def clean(self, text: Optional[str], strict: bool = False) -> str:
        """Main cleaning pipeline."""
        if not text:
            return ""

        # 1. Unicode Normalization
        text = unicodedata.normalize("NFKC", text)

        # 2. PII Redaction
        text = self._EMAIL_PATTERN.sub("[EMAIL]", text)

        # 3. Structural Noise Removal (Code first!)
        text = self._CODE_BLOCK_PATTERN.sub(" [CODE_BLOCK] ", text)
        text = self._INLINE_CODE_PATTERN.sub(" [CODE] ", text)

        # 4. Markdown & HTML
        text = self._HTML_TAG_PATTERN.sub(" ", text)
        text = self._URL_PATTERN.sub(" [LINK] ", text)
        
        # Extract text from markdown links
        text = self._MARKDOWN_LINK_PATTERN.sub(r" \1 ", text)
        
        # Remove Mentions
        text = self._MENTION_PATTERN.sub("", text)

        # 5. Whitespace Normalization
        text = " ".join(text.split())

        return text.strip()

    def clean_commit_message(self, message: str) -> str:
        """Specialized cleaner for Commit Messages."""
        if not message:
            return ""

        lines = message.splitlines()
        filtered_lines = [
            line for line in lines 
            if not re.match(r"^(Signed-off-by|Co-authored-by|Change-Id):", line, re.IGNORECASE)
        ]
        
        return self.clean("\n".join(filtered_lines))

    def truncate(self, text: str, max_chars: int = 1000) -> str:
        """Safe truncation."""
        if len(text) <= max_chars:
            return text
            
        truncated = text[:max_chars]
        last_space = truncated.rfind(" ")
        if last_space > max_chars * 0.8: 
            truncated = truncated[:last_space]
            
        return truncated + "..."

# Singleton Instance
text_cleaner = TextCleaner()