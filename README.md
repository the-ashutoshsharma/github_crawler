# github_crawler

A production-grade GitHub repository analyzer that converts GitHub repositories into structured knowledge using the GitHub REST API and deterministic AST parsing.

## 🎯 Project Overview

`gh_crawler` is a high-integrity, async, schema-first crawler that analyzes GitHub repositories with a focus on:
- **Deterministic Analysis**: AST-based parsing using tree-sitter
- **Zero-Execution Policy**: Never executes untrusted code
- **Safety First**: All data validated against strict Pydantic schemas
- **Efficient Storage**: SQL (SQLAlchemy) + Vector embeddings (FAISS)

## ✨ Features

- 🔍 **Deep Repository Analysis**: Parse structure, dependencies, and code intent
- 🚀 **Async Architecture**: High-performance async operations using httpx
- 📊 **Multi-Storage**: SQLAlchemy for structured data, FAISS for semantic search
- 🌳 **AST Parsing**: Language-aware code analysis via tree-sitter
- 🔒 **Rate-Limit Aware**: Respects GitHub API rate limits
- 📝 **Type-Safe**: Fully typed with Pydantic models

## 🏗️ Architecture

```
gh_crawler/
├── config/          # Configuration and settings
├── core/            # Orchestration layer (crawler, API client)
├── models/          # Data contracts (schemas, domain models)
├── extractors/      # Pure analysis functions (AST, dependencies)
├── storage/         # Persistence layer (SQL, FAISS)
└── utils/           # Stateless helpers
```

### Key Principles
- **Pure vs Impure Boundaries**: Clear separation between I/O and logic
- **No Circular Dependencies**: Strict unidirectional data flow
- **Schema Validation**: All external data validated via Pydantic

## 🚀 Getting Started

### Prerequisites
- Python 3.10+
- GitHub Personal Access Token

### Installation

1. Clone the repository:
```bash
git clone https://github.com/the-ashutoshsharma/github_crawler.git
cd github_crawler
```

2. Create virtual environment:
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/Mac
source .venv/bin/activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Configure environment:
Create a `.env` file with:
```env
GITHUB_TOKEN=your_github_token_here
LOG_LEVEL=INFO
```

### Usage

Run the crawler:
```bash
python main.py
```

## 📦 Dependencies

Core dependencies:
- **httpx**: Async HTTP client
- **pydantic**: Data validation
- **sqlalchemy**: Database ORM
- **faiss-cpu**: Vector similarity search
- **sentence-transformers**: Local embeddings
- **tree-sitter**: AST parsing
- **tree-sitter-languages**: Pre-built language parsers

## 🛡️ Safety & Constraints

- **Never uses `git clone`**: Operates purely via GitHub API
- **Zero-execution policy**: No code execution on target repositories
- **Token security**: GitHub tokens handled as `SecretStr`
- **Deterministic only**: No probabilistic parsing in core logic

## 📝 Configuration

All configuration is managed through `config/settings.py`:
- GitHub API settings
- Rate limiting policies
- Storage paths
- Logging configuration

## 🧪 Development

### Project Structure Rules
- `models/`: Pure data structures (no I/O)
- `extractors/`: Pure functions (no side effects)
- `core/`: Orchestration (async I/O operations)
- `storage/`: Persistence layer
- `utils/`: Stateless helpers (no project imports)

### Forbidden Patterns
- ❌ `git clone` or filesystem access to target repos
- ❌ Using `requests` (use `httpx` instead)
- ❌ Silent error handling (`try/except: pass`)
- ❌ Storing tokens in database

## 📄 License

This project is open source and available under the MIT License.

## 🤝 Contributing

Contributions welcome! Please ensure:
- Code follows architectural boundaries
- All data is validated via schemas
- Tests cover new functionality
- No circular dependencies introduced

## 👤 Author

Created by [Ashutosh Sharma](https://github.com/the-ashutoshsharma)

---

**Note**: This is a research/analysis tool. Always respect GitHub's Terms of Service and API rate limits.
