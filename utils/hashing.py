"""Deterministic hashing utilities for gh_crawler.

This module provides pure, stateless hashing functions for:
- Content deduplication
- Stable ID generation
- Idempotency guarantees

All functions are deterministic: same input -> same output.
No randomness, no salts, no timestamps.

Dependencies: Standard library only (hashlib, json).
"""
import hashlib
import json
from typing import Any, Union, Dict, List

def get_string_hash(content: str) -> str:
    """
    Returns the SHA-256 hash of a UTF-8 string.
    
    Used for: Comparison of file contents, commit messages, deterministic IDs.
    
    Args:
        content: UTF-8 compatible string to hash. Empty strings are allowed.
    
    Returns:
        64-character lowercase hexadecimal SHA-256 hash.
    
    Raises:
        ValueError: If content is None.
        AttributeError: If content is not a string.
    
    Example:
        >>> get_string_hash("hello world")
        'b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9'
    """
    if content is None:
        raise ValueError("Content cannot be None. Use empty string '' for empty content.")
    if not isinstance(content, str):
        raise TypeError(f"Expected str, got {type(content).__name__}")
    
    return hashlib.sha256(content.encode("utf-8")).hexdigest()

def get_bytes_hash(content: bytes) -> str:
    """
    Returns the SHA-256 hash of raw bytes.
    
    Used for: Binary files or raw blob data processing.
    
    Args:
        content: Raw byte data to hash. Empty bytes b'' are allowed.
    
    Returns:
        64-character lowercase hexadecimal SHA-256 hash.
    
    Raises:
        ValueError: If content is None.
        TypeError: If content is not bytes.
    
    Example:
        >>> get_bytes_hash(b"\x00\x01\x02")
        '...' # SHA-256 hash
    """
    if content is None:
        raise ValueError("Content cannot be None. Use empty bytes b'' for empty content.")
    if not isinstance(content, bytes):
        raise TypeError(f"Expected bytes, got {type(content).__name__}")
    
    return hashlib.sha256(content).hexdigest()

def get_dict_hash(data: Union[Dict[str, Any], List[Any]]) -> str:
    """
    Returns a deterministic SHA-256 hash of a dictionary or list.
    
    CRITICAL: 
    - Sorts dictionary keys to ensure {a:1, b:2} == {b:2, a:1}.
    - Uses compact separators to avoid whitespace variance.
    - Ensures ASCII encoding for locale-independent hashing.
    
    Args:
        data: Dictionary or list to hash. Empty dict/list allowed.
    
    Returns:
        64-character lowercase hexadecimal SHA-256 hash.
    
    Raises:
        ValueError: If data is None or not JSON-serializable.
    
    Example:
        >>> get_dict_hash({"repo": "gh_crawler", "id": 123})
        '...' # Deterministic hash
        >>> get_dict_hash({"id": 123, "repo": "gh_crawler"})  # Same result
        '...' # Same hash (key order doesn't matter)
    """
    if data is None:
        raise ValueError("Input data cannot be None. Use empty dict {} or list [] instead.")

    try:
        # dump to json string with strict formatting
        canonical_json = json.dumps(
            data,
            sort_keys=True,           # FORCE deterministic order
            ensure_ascii=True,        # Escape non-ASCII to ensure consistency across locales
            separators=(",", ":")     # Remove whitespace (compact representation)
        )
    except (TypeError, ValueError) as e:
        raise ValueError(f"Data is not JSON-serializable: {e}") from e
    
    return get_string_hash(canonical_json)

def generate_deterministic_id(*args: Any) -> str:
    """
    Generates a unique ID based on a combination of inputs.
    
    Useful for creating primary keys or unique constraints where none exist.
    Uses pipe delimiter to separate components before hashing.
    
    Args:
        *args: Variable number of arguments to combine. Empty args returns hash of empty string.
    
    Returns:
        64-character lowercase hexadecimal SHA-256 hash.
    
    Raises:
        ValueError: If any argument is None (use empty string instead).
    
    Examples:
        >>> generate_deterministic_id("owner", "repo", "file.py")
        '...' # Deterministic hash
        >>> generate_deterministic_id(123, "main", "function")  # Numbers OK
        '...' # Deterministic hash
    
    Usage:
        # Repository file ID
        file_id = generate_deterministic_id(repo_id, file_path)
        
        # Function/symbol ID
        symbol_id = generate_deterministic_id(repo_id, file_path, "function", func_name)
    """
    # Validate no None values
    for i, arg in enumerate(args):
        if arg is None:
            raise ValueError(
                f"Argument at position {i} is None. Use empty string '' instead for missing values."
            )
    
    combined = "|".join(str(arg) for arg in args)
    return get_string_hash(combined)

class ContentHasher:
    """
    Stateful hasher for streaming large contents.
    
    Use this when processing large files in chunks to avoid loading
    entire content into memory.
    
    Example:
        hasher = ContentHasher()
        for chunk in large_file_chunks:
            hasher.update(chunk)
        final_hash = hasher.digest()
    """
    def __init__(self):
        """Initialize a new SHA-256 hasher."""
        self._sha256 = hashlib.sha256()
        self._finalized = False

    def update(self, chunk: bytes) -> None:
        """
        Add a chunk of data to the hash.
        
        Args:
            chunk: Bytes to add to the running hash.
        
        Raises:
            ValueError: If chunk is None.
            TypeError: If chunk is not bytes.
            RuntimeError: If digest() was already called.
        """
        if self._finalized:
            raise RuntimeError(
                "Cannot update hasher after digest() has been called. Use reset() first."
            )
        if chunk is None:
            raise ValueError("Chunk cannot be None. Use empty bytes b'' for empty content.")
        if not isinstance(chunk, bytes):
            raise TypeError(f"Expected bytes, got {type(chunk).__name__}")
        
        self._sha256.update(chunk)

    def digest(self) -> str:
        """
        Finalize and return the hash.
        
        Returns:
            64-character lowercase hexadecimal SHA-256 hash.
        
        Note:
            After calling digest(), further update() calls will raise RuntimeError.
            Use reset() to start a new hash computation.
        """
        self._finalized = True
        return self._sha256.hexdigest()
    
    def reset(self) -> None:
        """
        Reset the hasher to initial state.
        
        Allows reusing the same ContentHasher instance for multiple hash computations.
        """
        self._sha256 = hashlib.sha256()
        self._finalized = False