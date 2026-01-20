"""GitHub REST API client for gh_crawler.

This module provides:
- Async HTTP client for GitHub API v3
- Automatic rate limiting integration
- Schema validation via models.schema
- Retry logic for transient failures
- Custom exceptions for error handling

Dependencies:
- config.settings: API URL, token, timeout configuration
- core.rate_limiter: Rate limiting enforcement
- models.schema: Pydantic models for response validation
"""
import httpx
from typing import Optional, List, Any, Dict
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type
)
import base64
import logging

from config.settings import settings
from core.rate_limiter import rate_limiter
from models.schema import (
    RepositoryResponse,
    GitTreeResponse,
    FileContent,
    CommitResponse,
    PullRequestResponse,
    IssueResponse
)

logger = logging.getLogger("gh_crawler")

# ----------------------------------------------------------------
# CONSTANTS
# ----------------------------------------------------------------

MAX_FILE_SIZE_BYTES = 1_000_000  # 1MB - Skip files larger than this
GITHUB_MAX_PER_PAGE = 100  # GitHub API limit for per_page parameter
DEFAULT_COMMIT_LIMIT = 100
DEFAULT_PR_LIMIT = 50
DEFAULT_ISSUE_LIMIT = 50

# ----------------------------------------------------------------
# CUSTOM EXCEPTIONS
# ----------------------------------------------------------------


class GitHubClientError(Exception):
    """Base exception for all GitHub client errors."""
    pass


class ResourceNotFoundError(GitHubClientError):
    """Raised when a GitHub resource is not found (404)."""
    pass


class AuthenticationError(GitHubClientError):
    """Raised when authentication fails (401/403 with invalid token)."""
    pass


class GitHubClient:
    """
    Async HTTP Client specialized for GitHub REST API v3.

    Handles:
    - Authentication with GitHub token
    - Rate limiting via rate_limiter integration
    - Automatic retries for transient failures
    - Schema validation for all responses

    Usage:
        async with GitHubClient() as client:
            repo = await client.get_repo_details("owner", "repo")

    Or:
        client = GitHubClient()
        try:
            repo = await client.get_repo_details("owner", "repo")
        finally:
            await client.close()
    """

    def __init__(self) -> None:
        """Initialize GitHub client with settings validation."""
        # Validate token at initialization
        try:
            token = settings.get_github_token()
        except ValueError as e:
            logger.error(f"GitHub token validation failed: {e}")
            raise AuthenticationError(f"Invalid GitHub token: {e}") from e

        self.base_url = settings.API_BASE_URL
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": settings.APP_NAME,
        }

        # Connection pool setup with proper timeouts
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers=self.headers,
            timeout=settings.HTTP_TIMEOUT,
            follow_redirects=True,
            limits=httpx.Limits(
                max_keepalive_connections=10, max_connections=20)
        )
        self._closed = False
        
        # Request metrics for observability
        self._metrics = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "retries": 0,
        }

        logger.info(f"GitHubClient initialized: {self.base_url}")

    async def __aenter__(self) -> "GitHubClient":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit - ensures cleanup."""
        await self.close()

    async def close(self) -> None:
        """Release all HTTP connections and cleanup resources.

        Must be called at shutdown to avoid resource leaks.
        Idempotent - safe to call multiple times.
        """
        if self._closed:
            return
        
        try:
            await self.client.aclose()
            logger.info(
                f"GitHubClient closed successfully. "
                f"Metrics: {self._metrics['successful_requests']}/{self._metrics['total_requests']} successful, "
                f"{self._metrics['retries']} retries"
            )
        except Exception as e:
            logger.error(f"Error during client close: {e}", exc_info=True)
        finally:
            self._closed = True

    def __repr__(self) -> str:
        """String representation for debugging."""
        status = "closed" if self._closed else "open"
        return f"<GitHubClient(base_url='{self.base_url}', status='{status}')>"
    
    def get_metrics(self) -> Dict[str, int]:
        """Get request metrics for monitoring and debugging.
        
        Returns:
            Dictionary with request statistics:
            - total_requests: Total API calls made
            - successful_requests: Successful responses
            - failed_requests: Failed responses
            - retries: Number of retry attempts
        """
        return self._metrics.copy()

    # ----------------------------------------------------------------
    # LOW-LEVEL REQUEST HANDLER
    # ----------------------------------------------------------------

    # Retry only on Network Errors or 5xx Server Errors.
    # NEVER retry on 404 (Not Found) or 401 (Auth Failed).
    @retry(
        stop=stop_after_attempt(settings.MAX_RETRIES),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(
            (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError)),
        reraise=True
    )
    async def _request(self, method: str, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """
        Core HTTP request handler with rate limiting and error handling.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path (e.g., "/repos/owner/repo")
            params: Optional query parameters

        Returns:
            Parsed JSON response as dict or list

        Raises:
            ResourceNotFoundError: On 404 responses
            AuthenticationError: On 401 responses
            GitHubClientError: On other HTTP errors

        Note:
            Retries only on network errors (not 4xx/5xx HTTP errors)
            Rate limiting is enforced via rate_limiter context manager
        """
        if self._closed:
            raise GitHubClientError("Cannot make requests on closed client")

        self._metrics["total_requests"] += 1

        async with rate_limiter:
            try:
                logger.debug(f"Request: {method} {endpoint} (params={params})")
                response = await self.client.request(method, endpoint, params=params)

                # CRITICAL: Update rate limiter BEFORE status code checks
                # This ensures proper rate limit tracking even on errors
                await rate_limiter.update_from_headers(response)

                # Handle specific HTTP status codes before generic raise_for_status
                if response.status_code == 404:
                    self._metrics["failed_requests"] += 1
                    logger.warning(f"404 Not Found: {endpoint}")
                    raise ResourceNotFoundError(
                        f"Resource not found: {endpoint}")

                if response.status_code == 401:
                    self._metrics["failed_requests"] += 1
                    logger.error(
                        f"401 Unauthorized: {endpoint}. Check GITHUB_TOKEN validity.")
                    raise AuthenticationError(
                        "Authentication failed. Verify GITHUB_TOKEN has correct scopes."
                    )

                if response.status_code == 403:
                    # Check if it's rate limit or permission issue
                    if 'X-RateLimit-Remaining' in response.headers:
                        remaining = int(response.headers['X-RateLimit-Remaining'])
                        if remaining == 0:
                            # Rate limit exhausted - rate_limiter already updated
                            self._metrics["retries"] += 1
                            logger.warning(f"Rate limit hit for {endpoint}. Will retry after reset.")
                            # Raise as HTTPStatusError so retry decorator catches it
                            raise httpx.HTTPStatusError(
                                message="Rate limit exceeded",
                                request=response.request,
                                response=response
                            )
                    
                    # Not rate limit - actual permission denied
                    self._metrics["failed_requests"] += 1
                    error_msg = response.text[:200]  # Truncate for logging
                    logger.error(f"403 Forbidden (Access Denied): {endpoint}. Error: {error_msg}")
                    raise GitHubClientError(f"Access denied to {endpoint}: {error_msg}")

                # Raise for any other HTTP errors (5xx, other 4xx)
                response.raise_for_status()

                self._metrics["successful_requests"] += 1
                logger.debug(
                    f"Success: {method} {endpoint} ({response.status_code})")
                return response.json()

            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                # 403 rate limit already logged above, others log here
                if status != 403:
                    self._metrics["failed_requests"] += 1
                    logger.error(f"HTTP {status} Error: {method} {endpoint}", exc_info=True)
                raise GitHubClientError(
                    f"HTTP {status} error for {endpoint}: {e}"
                ) from e

            except (httpx.NetworkError, httpx.TimeoutException) as e:
                # These will be retried by tenacity
                self._metrics["retries"] += 1
                logger.warning(
                    f"Network error (will retry): {method} {endpoint} - {type(e).__name__}")
                raise

            except Exception as e:
                self._metrics["failed_requests"] += 1
                logger.error(
                    f"Unexpected error: {method} {endpoint} - {type(e).__name__}: {e}",
                    exc_info=True
                )
                raise GitHubClientError(f"Unexpected error: {e}") from e

    # ----------------------------------------------------------------
    # PUBLIC API METHODS (Typed & Validated)
    # ----------------------------------------------------------------

    async def get_repo_details(self, owner: str, repo: str) -> RepositoryResponse:
        """
        Fetch repository metadata from GitHub API.

        Args:
            owner: Repository owner username or organization
            repo: Repository name

        Returns:
            Validated RepositoryResponse with metadata (stars, forks, language, etc.)

        Raises:
            ResourceNotFoundError: If repository doesn't exist
            AuthenticationError: If token is invalid
            GitHubClientError: On other API errors
        
        Example:
            repo = await client.get_repo_details("torvalds", "linux")
            print(f"Stars: {repo.stargazers_count}")
        """
        data = await self._request("GET", f"/repos/{owner}/{repo}")
        # Pydantic validation happens here automatically
        return RepositoryResponse(**data)

    async def get_git_tree(self, owner: str, repo: str, sha: str = "main", recursive: bool = True) -> GitTreeResponse:
        """
        Fetch complete repository file tree structure.
        
        Uses Git Data API which is more efficient than folder-by-folder crawling.
        
        Args:
            owner: Repository owner
            repo: Repository name
            sha: Branch name or commit SHA (default: "main")
            recursive: If True, fetch entire tree recursively
        
        Returns:
            Validated GitTreeResponse containing all files and their SHAs
        
        Raises:
            ResourceNotFoundError: If branch/SHA doesn't exist
        
        Note:
            For large repos, GitHub may truncate the response.
            Check response.truncated field.
        """
        params = {"recursive": "1"} if recursive else {}
        try:
            data = await self._request("GET", f"/repos/{owner}/{repo}/git/trees/{sha}", params=params)
            tree_response = GitTreeResponse(**data)
            
            if tree_response.truncated:
                logger.warning(
                    f"Tree response truncated for {owner}/{repo}@{sha}. "
                    f"Large repository may require pagination."
                )
            
            return tree_response
        except ResourceNotFoundError:
            logger.error(f"Branch/SHA '{sha}' not found for {owner}/{repo}")
            raise

    async def get_file_content(self, owner: str, repo: str, sha: str) -> Optional[str]:
        """
        Fetch and decode file content from GitHub blob API.
        
        Args:
            owner: Repository owner
            repo: Repository name
            sha: File blob SHA (from tree response)
        
        Returns:
            Decoded UTF-8 file content, or None if:
            - File is binary (non-UTF-8)
            - File is empty
            - Decoding fails
        
        Note:
            Uses Git Blob API for efficiency (no need for file path).
            Binary files are detected and skipped gracefully.
        """
        try:
            data = await self._request("GET", f"/repos/{owner}/{repo}/git/blobs/{sha}")
            
            content_b64 = data.get("content", "")
            encoding = data.get("encoding")
            size = data.get("size", 0)

            # Skip large files to avoid memory issues
            if size > MAX_FILE_SIZE_BYTES:
                logger.debug(
                    f"File too large ({size:,} bytes > {MAX_FILE_SIZE_BYTES:,}). "
                    f"Skipping SHA {sha}"
                )
                return None

            if not content_b64:
                logger.debug(f"Empty content for SHA {sha}")
                return None

            if encoding == "base64":
                try:
                    decoded = base64.b64decode(content_b64)
                    # Attempt UTF-8 decode
                    text = decoded.decode("utf-8")
                    logger.debug(f"Successfully decoded {size} bytes for SHA {sha}")
                    return text
                except UnicodeDecodeError:
                    logger.debug(f"SHA {sha} is binary ({size} bytes). Skipping text analysis.")
                    return None
            else:
                logger.warning(f"Unknown encoding '{encoding}' for SHA {sha}")
                return None

        except ResourceNotFoundError:
            logger.warning(f"Blob SHA {sha} not found in {owner}/{repo}")
            return None
        except Exception as e:
            logger.error(f"Failed to fetch content for SHA {sha}: {type(e).__name__}: {e}")
            return None

    async def get_commits(self, owner: str, repo: str, limit: int = DEFAULT_COMMIT_LIMIT) -> List[CommitResponse]:
        """
        Fetch recent commits from repository.
        
        Args:
            owner: Repository owner
            repo: Repository name
            limit: Maximum number of commits to fetch (default: 100, max: 100)
        
        Returns:
            List of validated CommitResponse objects.
            Returns partial list if some commits fail validation.
        
        Raises:
            ResourceNotFoundError: If repository doesn't exist
            GitHubClientError: On API errors
        
        Note:
            GitHub API limits per_page to 100 maximum.
            For full commit history, implement pagination using Link headers.
            Invalid commits are logged and skipped (not raised).
        """
        limit = min(limit, GITHUB_MAX_PER_PAGE)
        params = {"per_page": limit, "sort": "committer-date", "order": "desc"}
        
        data = await self._request("GET", f"/repos/{owner}/{repo}/commits", params=params)
        
        # Per-item validation with graceful failure
        commits = []
        for item in data:
            try:
                commits.append(CommitResponse(**item))
            except Exception as e:
                logger.warning(
                    f"Failed to parse commit in {owner}/{repo}: {e}. "
                    f"Commit SHA: {item.get('sha', 'unknown')}"
                )
                continue
        
        logger.info(f"Fetched {len(commits)}/{len(data)} commits from {owner}/{repo}")
        return commits
    
    async def get_pull_requests(self, owner: str, repo: str, limit: int = DEFAULT_PR_LIMIT) -> List[PullRequestResponse]:
        """
        Fetch recent pull requests (all states).
        
        Args:
            owner: Repository owner
            repo: Repository name
            limit: Maximum number of PRs to fetch (default: 50, max: 100)
        
        Returns:
            List of validated PullRequestResponse objects.
            Returns partial list if some PRs fail validation.
        
        Raises:
            ResourceNotFoundError: If repository doesn't exist
            GitHubClientError: On API errors
        
        Note:
            Returns both open and closed PRs, sorted by most recently updated.
            For complete PR history, implement pagination using Link headers.
            Invalid PRs are logged and skipped (not raised).
        """
        limit = min(limit, GITHUB_MAX_PER_PAGE)
        params = {"state": "all", "per_page": limit, "sort": "updated", "direction": "desc"}
        
        data = await self._request("GET", f"/repos/{owner}/{repo}/pulls", params=params)
        
        # Per-item validation with graceful failure
        prs = []
        for item in data:
            try:
                prs.append(PullRequestResponse(**item))
            except Exception as e:
                logger.warning(
                    f"Failed to parse PR in {owner}/{repo}: {e}. "
                    f"PR #{item.get('number', 'unknown')}"
                )
                continue
        
        logger.info(f"Fetched {len(prs)}/{len(data)} pull requests from {owner}/{repo}")
        return prs

    async def get_issues(self, owner: str, repo: str, limit: int = DEFAULT_ISSUE_LIMIT) -> List[IssueResponse]:
        """
        Fetch recent issues from repository.
        
        Args:
            owner: Repository owner
            repo: Repository name
            limit: Maximum number of issues to fetch (default: 50, max: 100)
        
        Returns:
            List of validated IssueResponse objects (includes PRs).
            Returns partial list if some issues fail validation.
        
        Raises:
            ResourceNotFoundError: If repository doesn't exist
            GitHubClientError: On API errors
        
        Note:
            GitHub API returns pull requests as issues.
            Use issue.is_pull_request property to distinguish.
            For complete issue history, implement pagination using Link headers.
            Invalid issues are logged and skipped (not raised).
        """
        limit = min(limit, GITHUB_MAX_PER_PAGE)
        params = {"state": "all", "per_page": limit, "sort": "updated", "direction": "desc"}
        
        data = await self._request("GET", f"/repos/{owner}/{repo}/issues", params=params)
        
        # Per-item validation with graceful failure (includes both issues and PRs)
        issues = []
        for item in data:
            try:
                issues.append(IssueResponse(**item))
            except Exception as e:
                logger.warning(
                    f"Failed to parse issue in {owner}/{repo}: {e}. "
                    f"Issue #{item.get('number', 'unknown')}"
                )
                continue
        
        logger.info(f"Fetched {len(issues)}/{len(data)} issues from {owner}/{repo}")
        return issues