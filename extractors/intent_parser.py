import re
import logging
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Optional, Dict

from utils.text_cleaner import text_cleaner

logger = logging.getLogger("gh_crawler")


class IntentType(str, Enum):
    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    PERFORMANCE = "performance"
    DOCS = "docs"
    SECURITY = "security"
    CHORE = "chore"
    REVERT = "revert"
    DEPS = "dependencies"
    UNKNOWN = "unknown"


class PriorityLevel(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class IntentAnalysis:
    """Structured representation of change intent."""
    primary_intent: IntentType
    priority: PriorityLevel
    confidence: float = 0.0
    scope: Optional[str] = None
    scope_source: str = "text"  # 'conventional' | 'filepath' | 'text'
    is_breaking_change: bool = False
    referenced_issues: List[int] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)


class IntentParser:
    """Determines the 'Why' behind code changes."""

    MAX_TEXT_LENGTH = 50000  # Prevent ReDoS

    _CONVENTIONAL_PATTERN = re.compile(
        r"^(?P<type>feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert|deps|improvement|release|wip)"
        r"(?P<breaking>!)?"
        r"(?:\((?P<scope>[^)]+)\))?:\s?"
        r"(?P<desc>.*)",
        re.IGNORECASE | re.DOTALL
    )

    _BREAKING_FOOTER_PATTERN = re.compile(
        r"^BREAKING[\s-]CHANGE[S]?:",
        re.MULTILINE | re.IGNORECASE
    )

    _ISSUE_REF_PATTERN = re.compile(
        r"\b(?:fix|fixes|close|closes|resolve|resolves|related|ref|refs)?\s*(?:#|GH-)(\d+)\b",
        re.IGNORECASE
    )

    _WEIGHTED_KEYWORDS: Dict[IntentType, Dict[str, float]] = {
        IntentType.SECURITY: {
            "cve": 3.0, "vulnerability": 3.0, "exploit": 3.0,
            "security": 2.0, "patch": 1.5, "secret": 2.0, "leak": 2.0
        },
        IntentType.BUGFIX: {
            "crash": 2.5, "fix": 2.0, "bug": 2.0,
            "broken": 2.0, "error": 1.5, "fail": 1.5
        },
        IntentType.PERFORMANCE: {
            "optimize": 2.5, "performance": 2.5,
            "slow": 2.0, "memory": 2.0, "latency": 2.0
        },
        IntentType.REFACTOR: {
            "refactor": 3.0, "cleanup": 2.0,
            "simplify": 1.5, "rewrite": 2.0
        },
        IntentType.FEATURE: {
            "add": 2.0, "new": 2.0, "implement": 2.5,
            "introduce": 2.0, "enable": 2.0
        },
        IntentType.DOCS: {
            "docs": 2.0, "documentation": 2.5,
            "readme": 2.0, "typo": 1.5
        },
        IntentType.DEPS: {
            "dependency": 2.5, "dependencies": 2.5,
            "deps": 2.0, "upgrade": 1.5
        },
        IntentType.REVERT: {
            "revert": 3.0, "rollback": 2.5
        }
    }

    _SEVERITY_KEYWORDS = {
        PriorityLevel.CRITICAL: {"critical", "urgent", "crash", "data loss", "breaking"},
        PriorityLevel.HIGH: {"important", "major", "severe", "blocker"},
        PriorityLevel.LOW: {"typo", "minor", "trivial"}
    }

    _KNOWN_SCOPES = {
        "auth", "api", "ui", "frontend", "backend",
        "core", "utils", "tests", "docs", "db",
        "models", "config"
    }

    def parse(
        self,
        text: str,
        changed_files: Optional[List[str]] = None
    ) -> IntentAnalysis:

        if not text:
            return self._create_empty_analysis()

        if len(text) > self.MAX_TEXT_LENGTH:
            logger.warning("Commit message too long, truncating")
            text = text[:self.MAX_TEXT_LENGTH]

        clean_text = text_cleaner.clean_commit_message(text)

        referenced_issues = self._extract_issue_refs(text)
        is_breaking = bool(self._BREAKING_FOOTER_PATTERN.search(text))

        # 1️⃣ Conventional Commit (highest confidence)
        cc_analysis = self._try_conventional_commit(clean_text)
        if cc_analysis:
            cc_analysis.referenced_issues = referenced_issues
            cc_analysis.confidence = 1.0

            if cc_analysis.scope:
                cc_analysis.scope_source = "conventional"

            if is_breaking:
                cc_analysis.is_breaking_change = True
                cc_analysis.priority = PriorityLevel.CRITICAL

            return cc_analysis

        # 2️⃣ Fallback heuristic analysis
        analysis = self._fallback_analysis(
            clean_text, is_breaking, referenced_issues
        )

        # 3️⃣ Filepath-based scope (better than text)
        if changed_files:
            file_scope = self._extract_scope_from_paths(changed_files)
            if file_scope:
                analysis.scope = file_scope
                analysis.scope_source = "filepath"
                return analysis

        # 4️⃣ Text heuristic scope (last resort)
        text_scope = self._extract_scope_heuristic(clean_text)
        if text_scope:
            analysis.scope = text_scope
            analysis.scope_source = "text"

        return analysis

    def _try_conventional_commit(self, text: str) -> Optional[IntentAnalysis]:
        first_line = text.split("\n")[0].strip()
        match = self._CONVENTIONAL_PATTERN.match(first_line)

        if not match:
            return None

        groups = match.groupdict()
        raw_type = groups["type"].lower()
        scope = groups["scope"].lower() if groups["scope"] else None
        breaking = bool(groups["breaking"])

        intent_map = {
            "feat": IntentType.FEATURE,
            "fix": IntentType.BUGFIX,
            "perf": IntentType.PERFORMANCE,
            "refactor": IntentType.REFACTOR,
            "docs": IntentType.DOCS,
            "revert": IntentType.REVERT,
            "deps": IntentType.DEPS,
            "chore": IntentType.CHORE,
            "build": IntentType.CHORE,
            "ci": IntentType.CHORE,
            "test": IntentType.CHORE,
            "wip": IntentType.CHORE,
            "release": IntentType.CHORE,
            "improvement": IntentType.FEATURE
        }

        intent = intent_map.get(raw_type, IntentType.CHORE)
        priority = self._determine_priority(intent, text, breaking)

        return IntentAnalysis(
            primary_intent=intent,
            priority=priority,
            scope=scope,
            is_breaking_change=breaking,
            keywords=[raw_type]
        )

    def _fallback_analysis(
        self, text: str, is_breaking: bool, referenced_issues: List[int]
    ) -> IntentAnalysis:

        lower = text.lower()
        scores: Dict[IntentType, float] = {}

        for intent, keywords in self._WEIGHTED_KEYWORDS.items():
            score = sum(w for k, w in keywords.items() if k in lower)
            if score > 0:
                scores[intent] = score

        if not scores:
            intent = IntentType.UNKNOWN
            confidence = 0.0
        else:
            intent = max(scores.keys(), key=lambda k: scores[k])
            confidence = min(scores[intent] / (sum(scores.values()) + 1), 0.9)

        priority = self._determine_priority(intent, text, is_breaking)

        return IntentAnalysis(
            primary_intent=intent,
            priority=priority,
            confidence=confidence,
            is_breaking_change=is_breaking,
            referenced_issues=referenced_issues,
            keywords=list(scores.keys())
        )

    def _extract_scope_from_paths(self, paths: List[str]) -> Optional[str]:
        """Extract scope from changed file paths (most reliable after conventional)."""
        counts: Dict[str, int] = {}

        for path in paths:
            parts = path.lower().split("/")
            if not parts:
                continue

            # src/auth/login.py → auth
            if parts[0] == "src" and len(parts) > 1:
                candidate = parts[1]
            else:
                candidate = parts[0]

            if candidate in self._KNOWN_SCOPES:
                counts[candidate] = counts.get(candidate, 0) + 1

        if counts:
            return max(counts, key=lambda x: counts.get(x, 0))

        return None

    def _extract_scope_heuristic(self, text: str) -> Optional[str]:
        """
        Basic text-based scope detection.

        ⚠️ Less reliable than filepath analysis.
        Prefer passing `changed_files` to parse().
        """
        for scope in self._KNOWN_SCOPES:
            if re.search(rf"\b{scope}\b", text, re.IGNORECASE):
                return scope
        return None

    def _determine_priority(
        self, intent: IntentType, text: str, is_breaking: bool
    ) -> PriorityLevel:

        if is_breaking or intent == IntentType.SECURITY:
            return PriorityLevel.CRITICAL

        lower = text.lower()
        for level, keywords in self._SEVERITY_KEYWORDS.items():
            if any(k in lower for k in keywords):
                return level

        if intent in {IntentType.BUGFIX, IntentType.PERFORMANCE, IntentType.REVERT}:
            return PriorityLevel.HIGH
        if intent == IntentType.FEATURE:
            return PriorityLevel.MEDIUM
        return PriorityLevel.LOW

    def _extract_issue_refs(self, text: str) -> List[int]:
        return [int(m) for m in self._ISSUE_REF_PATTERN.findall(text)]

    def _create_empty_analysis(self) -> IntentAnalysis:
        return IntentAnalysis(
            primary_intent=IntentType.UNKNOWN,
            priority=PriorityLevel.LOW,
            confidence=0.0
        )


intent_parser = IntentParser()
