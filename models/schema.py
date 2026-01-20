from __future__ import annotations
from datetime import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel

# ----------------------------------------------------------------
# SHARED MODELS
# ----------------------------------------------------------------

class GitHubUser(BaseModel):
    """Common user model for owners, authors, etc."""
    login: str
    id: int
    avatar_url: Optional[str] = None
    html_url: Optional[str] = None
    type: str

class Label(BaseModel):
    """GitHub Label (e.g. 'bug', 'enhancement')"""
    id: int
    node_id: str
    url: str
    name: str
    color: Optional[str] = None
    default: bool
    description: Optional[str] = None

# ----------------------------------------------------------------
# REPOSITORY METADATA
# ----------------------------------------------------------------

class RepositoryResponse(BaseModel):
    """Response model for GET /repos/{owner}/{repo}"""
    id: int
    node_id: str
    name: str
    full_name: str
    private: bool
    owner: GitHubUser
    html_url: str
    description: Optional[str] = None
    fork: bool
    url: str
    created_at: datetime
    updated_at: datetime
    pushed_at: datetime
    homepage: Optional[str] = None
    size: int
    stargazers_count: int
    watchers_count: int
    language: Optional[str] = None
    has_issues: bool
    has_projects: bool
    has_downloads: bool
    has_wiki: bool
    has_pages: bool
    forks_count: int
    archived: bool
    disabled: bool
    open_issues_count: int
    default_branch: str

# ----------------------------------------------------------------
# FILE TREE & CONTENT
# ----------------------------------------------------------------

class GitTreeNode(BaseModel):
    """Single item in the git tree."""
    path: str
    mode: str
    type: str  # 'blob' or 'tree'
    sha: str
    size: Optional[int] = None
    url: str

class GitTreeResponse(BaseModel):
    """Response model for GET /repos/{owner}/{repo}/git/trees/{sha}?recursive=1"""
    sha: str
    url: str
    tree: List[GitTreeNode]
    truncated: bool

class FileContent(BaseModel):
    """
    Response model for GET /repos/{owner}/{repo}/contents/{path}
    Used for fetching raw file content.
    """
    type: str
    encoding: str
    size: int
    name: str
    path: str
    content: Optional[str] = None  # Base64 encoded content
    sha: str
    url: str
    git_url: Optional[str] = None
    html_url: Optional[str] = None
    download_url: Optional[str] = None
    links: Optional[Dict[str, str]] = None

# ----------------------------------------------------------------
# ISSUES
# ----------------------------------------------------------------

class IssueResponse(BaseModel):
    """Response model for GET /repos/{owner}/{repo}/issues"""
    url: str
    repository_url: str
    labels_url: str
    comments_url: str
    events_url: str
    html_url: str
    id: int
    node_id: str
    number: int
    title: str
    user: GitHubUser
    labels: List[Label]
    state: str
    locked: bool
    assignee: Optional[GitHubUser] = None
    assignees: List[GitHubUser] = []
    milestone: Optional[Any] = None
    comments: int
    created_at: datetime
    updated_at: datetime
    closed_at: Optional[datetime] = None
    author_association: str
    active_lock_reason: Optional[str] = None
    body: Optional[str] = None
    pull_request: Optional[dict] = None 

# ----------------------------------------------------------------
# PULL REQUESTS (Added This!)
# ----------------------------------------------------------------

class PullRequestResponse(BaseModel):
    """Response model for GET /repos/{owner}/{repo}/pulls"""
    url: str
    id: int
    node_id: str
    html_url: str
    diff_url: str
    patch_url: str
    issue_url: str
    number: int
    state: str
    locked: bool
    title: str
    user: GitHubUser
    body: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    closed_at: Optional[datetime] = None
    merged_at: Optional[datetime] = None
    merge_commit_sha: Optional[str] = None
    assignee: Optional[GitHubUser] = None
    assignees: List[GitHubUser] = []
    requested_reviewers: List[GitHubUser] = []
    labels: List[Label] = []
    head: dict
    base: dict
    author_association: str

# ----------------------------------------------------------------
# COMMITS
# ----------------------------------------------------------------

class CommitAuthor(BaseModel):
    """Git author info (inside the commit object)"""
    name: str
    email: str
    date: datetime

class CommitData(BaseModel):
    """The nested commit object"""
    author: CommitAuthor
    committer: CommitAuthor
    message: str
    tree: dict
    url: str
    comment_count: int
    verification: Optional[dict] = None

class CommitResponse(BaseModel):
    """Response model for GET /repos/{owner}/{repo}/commits"""
    sha: str
    node_id: str
    commit: CommitData
    url: str
    html_url: str
    comments_url: str
    author: Optional[GitHubUser] = None
    committer: Optional[GitHubUser] = None
    parents: List[dict]