import os
import re
import time
from typing import Optional

from app.schemas import PatchProposal


def _extract_repo_slug(repo_url: Optional[str]) -> Optional[str]:
    if not repo_url:
        return None
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    match = re.search(r"github\.com[:/]([^/]+/[^/]+)$", cleaned)
    return match.group(1) if match else None


def create_fix_pr(
    proposal: PatchProposal,
    base_branch: str = "main",
    test_summary: str = "",
    repo_url: Optional[str] = None,
    subdir: Optional[str] = None,
) -> str:
    """
    Creates a new branch on GitHub, updates target_file, and opens a Pull Request.
    Falls back to a simulated PR URL if GITHUB_TOKEN or target repo are unset.
    """
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    repo_name = _extract_repo_slug(repo_url) or (os.getenv("GITHUB_REPO") or "").strip()

    if not token or not repo_name:
        return f"https://github.com/demo/self-healing-ci/pull/simulated-{int(time.time())}"

    from github import Github, UnknownObjectException

    gh = Github(token)
    repo = gh.get_repo(repo_name)
    fix_branch = f"ai-self-heal/{int(time.time())}"

    target_path = proposal.target_file.replace("\\", "/").lstrip("./")
    if subdir:
        clean_sub = subdir.strip().strip("/")
        if clean_sub and not target_path.startswith(f"{clean_sub}/"):
            target_path = f"{clean_sub}/{target_path}"

    base_ref = repo.get_git_ref(f"heads/{base_branch}")
    repo.create_git_ref(ref=f"refs/heads/{fix_branch}", sha=base_ref.object.sha)

    commit_msg = f"fix: resolve issue in {target_path} via Self-Healing CI"
    try:
        existing = repo.get_contents(target_path, ref=fix_branch)
    except UnknownObjectException:
        existing = None

    if existing is not None:
        repo.update_file(
            path=target_path,
            message=commit_msg,
            content=proposal.patched_content,
            sha=existing.sha,
            branch=fix_branch,
        )
    else:
        repo.create_file(
            path=target_path,
            message=commit_msg,
            content=proposal.patched_content,
            branch=fix_branch,
        )

    pr_body = (
        f"### Automated Root-Cause Analysis\n"
        f"{proposal.root_cause}\n\n"
        f"**Confidence:** `{proposal.confidence:.0%}`\n\n"
        f"### Sandbox Verification\n"
        f"```text\n{test_summary[-1000:]}\n```\n\n"
        f"### Diff Preview\n"
        f"```diff\n{proposal.unified_diff}\n```"
    )

    pr = repo.create_pull(
        title=f"[Self-Healing CI] Fix {target_path}",
        body=pr_body,
        head=fix_branch,
        base=base_branch,
    )
    return pr.html_url