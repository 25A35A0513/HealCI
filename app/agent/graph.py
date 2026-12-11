import os
import random
import re
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple, TypedDict

import httpx
from google import genai
from google.genai import errors, types
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field, ValidationError

from app.agent.memory import IncidentMemory
from app.agent.prompts import SYSTEM_PROMPT, build_patch_prompt
from app.agent.tools import (
    build_unified_diff,
    extract_candidate_files,
    read_repo_files,
    strip_line_numbers,
)
from app.schemas import AgentStep, PatchProposal

RETRYABLE_CODES = {429, 500, 502, 503, 504}
SKIP_MODEL_CODES = {404}


class LLMUnavailableError(RuntimeError):
    """Raised when every model stays overloaded/unreachable after all retry rounds."""


class LLMPatchDecision(BaseModel):
    target_file: str = Field(
        description="Relative path of the file to modify (must match one of the provided files)"
    )
    root_cause: str = Field(description="Concise explanation of why the error happened")
    confidence: float = Field(ge=0.0, le=1.0)
    patched_content: str = Field(
        description="Complete updated file source code without line numbers or markdown fences"
    )


class AgentState(TypedDict):
    repo_path: str
    error_log: str
    candidate_files: List[str]
    file_contents: dict[str, str]
    attempt: int
    max_retries: int
    proposal: Optional[PatchProposal]
    tests_passed: bool
    test_output: str
    steps: List[AgentStep]
    memory_hit: bool
    past_incidents: List[dict]


def _parse_decision(response) -> LLMPatchDecision:
    """Safely extract LLMPatchDecision from Gemini structured output."""
    if getattr(response, "parsed", None) is not None:
        return response.parsed

    raw_text = (response.text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
    return LLMPatchDecision.model_validate_json(cleaned)


def _is_transient_network_error(exc: Exception) -> bool:
    name = type(exc).__name__
    return isinstance(
        exc, (TimeoutError, OSError, httpx.TimeoutException, httpx.TransportError)
    ) or any(tok in name for tok in ("Timeout", "Transport", "Connect", "Network", "Protocol"))


def _generate_with_resilience(
    client,
    models: List[str],
    contents: str,
    config: types.GenerateContentConfig,
    rounds: int = 3,
    base_delay: float = 3.0,
):
    """
    Sweep the model list; if every model fails with a transient error, wait
    (exponential backoff + jitter) and sweep again. Non-transient errors
    (400/401/403 ...) are raised immediately.
    """
    last_error: Optional[Exception] = None
    for rnd in range(rounds):
        for model in models:
            try:
                return client.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except errors.APIError as exc:
                code = getattr(exc, "code", None)
                if code in RETRYABLE_CODES or code in SKIP_MODEL_CODES:
                    last_error = exc
                    continue
                raise
            except Exception as exc:
                if _is_transient_network_error(exc):
                    last_error = exc
                    continue
                raise
        if rnd < rounds - 1:
            time.sleep(min(base_delay * 2**rnd, 30) + random.random())

    raise LLMUnavailableError(
        "All Gemini models are currently overloaded or unreachable. Please retry in a minute."
    ) from last_error
def _normalize_target_file(raw: str, repo_name: str) -> str:
    """Clean up a path returned by the LLM (backslashes, ./ prefix, repo-folder prefix)."""
    target = raw.strip().replace("\\", "/")
    while target.startswith("./"):
        target = target[2:]
    target = target.lstrip("/")
    if target.startswith(f"{repo_name}/"):
        target = target[len(repo_name) + 1 :]
    return target


def build_triage_graph(
    run_sandbox_tests: Callable[[str, str, str], Tuple[bool, str]],
    model_name: Optional[str] = None,
    memory: Optional[IncidentMemory] = None,
):
    """
    run_sandbox_tests(repo_path, target_file, patched_content) -> (passed: bool, output: str)
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set. Add it to your .env file.")

    resolved_model = model_name or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    fallback_models = [
        m.strip()
        for m in os.getenv(
            "GEMINI_FALLBACK_MODELS", "gemini-3.6-flash,gemini-3.1-flash-lite"
        ).split(",")
        if m.strip()
    ]
    models_to_try = list(dict.fromkeys([resolved_model, *fallback_models]))
    llm_rounds = int(os.getenv("LLM_RETRY_ROUNDS", "3"))
    llm_base_delay = float(os.getenv("LLM_RETRY_BASE_DELAY", "3"))
    incident_memory = memory or IncidentMemory()

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=90_000),
    )

    def parse_log_node(state: AgentState) -> dict:
        candidates = extract_candidate_files(state["error_log"], state["repo_path"])
        step = AgentStep(
            step_name="parse_log",
            status="passed" if candidates else "failed",
            summary=f"Identified {len(candidates)} candidate file(s) from traceback.",
            details=", ".join(candidates) if candidates else "No matching repo files found.",
        )
        return {
            "candidate_files": candidates,
            "steps": [*state["steps"], step],
        }

    def locate_code_node(state: AgentState) -> dict:
        contents = read_repo_files(state["repo_path"], state["candidate_files"])
        step = AgentStep(
            step_name="locate_code",
            status="passed" if contents else "failed",
            summary=f"Loaded {len(contents)} file(s) for root-cause analysis.",
            details="\n".join(contents.keys()),
        )
        return {
            "file_contents": contents,
            "steps": [*state["steps"], step],
        }

    def check_memory_node(state: AgentState) -> dict:
        repo = Path(state["repo_path"]).resolve()
        exact = incident_memory.find_exact_match(repo.name, state["error_log"])

        if exact:
            target_file = exact["target_file"]
            orig_path = (repo / target_file).resolve()
            if repo in orig_path.parents and orig_path.exists():
                original_text = orig_path.read_text(encoding="utf-8")
                diff_text = build_unified_diff(original_text, exact["patched_content"], target_file)
                proposal = PatchProposal(
                    target_file=target_file,
                    root_cause=f"[Memory Hit] {exact['root_cause']}",
                    confidence=exact["confidence"],
                    unified_diff=diff_text,
                    patched_content=exact["patched_content"],
                )
                step = AgentStep(
                    step_name="check_memory",
                    status="passed",
                    summary=f"Instant memory hit! Reusing verified fix for {target_file} (0 LLM calls).",
                    details=f"Matched signature: {exact['error_signature']}\nPreviously reused: {exact['times_reused']} time(s)",
                )
                return {
                    "memory_hit": True,
                    "proposal": proposal,
                    "past_incidents": [exact],
                    "steps": [*state["steps"], step],
                }

        similar = incident_memory.find_similar(
            repo.name, state["error_log"], state["candidate_files"]
        )
        step = AgentStep(
            step_name="check_memory",
            status="passed",
            summary=(
                f"No exact match; found {len(similar)} similar past fix(es) to guide Gemini."
                if similar
                else "No matching past incidents in memory; invoking Gemini."
            ),
            details="\n".join(s["error_signature"] for s in similar) if similar else None,
        )
        return {
            "memory_hit": False,
            "past_incidents": similar,
            "steps": [*state["steps"], step],
        }

    def generate_patch_node(state: AgentState) -> dict:
        attempt = state["attempt"] + 1
        if not state["file_contents"]:
            step = AgentStep(
                step_name="generate_patch",
                status="failed",
                summary=f"Attempt {attempt}: No source files available to patch.",
            )
            return {
                "attempt": attempt,
                "memory_hit": False,
                "proposal": None,
                "steps": [*state["steps"], step],
            }

        prompt = build_patch_prompt(
            error_log=state["error_log"],
            files_with_lines=state["file_contents"],
            attempt=attempt,
            previous_test_output=state.get("test_output", ""),
            past_incidents=state.get("past_incidents", []),
        )

        response = _generate_with_resilience(
            client,
            models_to_try,
            prompt,
            types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=LLMPatchDecision,
                temperature=0.1,
            ),
            rounds=llm_rounds,
            base_delay=llm_base_delay,
        )

        try:
            decision = _parse_decision(response)
        except (ValidationError, ValueError) as exc:
            step = AgentStep(
                step_name="generate_patch",
                status="failed",
                summary=f"Attempt {attempt}: Model returned an unparseable response.",
                details=str(exc)[:1000],
            )
            return {
                "attempt": attempt,
                "memory_hit": False,
                "proposal": None,
                "steps": [*state["steps"], step],
            }

        repo = Path(state["repo_path"]).resolve()
        target_file = _normalize_target_file(decision.target_file, repo.name)

        orig_path = (repo / target_file).resolve()
        if repo not in orig_path.parents:
            step = AgentStep(
                step_name="generate_patch",
                status="failed",
                summary=f"Attempt {attempt}: Model proposed a path outside the repo.",
                details=decision.target_file,
            )
            return {
                "attempt": attempt,
                "memory_hit": False,
                "proposal": None,
                "steps": [*state["steps"], step],
            }

        patched_content = strip_line_numbers(decision.patched_content)
        if not patched_content.endswith("\n"):
            patched_content += "\n"

        original_text = orig_path.read_text(encoding="utf-8") if orig_path.exists() else ""
        diff_text = build_unified_diff(original_text, patched_content, target_file)

        proposal = PatchProposal(
            target_file=target_file,
            root_cause=decision.root_cause,
            confidence=decision.confidence,
            unified_diff=diff_text,
            patched_content=patched_content,
        )

        step = AgentStep(
            step_name="generate_patch",
            status="passed",
            summary=f"Attempt {attempt}: Proposed fix for {target_file} (confidence {decision.confidence:.0%}).",
            details=decision.root_cause,
        )
        return {
            "attempt": attempt,
            "memory_hit": False,
            "proposal": proposal,
            "steps": [*state["steps"], step],
        }

    def verify_test_node(state: AgentState) -> dict:
        proposal = state["proposal"]
        if not proposal:
            step = AgentStep(
                step_name="verify_test",
                status="failed",
                summary=f"Attempt {state['attempt']}: No patch to verify.",
            )
            return {
                "tests_passed": False,
                "test_output": "No proposal generated.",
                "steps": [*state["steps"], step],
            }

        passed, output = run_sandbox_tests(
            state["repo_path"],
            proposal.target_file,
            proposal.patched_content,
        )

        if passed:
            repo_name = Path(state["repo_path"]).resolve().name
            clean_root_cause = proposal.root_cause.removeprefix("[Memory Hit] ").strip()
            incident_memory.record_fix(
                repo_name=repo_name,
                error_log=state["error_log"],
                target_file=proposal.target_file,
                root_cause=clean_root_cause,
                unified_diff=proposal.unified_diff,
                patched_content=proposal.patched_content,
                confidence=proposal.confidence,
                reused=bool(state.get("memory_hit", False)),
            )

        label = "Memory Replay" if state.get("memory_hit") else f"Attempt {state['attempt']}"
        step = AgentStep(
            step_name="verify_test",
            status="passed" if passed else "failed",
            summary=(
                f"{label}: All sandbox tests passed! (Saved to Incident Memory)"
                if passed
                else f"{label}: Sandbox tests failed; evaluating next step."
            ),
            details=output[-1000:],
        )
        return {
            "tests_passed": passed,
            "test_output": output,
            "steps": [*state["steps"], step],
        }

    def route_after_memory(state: AgentState) -> str:
        if state.get("memory_hit") and state.get("proposal"):
            return "verify_test"
        return "generate_patch"

    def should_retry(state: AgentState) -> str:
        if state["tests_passed"] or not state["file_contents"]:
            return END
        if state["attempt"] <= state["max_retries"]:
            return "generate_patch"
        return END

    workflow = StateGraph(AgentState)
    workflow.add_node("parse_log", parse_log_node)
    workflow.add_node("locate_code", locate_code_node)
    workflow.add_node("check_memory", check_memory_node)
    workflow.add_node("generate_patch", generate_patch_node)
    workflow.add_node("verify_test", verify_test_node)

    workflow.set_entry_point("parse_log")
    workflow.add_edge("parse_log", "locate_code")
    workflow.add_edge("locate_code", "check_memory")
    workflow.add_conditional_edges(
        "check_memory",
        route_after_memory,
        {"verify_test": "verify_test", "generate_patch": "generate_patch"},
    )
    workflow.add_edge("generate_patch", "verify_test")
    workflow.add_conditional_edges(
        "verify_test",
        should_retry,
        {"generate_patch": "generate_patch", END: END},
    )

    return workflow.compile()