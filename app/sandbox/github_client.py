import os
import time

from app.schemas import PatchProposal


def create_fix_pr(
    proposal: PatchProposal,
    base_branch: str = "main",
    test_summary: str = "",
) -> str:
    """
    Creates a new branch on GitHub, updates target_file, and opens a Pull Request.
    Falls back to a simulated PR URL if GITHUB_TOKEN / GITHUB_REPO are unset.
    """
    token = os.getenv("GITHUB_TOKEN")
    repo_name = os.getenv("GITHUB_REPO")  # e.g. "your-org/demo-repo"

    if not token or not repo_name:
        return f"https://github.com/demo/self-healing-ci/pull/simulated-{int(time.time())}"

    from github import Github, UnknownObjectException

    gh = Github(token)
    repo = gh.get_repo(repo_name)
    fix_branch = f"ai-self-heal/{int(time.time())}"
    target_path = proposal.target_file.replace("\\", "/")

    base_ref = repo.get_git_ref(f"heads/{base_branch}")
    repo.create_git_ref(ref=f"refs/heads/{fix_branch}", sha=base_ref.object.sha)

    commit_msg = f"fix: resolve issue in {target_path} via Self-Healing CI"
    try:
        existing = repo.get_contents(target_path, ref=fix_branch)
    except UnknownObjectException:  # file doesn't exist on this branch yet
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