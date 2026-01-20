Perfect. Neeche **production-grade, Copilot-friendly `utils/README.md`** hai.
Tone **strict**, **clean**, and **support-layer focused** — bilkul utilities jaise hone chahiye.

You can paste this directly.

---

# `utils/` — Shared Helpers & Pure Utilities

## Overview

The `utils/` folder contains **small, reusable helper functions** used across the system.
These utilities provide **supporting functionality** but do **not define system behavior**.

This layer exists to **avoid duplication**, **centralize common logic**, and **keep core modules clean**.

---

## What the `utils/` Layer Does

The utilities layer is responsible for:

* Text normalization and cleaning
* Deterministic hashing and ID generation
* Small, stateless helper logic shared across modules

It answers the question:

> *“What common helper logic should not live in core business modules?”*

---

## Core Design Principles

### Pure Functions Only

* No side effects
* No global state
* Same input → same output

### Zero Knowledge of the System

* Utilities do not know about crawling
* Utilities do not know about GitHub
* Utilities do not know about databases or vectors

### Reusability Over Cleverness

* Simple, explicit implementations
* No hidden behavior
* Easy to test and reason about

---

## Files and Responsibilities

### `text_cleaner.py`

**Role:** Text Normalization Utility

Responsibilities:

* Normalize human-written text
* Remove noise (extra whitespace, punctuation, formatting)
* Prepare text for analysis or embedding

Must NOT:

* Interpret meaning
* Perform NLP analysis
* Create embeddings
* Access storage or APIs

---

### `hashing.py`

**Role:** Deterministic Identity Utility

Responsibilities:

* Generate stable, deterministic hashes
* Support deduplication and idempotency
* Ensure identical inputs produce identical IDs

Must NOT:

* Use randomness or salts
* Encode business meaning
* Perform similarity matching

---

## Dependency Rules (Strict)

Allowed imports:

* Standard library only

Forbidden imports:

* `config/`
* `core/`
* `storage/`
* `extractors/`
* `models/`

Utilities must remain **fully independent**.

---

## Execution Context

Utilities are **called by other layers**, never executed directly.

```
core / storage / extractors
        ↓
      utils/
```

---

## What Must Never Appear in `utils/`

* ❌ HTTP or network calls
* ❌ Database connections
* ❌ Async logic
* ❌ Configuration loading
* ❌ System state

If a utility needs context, it does not belong here.

---

## Mental Model

> The `utils/` layer is a **toolbox**.
> It contains tools, not decisions.

---

## One-Line Summary

**The `utils/` folder provides simple tools that everyone uses — without knowing anything about the system.**

---

If you want next:

* `tests/README.md`
* `scripts/README.md`
* `docs/README.md`
* or a **single master architecture README**

Just say the word 👊
