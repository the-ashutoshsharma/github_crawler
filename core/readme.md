Overview

The core/ folder contains the execution engine of the system.
It is responsible for coordinating all major actions, managing control flow, and interacting with external systems such as GitHub.

This layer does not analyze data and does not store data.
It orchestrates components that do.

What the core/ Layer Does

The core/ layer is responsible for:

Talking to the GitHub API

Enforcing rate limits and retries

Coordinating the crawl lifecycle

Controlling execution order and concurrency

Delegating work to extractors and storage layers

It acts as the central nervous system of the crawler.

Core Design Principles
Single Point of Control

All execution decisions flow through crawler.py

No other module controls execution order

Prevents hidden or duplicated workflows

Strict Separation of Concerns

Networking logic lives in client.py

Rate limiting lives in rate_limiter.py

Orchestration lives in crawler.py

No business logic leaks across boundaries

Asynchronous, Rate-Aware Execution

All network calls are asynchronous

GitHub API limits are respected at all times

Backoff and retries are handled centrally

Files and Responsibilities
crawler.py

Role: System Orchestrator (the “brain”)

Responsibilities:

Define the crawl lifecycle

Decide execution order

Coordinate parallel vs sequential tasks

Call extractors and storage modules

Must NOT:

Make raw HTTP requests

Parse code directly

Write SQL or vector logic

This file knows about all other major components, but no component knows about it (except main.py).

client.py

Role: GitHub API Interface

Responsibilities:

Communicate with GitHub REST APIs

Handle authentication

Normalize errors and responses

Validate API data via schemas

Must NOT:

Save data

Parse code

Call extractors

Implement crawl logic

rate_limiter.py

Role: API Safety Guard

Responsibilities:

Enforce GitHub rate limits

Parse rate limit headers

Delay requests when required

Must NOT:

Make HTTP requests

Know about repositories or crawling

Interact with storage or extractors

Dependency Rules (Non-Negotiable)

crawler.py may import:

client.py

extractors

storage modules

utils

client.py may import:

configuration

schemas

rate limiter

rate_limiter.py may import:

configuration only

Forbidden:

Extractors importing core/

Storage importing core/

Client importing crawler

Execution Flow (Simplified)
main.py
  ↓
crawler.py
  ├── client.py        → GitHub API
  ├── extractors       → Static analysis
  ├── storage          → Persistence
  └── vector_store     → Semantic memory


Only crawler.py controls execution order.

What Must Never Appear in core/

❌ Database schema definitions

❌ AST parsing logic

❌ Text cleaning logic

❌ Hardcoded configuration

❌ Business-specific heuristics

If logic belongs elsewhere, core/ should delegate, not implement.

Mental Model

The core/ layer is the conductor of an orchestra.
It does not play instruments, but ensures everything plays at the right time.

One-Line Summary

The core/ folder controls when things happen, not how they are implemented.