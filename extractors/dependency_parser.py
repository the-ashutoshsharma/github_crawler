import json
import re
import logging
from typing import List, Optional, Tuple, Dict, Set
from dataclasses import dataclass, field

try:
    import tomllib
except ImportError:
    import tomli as tomllib

logger = logging.getLogger("gh_crawler")

@dataclass
class ExtractedDependency:
    """
    Normalized representation of a software dependency.
    """
    name: str
    version: Optional[str] = None
    operator: Optional[str] = None  # ==, >=, <, ^, ~
    scope: str = "production"       # production, dev, peer, indirect, build
    source_type: str = "registry"   # registry, git, file, url, workspace
    extras: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.name or not self.name.strip():
            raise ValueError("Dependency name cannot be empty")
        
        # Clean up version if it got "latest" or "*"
        if self.version in ["*", "latest", ""]:
            self.version = None

        # Normalize scope
        self.scope = self.scope.lower()

class DependencyParser:
    """
    Parses manifest files (package.json, pyproject.toml, go.mod, etc.)
    into a standardized dependency graph.
    """

    # Non-greedy version matcher (Stopping at comments or spaces)
    # Group 1: Operator (>=)
    # Group 2: Version (1.2.3-alpha)
    VERSION_PATTERN = re.compile(
        r"^([<>!=~^]+)?\s*([0-9]+(?:\.[0-9]+)*(?:[a-zA-Z0-9\-\+\.]*)?)"
    )

    # Captures name[extras]
    PYTHON_NAME_PATTERN = re.compile(r"^([A-Za-z0-9_\-\.]+)(?:\[([^\]]+)\])?")

    def parse(self, file_name: str, content: str) -> List[ExtractedDependency]:
        file_name = file_name.lower()
        deps = []

        try:
            if file_name == "package.json":
                deps = self._parse_package_json(content)
            elif file_name == "requirements.txt":
                deps = self._parse_requirements_txt(content)
            elif file_name == "pyproject.toml":
                deps = self._parse_pyproject_toml(content)
            elif file_name == "go.mod":
                deps = self._parse_go_mod(content)
            # Add placeholders for Lock files (requires complex parsers)
            # elif file_name == "poetry.lock": ...
            
            return self._deduplicate(deps)

        except Exception as e:
            # Catch specific parsing errors but don't crash the crawler
            logger.error(f"Failed to parse {file_name}: {str(e)}")
            return []

    def _deduplicate(self, deps: List[ExtractedDependency]) -> List[ExtractedDependency]:
        """
        Merges duplicates.
        Rule: 'production' scope overrides 'dev'.
        """
        unique_map: Dict[str, ExtractedDependency] = {}
        
        for dep in deps:
            key = dep.name.lower()
            if key not in unique_map:
                unique_map[key] = dep
            else:
                existing = unique_map[key]
                # If we find a production instance of a dev dep, upgrade it
                if existing.scope == "dev" and dep.scope == "production":
                    existing.scope = "production"
                # Merge extras
                existing.extras = list(set(existing.extras + dep.extras))
        
        return list(unique_map.values())

    def _split_version(self, raw_str: str) -> Tuple[Optional[str], Optional[str]]:
        """Splits '>=1.0.0' into operator and version."""
        if not raw_str: return None, None
        
        # Check for non-registry sources
        if any(s in raw_str for s in ["git+", "http:", "https:", "ssh:", "file:", "github:", "workspace:"]):
            return None, raw_str # Return as version string, let logic handle source_type

        match = self.VERSION_PATTERN.match(raw_str.strip())
        if match:
            return match.group(1), match.group(2)
        return None, raw_str

    def _detect_source_type(self, version_str: str) -> str:
        if not version_str: return "registry"
        if "git" in version_str or "github.com" in version_str: return "git"
        if "file:" in version_str: return "file"
        if "workspace:" in version_str: return "workspace"
        if "http" in version_str: return "url"
        return "registry"

    # ------------------------------------------------------------------
    # PARSERS
    # ------------------------------------------------------------------

    def _parse_package_json(self, content: str) -> List[ExtractedDependency]:
        deps = []
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("Invalid JSON in package.json")
            return []

        scope_map = {
            "dependencies": "production",
            "devDependencies": "dev",
            "peerDependencies": "peer"
        }

        for json_key, scope in scope_map.items():
            for name, ver_str in data.get(json_key, {}).items():
                op, ver = self._split_version(ver_str)
                src = self._detect_source_type(ver_str)
                
                deps.append(ExtractedDependency(
                    name=name, version=ver, operator=op, scope=scope, source_type=src
                ))
        return deps

    def _parse_requirements_txt(self, content: str) -> List[ExtractedDependency]:
        deps = []
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue

            # "requests[security]==2.0 ; python_version..." -> "requests[security]==2.0"
            clean_line = line.split("#")[0].split(";")[0].strip()
            
            # Parse Name and Extras
            name_match = self.PYTHON_NAME_PATTERN.match(clean_line)
            if not name_match: continue
            
            name = name_match.group(1)
            extras = name_match.group(2).split(",") if name_match.group(2) else []
            
            # Extract version part (everything after name+extras)
            # requests[extra]>=1.0 -> >=1.0
            version_part = clean_line[name_match.end():].strip()
            op, ver = self._split_version(version_part)
            
            deps.append(ExtractedDependency(
                name=name, version=ver, operator=op, scope="production", extras=extras
            ))
        return deps

    def _parse_pyproject_toml(self, content: str) -> List[ExtractedDependency]:
        deps = []
        try:
            data = tomllib.loads(content)
        except Exception:
            return []

        # 1. PEP 621 (Standard) - [project] dependencies
        project = data.get("project", {})
        for dep_str in project.get("dependencies", []):
            # Reuse logic (similar to requirements.txt but cleaner)
            name_match = self.PYTHON_NAME_PATTERN.match(dep_str)
            if name_match:
                name = name_match.group(1)
                extras = name_match.group(2).split(",") if name_match.group(2) else []
                version_part = dep_str[name_match.end():].strip()
                op, ver = self._split_version(version_part)
                deps.append(ExtractedDependency(name, ver, op, "production", "registry", extras))

        # 2. Poetry (Legacy & Modern)
        poetry = data.get("tool", {}).get("poetry", {})
        if poetry:
            # A. Main Dependencies
            self._extract_poetry_section(deps, poetry.get("dependencies", {}), "production")
            
            # B. Dev Dependencies (Legacy)
            self._extract_poetry_section(deps, poetry.get("dev-dependencies", {}), "dev")
            
            # C. Dependency Groups (Modern)
            groups = poetry.get("group", {})
            for group_name, group_data in groups.items():
                scope = "dev" if group_name in ["dev", "test", "docs"] else group_name
                self._extract_poetry_section(deps, group_data.get("dependencies", {}), scope)

        return deps

    def _extract_poetry_section(self, deps_list, section_data, scope):
        """Helper to handle Poetry's complex dictionary format."""
        for name, constraint in section_data.items():
            if name.lower() == "python": continue
            
            ver_str = ""
            src = "registry"
            extras = []

            if isinstance(constraint, dict):
                # { version = "^1.0", python = "..." }
                ver_str = constraint.get("version", "")
                extras = constraint.get("extras", [])
                
                if "git" in constraint:
                    src = "git"
                    ver_str = constraint["git"] # Use URL as identity
                elif "path" in constraint or "file" in constraint:
                    src = "file"
            else:
                ver_str = str(constraint)

            op, ver = self._split_version(ver_str)
            
            deps_list.append(ExtractedDependency(
                name=name, version=ver, operator=op, scope=scope, source_type=src, extras=extras
            ))

    def _parse_go_mod(self, content: str) -> List[ExtractedDependency]:
        deps = []
        in_require = False
        in_replace = False
        
        # Track replacements: original -> new
        replacements = {} 

        lines = content.splitlines()
        
        # Pass 1: Scan for replacements
        for line in lines:
            line = line.strip()
            if line.startswith("replace "):
                # replace github.com/old => github.com/new v1.0
                parts = line.split("=>")
                if len(parts) == 2:
                    orig = parts[0].replace("replace", "").strip()
                    new_part = parts[1].strip().split()
                    if new_part:
                        replacements[orig] = new_part[0] # New name/path

        # Pass 2: Require
        for line in lines:
            line = line.strip()
            if not line: continue
            
            # Block detection
            if line.startswith("require") and "(" in line: in_require = True; continue
            if line == ")" and in_require: in_require = False; continue
            
            if in_require or line.startswith("require "):
                parts = line.split()
                # Remove "require" keyword if inline
                if parts[0] == "require": parts = parts[1:]
                
                if len(parts) >= 2:
                    name = parts[0]
                    ver = parts[1]
                    
                    # Check indirect
                    scope = "indirect" if "// indirect" in line else "production"
                    
                    # Apply replacement if exists
                    actual_name = replacements.get(name, name)
                    src = "registry"
                    if actual_name != name:
                        src = "replaced"
                        
                    deps.append(ExtractedDependency(
                        name=actual_name, version=ver, scope=scope, source_type=src
                    ))
        return deps

dependency_parser = DependencyParser()