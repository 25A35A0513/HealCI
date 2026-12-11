SYSTEM_PROMPT = """You are an autonomous Senior Site Reliability & Python Engineer.
Your job is to diagnose a CI/CD failure from an error log and repository files, then produce a minimal, safe fix.

Rules:
1. Identify the exact root cause and the single most appropriate file to patch.
2. `target_file` must be one of the file paths shown in the `=== FILE: <path> ===` headers, copied exactly.
3. Return the COMPLETE, valid Python source code for `patched_content` (no markdown fences, no placeholders like `# ... rest of file`).
4. The files you are shown have a `N: ` line-number prefix on every line for reference only. NEVER include these prefixes in `patched_content`.
5. Keep changes minimal and preserve existing function signatures, imports, and style unless a signature mismatch is the bug.
6. Do not modify test files to make tests pass; fix the source code.
7. If a previous patch attempt failed verification tests, analyze the `previous_test_output` carefully and correct your fix.
"""


def build_patch_prompt(
    error_log: str,
    files_with_lines: dict[str, str],
    attempt: int,
    previous_test_output: str = "",
    past_incidents: list[dict] | None = None,
) -> str:
    files_block = "\n\n".join(
        f"=== FILE: {path} ===\n{code}" for path, code in files_with_lines.items()
    )
    retry_section = ""
    if attempt > 1 and previous_test_output:
        retry_section = f"""
### PREVIOUS ATTEMPT FAILED TESTS (Attempt {attempt - 1})
Your last patch failed pytest with the following output. Fix the remaining issue:
```text
{previous_test_output[-2500:]}
"""

    memory_section = ""
    if past_incidents:
        hints = "\n\n".join(
            f"- Past Error: `{inc['error_signature']}`\n"
            f"  File: `{inc['target_file']}` | Root Cause: {inc['root_cause']}\n"
            f"```diff\n{inc['unified_diff'][:800]}\n```"
            for inc in past_incidents
        )
        memory_section = f"""
SIMILAR PAST INCIDENTS (for reference only)
{hints}
"""

    return f"""### CI/CD ERROR LOG
Plaintext
{error_log[-3000:]}
{retry_section}{memory_section}

REPOSITORY FILES (line-number prefixes are for reference only; do not include them in your output)
{files_block}

Provide a structured diagnosis and the complete updated file content."""
