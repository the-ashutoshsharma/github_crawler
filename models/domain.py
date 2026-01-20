from __future__ import annotations
from datetime import datetime
from typing import List, Optional
from sqlalchemy import (
    String, 
    Integer, 
    Boolean, 
    Text, 
    ForeignKey, 
    DateTime, 
    Index,
    JSON,
    Float
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    """Base registry for all SQLAlchemy models."""
    pass

# ----------------------------------------------------------------
# 1. REPOSITORY (The Root Entity)
# ----------------------------------------------------------------

class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    
    owner: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    full_name: Mapped[str] = mapped_column(String(512), unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    html_url: Mapped[str] = mapped_column(String(512))
    
    language: Mapped[Optional[str]] = mapped_column(String(100))
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    
    stars: Mapped[int] = mapped_column(Integer, default=0)
    forks: Mapped[int] = mapped_column(Integer, default=0)
    
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    last_crawled_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    files: Mapped[List["FileStructure"]] = relationship(
        "FileStructure", back_populates="repo", cascade="all, delete-orphan"
    )
    dependencies: Mapped[List["Dependency"]] = relationship(
        "Dependency", back_populates="repo", cascade="all, delete-orphan"
    )
    issues: Mapped[List["Issue"]] = relationship(
        "Issue", back_populates="repo", cascade="all, delete-orphan"
    )
    # NEW: Relationship to commits
    commits: Mapped[List["Commit"]] = relationship(
        "Commit", back_populates="repo", cascade="all, delete-orphan"
    )

# ----------------------------------------------------------------
# 2. FILE STRUCTURE (Structure Signal)
# ----------------------------------------------------------------

class FileStructure(Base):
    __tablename__ = "file_structures"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repositories.id"), nullable=False, index=True)
    
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[Optional[str]] = mapped_column(String(50))
    type: Mapped[str] = mapped_column(String(20)) # 'blob', 'tree'
    is_entry_point: Mapped[bool] = mapped_column(Boolean, default=False)
    
    repo: Mapped["Repository"] = relationship("Repository", back_populates="files")
    
    code_symbols: Mapped[List["CodeSymbol"]] = relationship(
        "CodeSymbol", back_populates="file", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("idx_repo_path", "repo_id", "path"),)

# ----------------------------------------------------------------
# 3. CODE SEMANTICS (AST Signal)
# ----------------------------------------------------------------

class CodeSymbol(Base):
    __tablename__ = "code_symbols"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("file_structures.id"), nullable=False, index=True)
    
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50)) # class, function
    
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    
    content_summary: Mapped[Optional[str]] = mapped_column(Text)
    
    file: Mapped["FileStructure"] = relationship("FileStructure", back_populates="code_symbols")

# ----------------------------------------------------------------
# 4. DEPENDENCIES (Supply Chain Signal)
# ----------------------------------------------------------------

class Dependency(Base):
    __tablename__ = "dependencies"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    
    package_name: Mapped[str] = mapped_column(String(255), nullable=False)
    
    # UPDATED: Fields to match DependencyParser dataclass
    version: Mapped[Optional[str]] = mapped_column(String(100))
    operator: Mapped[Optional[str]] = mapped_column(String(20)) # >=, ^, ~
    source_type: Mapped[str] = mapped_column(String(50), default="registry") # git, file, registry
    
    scope: Mapped[str] = mapped_column(String(50), default="production")
    
    # Store extras like ["security", "dev"]
    extras: Mapped[Optional[list]] = mapped_column(JSON)
    
    repo: Mapped["Repository"] = relationship("Repository", back_populates="dependencies")

# ----------------------------------------------------------------
# 5. EVOLUTION & INTENT (Issues & Commits)
# ----------------------------------------------------------------

class Issue(Base):
    __tablename__ = "issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[Optional[str]] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(50))
    is_pull_request: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    labels: Mapped[Optional[list]] = mapped_column(JSON)
    
    # UPDATED: Intent Analysis Fields
    primary_intent: Mapped[Optional[str]] = mapped_column(String(50)) # bugfix, feature
    priority: Mapped[Optional[str]] = mapped_column(String(50))       # high, critical
    intent_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    
    repo: Mapped["Repository"] = relationship("Repository", back_populates="issues")

class Commit(Base):
    """
    NEW: Represents code changes history.
    Stores metadata + Intent Analysis from commit messages.
    """
    __tablename__ = "commits"

    sha: Mapped[str] = mapped_column(String(40), primary_key=True)
    repo_id: Mapped[int] = mapped_column(ForeignKey("repositories.id"), nullable=False, index=True)
    
    author_name: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    date: Mapped[datetime] = mapped_column(DateTime)
    
    # Evolution Metrics
    additions: Mapped[int] = mapped_column(Integer, default=0)
    deletions: Mapped[int] = mapped_column(Integer, default=0)
    files_changed_count: Mapped[int] = mapped_column(Integer, default=0)
    
    # Intent Analysis Fields
    primary_intent: Mapped[Optional[str]] = mapped_column(String(50))
    priority: Mapped[Optional[str]] = mapped_column(String(50))
    is_breaking: Mapped[bool] = mapped_column(Boolean, default=False)
    intent_confidence: Mapped[float] = mapped_column(Float, default=0.0)

    repo: Mapped["Repository"] = relationship("Repository", back_populates="commits")