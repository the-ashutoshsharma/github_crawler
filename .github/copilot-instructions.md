# GitHub Crawler & Analyzer AI Instructions

You are an expert developer working on `gh_crawler`, a production-grade repository analyzer. This project converts GitHub repositories into structured knowledge using the REST API and deterministic parsing.

## 1. Project Intent
- **What it IS**: A high-integrity, async, schema-first crawler using deterministic AST parsing.
- **What it NOT**: It is NOT a backup tool, it DOES NOT clone (`git clone`), and it NEVER executes untrusted code.
- **Safety**: Zero-execution policy. Deterministic logic only (no probabilistic LLM-based parsing in core).

## 2. High-Level Execution Flow
1. **Trigger**: `main.py` initializes `core/crawler.py`.
2. **Fetch**: `core/client.py` calls GitHub API; validates vs `models/schema.py`.
3. **Analyze**: `core/crawler.py` passes raw data to `extractors/` (pure functions).
4. **Transform**: Extractors return `models/domain.py` objects.
5. **Persist**: `storage/database.py` (SQL) and `storage/vector_store.py` (FAISS) save domain models.

## 3. Folder/File Responsibilities
- **`config/`**: Policy/Settings. `settings.py` owns all secrets and constants.
- **`core/`**: Orchestration (Impure).
    - `crawler.py`: Lifecycle management.
    - `client.py`: API communication + Schema validation.
- **`models/`**: Data Contracts (Pure).
    - `schema.py`: External API shapes (Pydantic).
    - `domain.py`: Internal canonical shapes.
- **`extractors/`**: Intel/Analysis (Pure). AST parsing via `tree-sitter`.
- **`storage/`**: Persistence (Impure). SQLAlchemy and FAISS.
- **`utils/`**: Stateless helpers. Standard library only.

## 4. Dependency Graph & Directional Rules
- **Rule**: `main.py` -> `core` -> (`models`, `extractors`, `storage`).
- **Forbidden Cycles**: No circular imports. `models` must not import `core`. `extractors` must not import `storage`.
- **Registry**:
    - `core/client` -> `models/schema`
    - `core/crawler` -> `models/domain`, `extractors`, `storage`
    - `storage` -> `models/domain`
    - `extractors` -> `models/domain`
    - `utils` -> NO internal project imports.

## 5. Allowed / Forbidden Imports
- **Allowed**: 
    - `from config.settings import settings` in `core` and `storage`.
    - `from models import domain` in `extractors`, `storage`, and `core/crawler`.
- **Forbidden**:
    - `import httpx` in `extractors` or `storage`. Networking is EXCLUSIVELY for `core/client`.
    - `import sqlalchemy` in `core` or `extractors`.
    - Any project import inside `utils/`.

## 6. Pure vs Impure Boundaries
- **Pure (No I/O)**: `models/`, `extractors/`, `utils/`. These must be testable without mocks.
- **Impure (I/O)**: `core/`, `storage/`.

## 7. Configuration & Secret Ownership
- All configuration MUST come from `config.settings.settings`.
- No `os.getenv` or `os.environ` outside `config/settings.py`.
- `GITHUB_TOKEN` must always be handled as `pydantic.SecretStr`.

## 8. Logging Rules
- Use the `gh_crawler` logger from `config.logging_config`.
- Do NOT use `print()`. Use `logger.info()`, `logger.error()`, etc.
- Console logs: Human-friendly. File logs: Detailed (filename/line).

## 9. Async vs Sync Boundaries
- All networking (`core/client.py`) MUST be `async` using `httpx`.
- Core orchestration (`core/crawler.py`) MUST be `async`.
- `extractors` SHOULD be `sync` pure functions for performance and simplicity.

## 10. Modification & Refactor Safety
- **Schema Safety**: If `models/schema.py` changes, you MUST verify `core/client.py`.
- **Domain Safety**: If `models/domain.py` changes, checks MUST be performed on `storage/` and `core/crawler.py`.
- **Boundary Preservation**: Never move I/O logic (like database calls) into `extractors/` or `models/`.

## 11. Dependency-Consistency Repair Rules
- **Downstream Updates**: When modifying a `models/domain.py` field, you MUST update all corresponding `SQLAlchemy` models in `storage/database.py`.
- **Forbidden Modification**: Never modify `config/settings.py` to fix a bug in `core/`. Fix the logic, not the policy.

## 12. "Never Do This" (Hard Constraints)
- **NEVER** use `git clone` or touch the local filesystem for target repo files.
- **NEVER** use `requests`. Use `httpx.AsyncClient`.
- **NEVER** add `try/except: pass`. All errors must be logged or raised.
- **NEVER** store sensitive data (tokens) in the database.

## 13. Decision Priority
1. **Architecture**: Preservation of boundaries is the highest priority.
2. **Safety**: No code execution or token leakage.
3. **Correctness**: Validated data vs schemas.
4. **Completeness**: Crawling depth and coverage.

## 14. Conflicts & Ambiguity
- If instructions are unclear or conflicting, **STOP** and ask for clarification. 
- Prioritize **Strictness** over **Helper-driven shortcuts**.

## 15. API Interaction Rules
- **Rate Limit Headers**: Logic MUST respect `X-RateLimit-Remaining` and `X-RateLimit-Reset`.
- **429 Handling**: If a 429 is received, sleep for `X-RateLimit-Reset - NOW` exactly. Do not use generic exponential backoff for primary rate limits.
- **Pagination**: MUST use Link header pagination (not manual page number guessing).

## 16. AI/ML Implementation Constraints
- **Embeddings**: MUST use `sentence-transformers` (Local CPU).
- **Forbidden**: NEVER import `openai`, `anthropic`, or make external API calls for vectorization.
- **Determinism**: The embedding generation must be wrapped in a function that guarantees the same input produces the exact same vector (set random seeds if necessary).

## 17. AST / Tree-Sitter Guidelines
- **Language Loading**: Use `tree_sitter_languages` (pre-built wheels) where possible to avoid requiring a local C compiler.
- **Fail-Safe**: If AST parsing fails (syntax error in target repo), catch the exception, log a warning, and treat the file as plain text. DO NOT crash the crawler on a syntax error in a target file.