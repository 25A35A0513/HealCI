import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Tuple

DEFAULT_TIMEOUT_SEC = int(os.getenv("SANDBOX_TIMEOUT_SEC", "60"))


def run_sandbox_tests(
    repo_path: str,
    target_file: str,
    patched_content: str,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> Tuple[bool, str]:
    """
    Copies repo_path into a temporary directory preserving its folder name,
    applies patched_content, runs pytest with isolated PYTHONPATH, and returns (passed, output).
    """
    source_repo = Path(repo_path).resolve()
    if not source_repo.exists():
        return False, f"Repository path does not exist: {source_repo}"

    with tempfile.TemporaryDirectory(prefix="ci_sandbox_") as tmp_dir_raw:
        # Resolve so the traversal check below compares like with like. On Windows the temp
        # dir can be a short 8.3 path (C:\Users\NAGAVE~1\...) while .resolve() expands it.
        tmp_dir = Path(tmp_dir_raw).resolve()
        sandbox_repo = tmp_dir / source_repo.name
        shutil.copytree(
            source_repo,
            sandbox_repo,
            ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache"),
        )

        patch_target = (sandbox_repo / target_file).resolve()
        if sandbox_repo not in patch_target.parents:
            return False, f"Security blocked path traversal outside sandbox: {target_file}"

        patch_target.parent.mkdir(parents=True, exist_ok=True)
        patch_target.write_text(patched_content, encoding="utf-8")

        env = os.environ.copy()
        env["PYTHONPATH"] = str(tmp_dir)
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        try:
            proc = subprocess.run(
                [
                    sys.executable, "-m", "pytest",
                    "-v", "--tb=short", "-p", "no:cacheprovider",
                    source_repo.name,
                ],
                cwd=str(tmp_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            combined = f"{proc.stdout}\n{proc.stderr}".strip()
            return proc.returncode == 0, combined
        except subprocess.TimeoutExpired:
            return False, f"Sandbox pytest timed out after {timeout_sec}s."
        except Exception as exc:
            return False, f"Sandbox execution error: {exc}"