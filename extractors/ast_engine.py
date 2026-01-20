import logging
from typing import List, Optional, Dict
from dataclasses import dataclass

# Robust import for tree-sitter
try:
    from tree_sitter_languages import get_parser
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False

logger = logging.getLogger("gh_crawler")

@dataclass
class Symbol:
    name: str
    type: str  # function, class, method
    docstring: Optional[str]
    start_line: int
    end_line: int

@dataclass
class FileSemantics:
    path: str
    symbols: List[Symbol]

class ASTEngine:
    """
    Parses source code to extract high-level symbols (Classes, Functions).
    Uses tree-sitter-languages for easy binary management.
    """

    def __init__(self):
        # Maps file extensions to tree-sitter language names
        self.extension_map = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".go": "go",
            ".java": "java",
            ".cpp": "cpp",
            ".c": "c",
            ".rs": "rust"
        }
        
        # Cache parsers to avoid reloading
        self._parsers = {}

    def parse(self, content: str, file_path: str) -> Optional[FileSemantics]:
        """
        Main entry point. Analyzes code content.
        """
        if not TREE_SITTER_AVAILABLE:
            return None

        ext = "." + file_path.split(".")[-1].lower()
        lang_name = self.extension_map.get(ext)
        
        if not lang_name:
            return None

        try:
            parser = self._get_parser(lang_name)
            if not parser:
                return None

            # Tree-sitter expects bytes
            tree = parser.parse(bytes(content, "utf8"))
            root_node = tree.root_node
            
            symbols = []
            self._extract_symbols(root_node, symbols, content.splitlines())
            
            return FileSemantics(path=file_path, symbols=symbols)

        except Exception as e:
            # Log only once per file type to avoid infinite spam if broken
            # logger.warning(f"AST parse failed for {file_path}: {e}")
            return None

    def _get_parser(self, lang_name: str):
        """Lazy load parsers safely."""
        if lang_name not in self._parsers:
            try:
                # get_parser() handles the complex initialization automatically
                self._parsers[lang_name] = get_parser(lang_name)
            except Exception as e:
                logger.debug(f"Could not load parser for {lang_name}: {e}")
                self._parsers[lang_name] = None
                
        return self._parsers.get(lang_name)

    def _extract_symbols(self, node, symbols: List[Symbol], source_lines: List[str]):
        """
        Recursive function to find function/class definitions.
        """
        # Define what node types we care about
        # This covers Python, JS, TS, Go, Java loosely
        interesting_types = {
            "class_definition", "function_definition", "method_definition", # Python
            "class_declaration", "function_declaration", "method_declaration", # JS/TS/Java
            "func_literal", "function_declaration" # Go
        }

        if node.type in interesting_types:
            name = self._get_node_name(node, source_lines)
            if name:
                doc = self._get_docstring(node, source_lines)
                symbols.append(Symbol(
                    name=name,
                    type=node.type.replace("_definition", "").replace("_declaration", ""),
                    docstring=doc,
                    start_line=node.start_point[0] + 1, # 1-based indexing
                    end_line=node.end_point[0] + 1
                ))

        # Recurse
        for child in node.children:
            self._extract_symbols(child, symbols, source_lines)

    def _get_node_name(self, node, source_lines: List[str]) -> Optional[str]:
        """Extracts the identifier name from a node."""
        # Usually the name is in a child node called 'name' or 'identifier'
        for child in node.children:
            if child.type == "identifier" or child.type == "name":
                return source_lines[child.start_point[0]][child.start_point[1]:child.end_point[1]]
        return None

    def _get_docstring(self, node, source_lines: List[str]) -> Optional[str]:
        """Tries to find a comment block immediately preceding the node."""
        # This is a basic heuristic.
        # Tree-sitter traversal for previous sibling is needed for robust doc extraction.
        # Keeping it simple/empty for now to prevent crashes.
        return None

# Singleton
ast_engine = ASTEngine()