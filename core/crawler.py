import asyncio
import logging
from datetime import datetime
from typing import List, Tuple, Any

from sqlalchemy.exc import IntegrityError

# Internal Modules
from config.settings import settings
from core.client import GitHubClient, GitHubClientError
from core.rate_limiter import rate_limiter
from models.schema import RepositoryResponse, GitTreeResponse, CommitResponse
from models.domain import (
    Repository, FileStructure, CodeSymbol, Dependency, Issue, Commit
)
from storage.database import get_session
from storage.vector_store import vector_store

# Extractors
from extractors.ast_engine import ast_engine
from extractors.dependency_parser import dependency_parser
from extractors.intent_parser import intent_parser, PriorityLevel

logger = logging.getLogger("gh_crawler")

class RepoCrawler:
    """
    Orchestrates the crawling process for a single repository.
    Pipeline: Fetch -> Validate -> Parse -> Persist -> Embed.
    """
    
    def __init__(self, owner: str, repo_name: str, client: GitHubClient):
        self.owner = owner
        self.repo = repo_name
        self.client = client
        self.full_name = f"{owner}/{repo_name}"
        self.db_repo_id = None # Set after metadata fetch

    async def run(self):
        """
        Main execution flow.
        """
        logger.info(f"🚀 Starting crawl for {self.full_name}...")
        
        try:
            # 1. Identity & Metadata (Blocking Step)
            # We need the Repo ID before saving anything else
            repo_meta = await self.client.get_repo_details(self.owner, self.repo)
            self.db_repo_id = self._save_repo_metadata(repo_meta)
            
            # 2. Parallel Fetching: Structure, Evolution, Requirements
            # We launch these tasks concurrently to maximize throughput
            logger.info("📡 Fetching Git Tree, Issues, and Commits...")
            
            tree_task = self.client.get_git_tree(self.owner, self.repo, repo_meta.default_branch)
            issues_task = self.client.get_issues(self.owner, self.repo, limit=100)
            commits_task = self.client.get_commits(self.owner, self.repo, limit=50) # Last 50 commits
            
            # Await all
            git_tree, issues, commits = await asyncio.gather(
                tree_task, issues_task, commits_task
            )
            
            # 3. Process Evolution (Commits & Issues)
            # This also handles Intent Parsing & Vector Embedding
            await self._process_evolution(issues, commits)
            
            # 4. Process File Structure (The Heavy Lift)
            if git_tree.truncated:
                logger.warning(f"⚠️ Repo {self.full_name} is huge! Tree truncated by GitHub.")
            
            await self._process_file_tree(git_tree)

            # 5. Final Save (Vector Store)
            vector_store.save()
            logger.info(f"✅ Crawl complete for {self.full_name}")

        except GitHubClientError as e:
            logger.error(f"❌ Crawl aborted for {self.full_name}: {e}")
        except Exception as e:
            logger.exception(f"🔥 Unexpected crash for {self.full_name}: {e}")

    # ----------------------------------------------------------------
    # STEP 1: METADATA
    # ----------------------------------------------------------------
    
    def _save_repo_metadata(self, meta: RepositoryResponse) -> int:
        """Upsert repository record."""
        with get_session() as session:
            repo = session.query(Repository).filter_by(id=meta.id).first()
            if not repo:
                repo = Repository(id=meta.id)
            
            repo.owner = meta.owner.login
            repo.name = meta.name
            repo.full_name = meta.full_name
            repo.description = meta.description
            repo.html_url = str(meta.html_url)
            repo.language = meta.language
            repo.is_private = meta.private
            repo.stars = meta.stargazers_count
            repo.forks = meta.forks_count
            repo.created_at = meta.created_at
            repo.updated_at = meta.updated_at
            repo.last_crawled_at = datetime.utcnow()
            
            session.add(repo)
            session.commit()
            return repo.id

    # ----------------------------------------------------------------
    # STEP 2: EVOLUTION (Commits & Issues)
    # ----------------------------------------------------------------

    async def _process_evolution(self, issues: list, commits: list):
        """
        Process Issues and Commits.
        - Parses Intent (Why was this changed?)
        - Saves to DB
        - Adds to Vector Store
        """
        
        # --- A. COMMITS ---
        commit_texts = []
        commit_metas = []
        
        with get_session() as session:
            for c in commits:
                # 1. Parse Intent
                analysis = intent_parser.parse(c.commit.message)
                
                # 2. Save to DB
                if not session.query(Commit).filter_by(sha=c.sha).first():
                    db_commit = Commit(
                        sha=c.sha,
                        repo_id=self.db_repo_id,
                        author_name=c.commit.author.name,
                        message=c.commit.message,
                        date=c.commit.author.date,
                        primary_intent=analysis.primary_intent.value,
                        priority=analysis.priority.value,
                        is_breaking=analysis.is_breaking_change,
                        intent_confidence=analysis.confidence
                    )
                    session.add(db_commit)
                    
                    # Prepare for Vector Store
                    commit_texts.append(c.commit.message)
                    commit_metas.append({
                        "repo_id": self.db_repo_id,
                        "type": "commit",
                        "id": c.sha,
                        "intent": analysis.primary_intent.value
                    })
            session.commit()

        # --- B. ISSUES ---
        issue_texts = []
        issue_metas = []
        
        with get_session() as session:
            for i in issues:
                # 1. Parse Intent
                text_content = f"{i.title}\n{i.body or ''}"
                analysis = intent_parser.parse(text_content)
                
                # 2. Save to DB
                existing = session.query(Issue).filter_by(id=i.id).first()
                if not existing:
                    # FIX: Use dot notation (l.name) instead of dict access (l['name'])
                    label_names = [l.name for l in i.labels]
                    
                    db_issue = Issue(
                        id=i.id,
                        repo_id=self.db_repo_id,
                        number=i.number,
                        title=i.title,
                        body=i.body,
                        state=i.state,
                        is_pull_request=(i.pull_request is not None),
                        created_at=i.created_at,
                        labels=label_names,  # <-- Fixed here
                        primary_intent=analysis.primary_intent.value,
                        priority=analysis.priority.value,
                        intent_confidence=analysis.confidence
                    )
                    session.add(db_issue)
                    
                    # Vector Store
                    issue_texts.append(text_content)
                    issue_metas.append({
                        "repo_id": self.db_repo_id,
                        "type": "pr" if i.pull_request else "issue",
                        "id": str(i.id),
                        "priority": analysis.priority.value
                    })
            session.commit()

        # --- C. VECTOR EMBEDDING (Background) ---
        if commit_texts:
            await vector_store.add_texts(commit_texts, commit_metas)
        if issue_texts:
            await vector_store.add_texts(issue_texts, issue_metas)

    # ----------------------------------------------------------------
    # STEP 3: FILE STRUCTURE (Code & Dependencies)
    # ----------------------------------------------------------------

    async def _process_file_tree(self, tree: GitTreeResponse):
        """
        Iterates through the file tree, downloads content, and parses it.
        """
        tasks = []
        
        for node in tree.tree:
            if node.type != "blob": continue
            
            path = node.path.lower()
            
            is_code = any(path.endswith(ext) for ext in ast_engine.extension_map.keys())
            is_dep = path.split("/")[-1] in [
                "package.json", "requirements.txt", "pyproject.toml", "go.mod"
            ]
            
            if is_code or is_dep:
                tasks.append((node, is_code, is_dep))

        logger.info(f"📂 Found {len(tasks)} files to process in {self.full_name}")

        chunk_size = 5 
        
        for i in range(0, len(tasks), chunk_size):
            chunk = tasks[i : i + chunk_size]
            await asyncio.gather(*(self._process_single_file(node, is_code, is_dep) for node, is_code, is_dep in chunk))
            await asyncio.sleep(0.1)

    async def _process_single_file(self, node, is_code: bool, is_dep: bool):
        """Fetch -> Parse -> Save for one file."""
        content = await self.client.get_file_content(self.owner, self.repo, node.sha)
        if not content:
            return

        semantics = None
        dependencies = []
        
        if is_code:
            semantics = ast_engine.parse(content, node.path)
        
        if is_dep:
            file_name = node.path.split("/")[-1]
            dependencies = dependency_parser.parse(file_name, content)

        self._persist_file_data(node, semantics, dependencies)

    def _persist_file_data(self, node, semantics, dependencies):
        """Writes parsed file data to SQL."""
        with get_session() as session:
            file_record = FileStructure(
                repo_id=self.db_repo_id,
                path=node.path,
                file_name=node.path.split("/")[-1],
                extension=node.path.split(".")[-1] if "." in node.path else None,
                type="blob",
                is_entry_point=self._is_entry_point(node.path)
            )
            session.add(file_record)
            session.flush()
            
            if semantics:
                for sym in semantics.symbols:
                    db_sym = CodeSymbol(
                        file_id=file_record.id,
                        name=sym.name,
                        type=sym.type,
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                        content_summary=sym.docstring
                    )
                    session.add(db_sym)
            
            if dependencies:
                for dep in dependencies:
                    db_dep = Dependency(
                        repo_id=self.db_repo_id,
                        package_name=dep.name,
                        version=dep.version,
                        operator=dep.operator,
                        scope=dep.scope,
                        source_type=dep.source_type,
                        extras=dep.extras
                    )
                    session.add(db_dep)

            session.commit()

    def _is_entry_point(self, path: str) -> bool:
        """Heuristic to guess if a file is an entry point."""
        p = path.lower()
        return any(x in p for x in ["main.", "index.", "app.", "server.", "manage.py"])