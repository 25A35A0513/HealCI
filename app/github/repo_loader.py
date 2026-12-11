import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional, Tuple


GITHUB_URL_RE = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+(?:\.git)?/?$")


def _inject_token_if_needed(repo_url: str) -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token and repo_url.startswith("https://github.com/"):
        return repo_url.replace("https://github.com/", f"https://{token}@github.com/", 1)
    return repo_url


def clone_github_repo(
    repo_url: str,
    branch: str = "main",
    subdir: Optional[str] = None,
    timeout_sec: int = 45,
) -> Tuple[str, str]:
    """
    Shallow-clone a GitHub repo into a temporary directory.
    Returns (target_repo_path, temp_root_dir_to_cleanup).
    """
    clean_url = repo_url.strip().rstrip("/")
    if not GITHUB_URL_RE.match(clean_url):
        raise ValueError("Invalid GitHub URL. Use format: https://github.com/owner/repo")

    temp_root = tempfile.mkdtemp(prefix="healci_remote_")
    clone_dir = Path(temp_root) / "repo"
    auth_url = _inject_token_if_needed(clean_url)

    try:
        cmd = ["git", "clone", "--depth", "1", "--branch", branch, auth_url, str(clone_dir)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        if res.returncode != 0:
            # Fallback to default branch if specified branch doesn't exist
            res = subprocess.run(
                ["git", "clone", "--depth", "1", auth_url, str(clone_dir)],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            if res.returncode != 0:
                raise RuntimeError(f"git clone failed: {res.stderr.strip()}")

        target_path = clone_dir
        if subdir and subdir.strip():
            candidate = (clone_dir / subdir.strip().strip("/\\")).resolve()
            if clone_dir.resolve() not in candidate.parents and candidate != clone_dir.resolve():
                raise ValueError("Invalid subdir path outside cloned repository.")
            if not candidate.exists():
                raise ValueError(f"Subdirectory '{subdir}' not found in repository.")
            target_path = candidate

        return str(target_path), temp_root
    except Exception:
        shutil.rmtree(temp_root, ignore_errors=True)
        raise


def capture_live_pytest_failure(repo_path: str, timeout_sec: int = 30) -> str:
    """Run pytest on the freshly cloned repo to capture a real failing traceback."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(repo_path).resolve())

    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short"],
        cwd=repo_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
    )
    output = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    if res.returncode == 0:
        raise ValueError("All tests already pass in this repository—no failure to heal.")
    return output