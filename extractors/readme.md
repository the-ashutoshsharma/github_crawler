
# `extractors/` — Static Analysis & Signal Extraction Layer

## Overview

The `extractors/` folder contains all logic responsible for **understanding data without executing it**.
This layer converts raw inputs (code text, dependency files, activity metadata) into **structured signals**.

Extractors are **pure analyzers**.
They **do not fetch data**, **do not store data**, and **do not control execution**.

---

## What the `extractors/` Layer Does

This layer is responsible for:

* Parsing source code statically (AST-based)
* Extracting structural information from code
* Understanding project dependencies
* Deriving intent and activity signals from human actions

It answers the question:

> *“What does this data represent?”*

---

## Core Design Principles

### Zero Side Effects

* Extractors are read-only
* No network calls
* No database writes
* No global state mutation

### Deterministic Analysis

* Same input → same output
* No probabilistic or heuristic-heavy logic
* No machine learning in core extraction

### Input → Output Functions

* Clear inputs
* Clear structured outputs
* Easy to test and reason about

---

## Files and Responsibilities

### `ast_engine.py`

**Role:** Code Structure Analyzer

Responsibilities:

* Parse source code using ASTs
* Extract functions, classes, and imports
* Support multiple programming languages

Must NOT:

* Execute code
* Use regex for parsing logic
* Call GitHub APIs
* Write to storage

---

### `dependency_parser.py`

**Role:** Environment & Dependency Analyzer

Responsibilities:

* Parse dependency declaration files
* Normalize dependencies into a common format
* Support multiple ecosystems (Python, Node, etc.)

Must NOT:

* Install dependencies
* Resolve transitive dependencies
* Call external systems

---

### `intent_parser.py`

**Role:** Human Activity Signal Analyzer

Responsibilities:

* Analyze commits, pull requests, and issues
* Extract keywords and activity metrics
* Derive high-level intent signals

Must NOT:

* Store data
* Create embeddings
* Make assumptions beyond available metadata

---

## Dependency Rules (Strict)

Allowed imports:

* Standard library
* Parsing libraries (e.g., Tree-sitter)
* `utils/` helpers (text cleaning only)

Forbidden imports:

* `core/`
* `storage/`
* `client.py`
* `crawler.py`

Extractors are **consumers**, never **controllers**.

---

## Execution Context

Extractors are always called by `crawler.py`.
They never initiate execution on their own.

```
crawler.py
   ↓
extractors/
   ├── ast_engine.py
   ├── dependency_parser.py
   └── intent_parser.py
```

---

## What Must Never Appear in `extractors/`

* ❌ HTTP requests
* ❌ Database connections
* ❌ Async I/O
* ❌ Vector embedding logic
* ❌ Business workflows

If an extractor starts “doing things”, it is no longer an extractor.

---

## Mental Model

> The `extractors/` layer is a team of analysts.
> They read information carefully and report facts — they do not act on them.

---

## One-Line Summary

**The `extractors/` folder turns raw data into meaning — without executing, storing, or controlling anything.**



