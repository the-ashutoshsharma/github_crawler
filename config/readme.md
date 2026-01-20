Overview

The config/ folder defines all global rules, assumptions, and switches for the system.
It centralizes configuration so that system behavior can be changed without modifying business logic or code flow.

This folder does not perform any work.
It only describes how work should be done across the system.

What the config/ Folder Controls

The config/ layer determines:

How the system behaves in different environments

What limits the system operates under

How logging, paths, and global settings are applied

Which values can be changed without touching core logic

In short, it answers:

“Under what rules should the system run?”

Typical Contents of config/

The folder generally contains:

Environment variable mappings (tokens, paths, limits)

Global constants (timeouts, concurrency limits)

Logging configuration (format, levels, outputs)

Feature switches and flags

Values that must be adjustable without code changes

All configuration is intended to be externalized and centralized.

Core Responsibilities
Centralized Configuration

All global configuration lives in one place

No hardcoded values scattered across the codebase

Predictable and discoverable system behavior

Environment Separation

Development, staging, and production behavior is controlled via .env

The same codebase runs everywhere

Only configuration changes between environments

Fail-Fast Validation

Missing or invalid configuration stops the system at startup

Examples:

Missing GITHUB_TOKEN

Invalid database path

Prevents partially running or silently broken systems

Global Consistency

Logging level is consistent everywhere

Rate limits are applied uniformly

Timeouts and limits behave the same across modules

Non-Business Logic Zone

The config/ folder must never contain:

Crawling logic

Parsing logic

Database logic

Application workflows

Its purpose is policy, not execution.

Typical Files and Their Roles
settings.py

Defines system inputs and global constants

Loads environment variables

Handles validation and defaults

Exposes configuration in a typed, structured way

logging_config.py

Defines how the system logs information

Controls format, verbosity, and destinations

Serves as the foundation for debugging and observability

Dependency Direction

Almost every part of the system reads from config/

client

crawler

storage

logging

The config/ folder does not import or call anything else

One-way dependency rule:

config  →  rest of the system


Breaking this rule is an architectural violation.

What Must Never Appear in config/

❌ HTTP or network calls

❌ Database connections

❌ Async code

❌ Business rules

❌ Conditional crawling logic

If any of these appear here, the purpose of config/ is compromised.

Mental Model

The config/ folder is the constitution of the system.
It defines the rules under which everything else operates.

One-Line Summary

The config/ folder is the system’s control panel — it does not do work, but it decides how all work is done.