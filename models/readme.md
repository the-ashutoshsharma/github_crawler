

# `models/` — Data Contracts & Canonical Structures

## Overview

The `models/` folder defines **what data looks like inside the system**.
It contains **schemas and domain models**, not logic, behavior, or workflows.

This layer exists to **stabilize data boundaries** between:

* external systems (GitHub API)
* internal components (crawler, storage, extractors)

Models answer the question:

> *“What shape must the data have?”*

---

## What the `models/` Layer Does

The `models/` layer is responsible for:

* Defining strict schemas for external API data
* Defining canonical internal data structures
* Decoupling internal representations from external formats
* Providing typed, validated contracts across the system

This ensures **predictability and correctness** everywhere else.

---

## Core Design Principles

### Data, Not Behavior

* Models contain fields and types
* No business logic
* No I/O
* No side effects

### Boundary Enforcement

* External data must pass schema validation
* Invalid or unexpected data fails early
* Internal code never works with unvalidated data

### Decoupling

* GitHub API formats are isolated from internal models
* External changes do not ripple through the system
* Internal logic remains stable over time

---

## Files and Responsibilities

### `schema.py`

**Role:** External Data Validation Layer

Responsibilities:

* Define schemas for GitHub API responses
* Validate raw JSON from external APIs
* Fail fast on missing or malformed data

Must NOT:

* Contain crawling logic
* Save or transform data
* Know about internal storage

Used by:

* `core/client.py` ONLY

---

### `domain.py`

**Role:** Internal Canonical Models

Responsibilities:

* Define internal representations of repositories, files, symbols, dependencies, etc.
* Serve as the “golden schema” for the system
* Decouple internal data from external formats

Must NOT:

* Depend on GitHub API schemas
* Include persistence logic
* Include business rules

Used by:

* `storage/database.py`
* `core/crawler.py`

---

## Dependency Rules (Strict)

Allowed imports:

* Standard library
* Pydantic (for typing and validation)

Forbidden imports:

* `core/`
* `storage/`
* `extractors/`
* `client.py`
* `crawler.py`

Models must remain **pure data contracts**.

---

## Execution Context

Models are **never executed directly**.
They are instantiated and consumed by other layers.

```
GitHub API JSON
   ↓
models/schema.py
   ↓
validated objects
   ↓
models/domain.py
```

---

## What Must Never Appear in `models/`

* ❌ HTTP or network logic
* ❌ Database sessions
* ❌ Parsing logic
* ❌ Control flow
* ❌ Async code

If a model “does something”, it is no longer a model.

---

## Mental Model

> The `models/` layer is the **legal contract** of the system.
> Everything else must obey it.

---

## One-Line Summary

**The `models/` folder defines truth — everything else operates around it.**

