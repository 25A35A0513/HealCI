from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class IncidentInput(BaseModel):
    repo_path: str = "./demo_repo"
    github_repo_url: Optional[str] = None
    subdir: Optional[str] = None
    error_log: str = ""
    branch_name: str = "main"
    auto_open_pr: bool = False


class AgentStep(BaseModel):
    step_name: Literal[
        "clone_repo",
        "parse_log",
        "locate_code",
        "check_memory",
        "generate_patch",
        "verify_test",
        "open_pr",
    ]
    status: Literal["running", "passed", "failed"]
    summary: str
    details: Optional[str] = None


class PatchProposal(BaseModel):
    target_file: str
    root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    unified_diff: str
    patched_content: str


class TriageRunResult(BaseModel):
    run_id: str
    incident: IncidentInput
    steps: List[AgentStep]
    proposal: Optional[PatchProposal] = None
    tests_passed: bool = False
    test_output: str = ""
    pr_url: Optional[str] = None
    memory_hit: bool = False