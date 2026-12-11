import difflib
import re
from pathlib import Path
from typing import Dict, List

_EXCLUDED_DIRS = {".venv", "venv", "site-packages", "__pycache__", ".git"}
_LINE_NUMBER_PREFIX = re.compile(r"^\d+: ?")


def _is_test_path(rel: Path) -> bool:
    name = rel.name
    return (
        rel.parts[0] in {"tests", "test"}
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


def _is_excluded(rel: Path) -> bool:
    return any(part in _EXCLUDED_DIRS for part in rel.parts)


def extract_candidate_files(error_log: str, repo_path: str) -> List[str]:
    """Extract Python file paths from standard tracebacks AND pytest --tb=short output."""
    repo = Path(repo_path).resolve()
    matches = re.findall(r'File ["\']([^"\']+\.py)["\']', error_log)
    matches += re.findall(r'([A-Za-z0-9_./\\-]+\.py):\d+:', error_log)
    found: List[str] = []

    for raw_path in matches:
        p = Path(raw_path)
        stripped = Path(*p.parts[1:]) if len(p.parts) > 1 and p.parts[0] == repo.name else p
        candidates = [p] if p.is_absolute() else [repo / p, repo / stripped, repo / p.name]
        for cand in candidates:
            try:
                resolved = cand.resolve()
                if resolved.exists() and repo in resolved.parents:
                    rel_path = resolved.relative_to(repo)
                    rel = rel_path.as_posix()  # forward slashes: safe for GitHub and the LLM
                    if not _is_test_path(rel_path) and not _is_excluded(rel_path) and rel not in found:
                        found.append(rel)
            except Exception:
                continue

    # Always include sibling non-test .py files (like models.py) up to 5 files for cross-file context
    for py_file in sorted(repo.rglob("*.py")):
        rel_path = py_file.relative_to(repo)
        rel = rel_path.as_posix()
        if (
            not _is_test_path(rel_path)
            and not _is_excluded(rel_path)
            and py_file.name != "__init__.py"
            and rel not in found
        ):
            found.append(rel)

    return found[:5]


def read_repo_files(repo_path: str, rel_paths: List[str]) -> Dict[str, str]:
    """Read target source files with line numbers for accurate LLM reasoning."""
    repo = Path(repo_path).resolve()
    contents: Dict[str, str] = {}
    for rel in rel_paths:
        target = (repo / rel).resolve()
        if target.exists() and repo in target.parents:
            lines = target.read_text(encoding="utf-8").splitlines()
            numbered = "\n".join(f"{i+1}: {line}" for i, line in enumerate(lines))
            contents[rel] = numbered
    return contents


def strip_line_numbers(code: str) -> str:
    """
    Safety net: if the LLM echoed the 'N: ' prefixes back, remove them.
    Only acts when EVERY non-empty line carries the prefix, so real code is never touched.
    """
    lines = code.splitlines()
    non_empty = [ln for ln in lines if ln.strip()]
    if non_empty and all(_LINE_NUMBER_PREFIX.match(ln) for ln in non_empty):
        return "\n".join(_LINE_NUMBER_PREFIX.sub("", ln, count=1) for ln in lines)
    return code


def build_unified_diff(original_text: str, patched_text: str, file_path: str) -> str:
    """Generate a clean git-compatible unified diff."""
    orig_lines = original_text.splitlines(keepends=True)
    patch_lines = patched_text.splitlines(keepends=True)
    diff = difflib.unified_diff(
        orig_lines,
        patch_lines,
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff)