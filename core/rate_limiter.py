"""Adaptive rate limiting for GitHub API requests.

This module provides:
- Concurrency control via semaphore
- Dynamic rate limit detection from GitHub headers
- Global pause mechanism for 429/403 responses

Dependencies:
- config.settings: MAX_CONCURRENT_REQUESTS configuration
- httpx: Response type for header parsing
"""
import asyncio
import time
import random
import logging
from typing import Optional, Tuple
from email.utils import parsedate_to_datetime
from httpx import Response

from config.settings import settings

logger = logging.getLogger("gh_crawler")

# ----------------------------------------------------------------
# CONSTANTS
# ----------------------------------------------------------------

# Safety buffer to add to wait times (prevents edge-case race conditions)
WAIT_BUFFER_MIN = 1.0  # seconds
WAIT_BUFFER_MAX = 5.0  # seconds (adds jitter)

# Default wait time when no reset headers present
DEFAULT_WAIT_TIME = 60.0  # seconds

# Maximum wait time cap (safety limit)
MAX_WAIT_TIME = 3600.0  # 1 hour

# Low remaining requests threshold for warnings
LOW_REMAINING_THRESHOLD = 10

class AdaptiveRateLimiter:
    """
    Manages concurrency and respects GitHub's dynamic rate limits.
    
    Acts as a traffic cop for the API Client by:
    1. Limiting concurrent requests via semaphore
    2. Enforcing global pauses when rate limits are hit
    3. Parsing GitHub rate limit headers dynamically
    
    Usage:
        async with rate_limiter:
            response = await client.get(...)
            await rate_limiter.update_from_headers(response)
    """
    
    def __init__(self) -> None:
        """Initialize rate limiter with settings validation."""
        # Validate configuration
        if settings.MAX_CONCURRENT_REQUESTS <= 0:
            raise ValueError(
                f"MAX_CONCURRENT_REQUESTS must be positive, got {settings.MAX_CONCURRENT_REQUESTS}"
            )
        
        # 1. Concurrency Control
        # Ensures we never exceed the configured parallel limit
        self._semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_REQUESTS)
        
        # 2. Global Rate Limit State
        # When GitHub says "Stop", we set this UTC timestamp
        # All requests check this before proceeding
        self._global_reset_time: float = 0.0
        self._state_lock: asyncio.Lock = asyncio.Lock()
        
        # 3. Graceful Shutdown Support
        self._shutdown_event = asyncio.Event()
        
        # 4. Metrics / Observability
        self._rate_limit_hits: int = 0
        self._total_paused_requests: int = 0
        self._total_wait_time: float = 0.0
        
        logger.info(f"Rate limiter initialized: max {settings.MAX_CONCURRENT_REQUESTS} concurrent requests")

    async def __aenter__(self) -> "AdaptiveRateLimiter":
        """Entry point for 'async with limiter:' context manager.
        
        Acquires a concurrency slot and enforces global pause if active.
        
        Returns:
            Self for context manager protocol.
        
        Behavior:
            1. Acquires semaphore slot (blocks if limit reached)
            2. Checks global reset time atomically
            3. Sleeps if rate limit is active (with jitter to prevent thundering herd)
        
        Raises:
            asyncio.CancelledError: If shutdown is requested during wait
        """
        # Acquire semaphore slot
        await self._semaphore.acquire()
        
        try:
            # Atomically calculate wait time and clean up stale reset times
            wait_seconds = 0.0
            should_log_warning = False
            reset_time_str = ""
            
            async with self._state_lock:
                now = time.time()
                
                # Clear stale reset times
                if self._global_reset_time > 0 and self._global_reset_time < now:
                    logger.debug("Clearing stale rate limit reset time")
                    self._global_reset_time = 0.0
                
                # Check if rate limit is active
                if self._global_reset_time > now:
                    # Add jitter to prevent thundering herd
                    base_wait = self._global_reset_time - now
                    jitter = random.uniform(WAIT_BUFFER_MIN, WAIT_BUFFER_MAX)
                    wait_seconds = base_wait + jitter
                    
                    # Track metrics
                    self._total_paused_requests += 1
                    self._total_wait_time += wait_seconds
                    
                    should_log_warning = True
                    reset_time_str = time.ctime(self._global_reset_time)
            
            # Log and sleep OUTSIDE the lock to avoid blocking other coroutines
            if wait_seconds > 0:
                if should_log_warning:
                    logger.warning(
                        f"⛔ Rate Limit Active! Global pause for {wait_seconds:.2f}s. "
                        f"Reset at {reset_time_str}"
                    )
                
                # Check for shutdown request during wait
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(),
                        timeout=wait_seconds
                    )
                    # Shutdown requested
                    raise asyncio.CancelledError("Rate limiter shutdown requested")
                except asyncio.TimeoutError:
                    # Normal case - wait completed
                    pass
            
            return self
            
        except Exception:
            # On ANY exception, release semaphore to prevent resource leak
            self._semaphore.release()
            raise

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """
        Exit point for context manager.
        
        Releases the concurrency slot regardless of success or failure.
        
        Args:
            exc_type: Exception type if raised in context
            exc_val: Exception value if raised in context
            exc_tb: Exception traceback if raised in context
        """
        self._semaphore.release()
        logger.debug("Rate limiter slot released")

    async def update_from_headers(self, response: Response) -> None:
        """
        Parse GitHub response headers to detect and enforce rate limits.
        
        Must be called AFTER each request to update rate limit state.
        
        Args:
            response: httpx.Response object with GitHub API headers.
        
        Behavior:
            - On 429/403: Enforces global pause until reset time
            - On low remaining: Logs warning
            - Ignores malformed headers gracefully
        
        Example:
            async with rate_limiter:
                response = await client.get(url)
                await rate_limiter.update_from_headers(response)
        """
        if response is None:
            logger.error("update_from_headers called with None response")
            return
        
        headers = response.headers
        status = response.status_code

        # Case 1: Critical Rate Limit Hit (429 Too Many Requests or 403 Forbidden)
        if status in (429, 403):
            self._rate_limit_hits += 1
            logger.error(
                f"❌ Rate limit hit! Status: {status}, URL: {response.url} (Total hits: {self._rate_limit_hits})"
            )
            
            # GitHub provides reset time via two possible headers
            retry_after = headers.get("retry-after")
            reset_epoch = headers.get("x-ratelimit-reset")

            wait_time = 0.0

            try:
                if retry_after:
                    # RFC 7231: retry-after can be seconds OR HTTP-date
                    try:
                        # Try as integer seconds first
                        wait_time = float(retry_after)
                        logger.error(
                            f"⚠️ GitHub 'retry-after' header: wait {wait_time:.1f}s"
                        )
                    except ValueError:
                        # Parse as HTTP-date
                        try:
                            retry_date = parsedate_to_datetime(retry_after)
                            wait_time = (retry_date.timestamp() - time.time())
                            logger.error(
                                f"⚠️ GitHub 'retry-after' date: wait until {retry_after} ({wait_time:.1f}s)"
                            )
                        except Exception as e:
                            logger.error(f"Failed to parse retry-after as date: {e}")
                            wait_time = DEFAULT_WAIT_TIME
                
                elif reset_epoch:
                    # "x-ratelimit-reset" is a UTC epoch timestamp
                    reset_time = float(reset_epoch)
                    wait_time = reset_time - time.time()
                    logger.error(
                        f"⚠️ Rate limit reset at {time.ctime(reset_time)} "
                        f"({wait_time:.1f}s from now)"
                    )
                else:
                    # No reset header found - use default
                    wait_time = DEFAULT_WAIT_TIME
                    logger.error(
                        f"⚠️ No rate limit headers found. Using default {DEFAULT_WAIT_TIME}s wait."
                    )
            
            except (ValueError, TypeError) as e:
                # Malformed header - use safe default
                wait_time = DEFAULT_WAIT_TIME
                logger.error(
                    f"⚠️ Failed to parse rate limit headers: {e}. Using {DEFAULT_WAIT_TIME}s default."
                )

            # Enforce global pause with bounds checking
            if wait_time > 0:
                # Cap wait time at maximum for safety
                wait_time = min(wait_time, MAX_WAIT_TIME)
                
                async with self._state_lock:
                    target_time = time.time() + wait_time
                    # Update only if this wait is longer than existing one
                    if target_time > self._global_reset_time:
                        self._global_reset_time = target_time
                        logger.warning(
                            f"🔒 Global rate limit enforced until {time.ctime(target_time)}"
                        )
                    else:
                        # Log if we're NOT updating (concurrent update scenario)
                        logger.debug(
                            f"Keeping existing rate limit (expires {time.ctime(self._global_reset_time)}, "
                            f"new would be {time.ctime(target_time)})"
                        )

        # Case 2: Proactive Warning for Low Remaining Requests
        try:
            remaining = headers.get("x-ratelimit-remaining")
            limit = headers.get("x-ratelimit-limit")
            
            if remaining is not None:
                remaining_count = int(remaining)
                
                # Warn when remaining requests are critically low
                if remaining_count < LOW_REMAINING_THRESHOLD:
                    limit_str = f"/{limit}" if limit else ""
                    logger.warning(
                        f"⚠️ Low rate limit: {remaining_count}{limit_str} requests remaining"
                    )
        except (ValueError, TypeError) as e:
            # Ignore malformed remaining/limit headers
            logger.debug(f"Could not parse rate limit headers: {e}")

    async def get_state(self) -> Tuple[bool, Optional[float]]:
        """
        Get current rate limiter state.
        
        Returns:
            Tuple of (is_paused, seconds_until_resume).
            - is_paused: True if global rate limit is active
            - seconds_until_resume: Seconds until resume, or None if not paused
        
        Example:
            is_paused, wait_time = await rate_limiter.get_state()
            if is_paused:
                print(f"Paused for {wait_time:.1f}s")
        """
        async with self._state_lock:
            now = time.time()
            if self._global_reset_time > now:
                return True, self._global_reset_time - now
            return False, None
    
    def get_metrics(self) -> dict:
        """
        Get rate limiter metrics for observability.
        
        Returns:
            Dictionary with metrics:
            - rate_limit_hits: Total 429/403 responses received
            - total_paused_requests: Total requests that had to wait
            - total_wait_time: Cumulative wait time in seconds
            - avg_wait_time: Average wait time per paused request
        
        Example:
            metrics = rate_limiter.get_metrics()
            print(f"Rate limit hits: {metrics['rate_limit_hits']}")
        """
        avg_wait = (
            self._total_wait_time / self._total_paused_requests 
            if self._total_paused_requests > 0 
            else 0.0
        )
        
        return {
            "rate_limit_hits": self._rate_limit_hits,
            "total_paused_requests": self._total_paused_requests,
            "total_wait_time": self._total_wait_time,
            "avg_wait_time": avg_wait
        }
    
    async def shutdown(self) -> None:
        """
        Initiate graceful shutdown of rate limiter.
        
        Signals all waiting requests to cancel immediately.
        Should be called during application shutdown.
        
        Example:
            await rate_limiter.shutdown()
        """
        logger.info("Rate limiter shutdown initiated")
        self._shutdown_event.set()
        
        # Log final metrics
        metrics = self.get_metrics()
        logger.info(
            f"Rate limiter metrics - Hits: {metrics['rate_limit_hits']}, "
            f"Paused requests: {metrics['total_paused_requests']}, "
            f"Avg wait: {metrics['avg_wait_time']:.2f}s"
        )


# ----------------------------------------------------------------
# SINGLETON INSTANCE
# ----------------------------------------------------------------
# Shared across the application to maintain global rate limit state
rate_limiter = AdaptiveRateLimiter()