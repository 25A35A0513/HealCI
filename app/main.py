import json
import logging
import uuid
from typing import Dict

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from app.agent.graph import LLMUnavailableError, build_triage_graph
from app.agent.memory import IncidentMemory
from app.sandbox.github_client import create_fix_pr
from app.sandbox.runner import run_sandbox_tests
from app.schemas import AgentStep, IncidentInput, TriageRunResult

load_dotenv()

logger = logging.getLogger("self_healing_ci")

app = FastAPI(title="Self-Healing CI/CD Agent API")
incident_memory = IncidentMemory()
triage_graph = build_triage_graph(
    run_sandbox_tests=run_sandbox_tests,
    memory=incident_memory,
)
RUN_STORE: Dict[str, TriageRunResult] = {}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/memory")
def list_memory():
    return {"incidents": incident_memory.list_incidents()}


@app.delete("/memory")
def clear_memory():
    removed = incident_memory.clear()
    return {"cleared": removed}


@app.post("/triage", response_model=TriageRunResult)
def run_triage(incident: IncidentInput):
    run_id = str(uuid.uuid4())[:8]

    try:
        final_state = triage_graph.invoke({
            "repo_path": incident.repo_path,
            "error_log": incident.error_log,
            "candidate_files": [],
            "file_contents": {},
            "attempt": 0,
            "max_retries": 2,
            "proposal": None,
            "tests_passed": False,
            "test_output": "",
            "steps": [],
            "memory_hit": False,
            "past_incidents": [],
        })
    except LLMUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "30"},
        ) from exc

    steps = list(final_state.get("steps", []))
    proposal = final_state.get("proposal")
    tests_passed = bool(final_state.get("tests_passed", False))
    test_output = final_state.get("test_output", "")
    memory_hit = bool(final_state.get("memory_hit", False))
    pr_url = None

    if incident.auto_open_pr and tests_passed and proposal:
        try:
            pr_url = create_fix_pr(
                proposal=proposal,
                base_branch=incident.branch_name,
                test_summary=test_output,
            )
            steps.append(
                AgentStep(
                    step_name="open_pr",
                    status="passed",
                    summary="Opened verified pull request on GitHub.",
                    details=pr_url,
                )
            )
        except Exception as exc:
            logger.exception("Auto PR creation failed")
            steps.append(
                AgentStep(
                    step_name="open_pr",
                    status="failed",
                    summary="Patch verified, but opening the pull request failed.",
                    details=str(exc)[:1000],
                )
            )

    result = TriageRunResult(
        run_id=run_id,
        incident=incident,
        steps=steps,
        proposal=proposal,
        tests_passed=tests_passed,
        test_output=test_output,
        pr_url=pr_url,
        memory_hit=memory_hit,
    )
    RUN_STORE[run_id] = result
    return result


@app.post("/triage/stream")
def stream_triage(incident: IncidentInput):
    """Streams each LangGraph agent step in real time via Server-Sent Events (SSE)."""
    run_id = str(uuid.uuid4())[:8]

    def event_generator():
        state = {
            "repo_path": incident.repo_path,
            "error_log": incident.error_log,
            "candidate_files": [],
            "file_contents": {},
            "attempt": 0,
            "max_retries": 2,
            "proposal": None,
            "tests_passed": False,
            "test_output": "",
            "steps": [],
            "memory_hit": False,
            "past_incidents": [],
        }

        try:
            for update in triage_graph.stream(state, stream_mode="updates"):
                for _node_name, node_output in update.items():
                    if not isinstance(node_output, dict):
                        continue
                    state.update(node_output)
                    node_steps = node_output.get("steps") or []
                    if node_steps:
                        latest_step = node_steps[-1]
                        yield f"data: {json.dumps({'type': 'step', 'step': latest_step.model_dump()})}\n\n"

            steps = list(state.get("steps", []))
            proposal = state.get("proposal")
            tests_passed = bool(state.get("tests_passed", False))
            test_output = state.get("test_output", "")
            memory_hit = bool(state.get("memory_hit", False))
            pr_url = None

            if incident.auto_open_pr and tests_passed and proposal:
                try:
                    pr_url = create_fix_pr(
                        proposal=proposal,
                        base_branch=incident.branch_name,
                        test_summary=test_output,
                    )
                    pr_step = AgentStep(
                        step_name="open_pr",
                        status="passed",
                        summary="Opened verified pull request on GitHub.",
                        details=pr_url,
                    )
                except Exception as exc:
                    logger.exception("Auto PR creation failed")
                    pr_step = AgentStep(
                        step_name="open_pr",
                        status="failed",
                        summary="Patch verified, but opening the pull request failed.",
                        details=str(exc)[:1000],
                    )
                steps.append(pr_step)
                yield f"data: {json.dumps({'type': 'step', 'step': pr_step.model_dump()})}\n\n"

            result = TriageRunResult(
                run_id=run_id,
                incident=incident,
                steps=steps,
                proposal=proposal,
                tests_passed=tests_passed,
                test_output=test_output,
                pr_url=pr_url,
                memory_hit=memory_hit,
            )
            RUN_STORE[run_id] = result
            yield f"data: {json.dumps({'type': 'final', 'result': result.model_dump()})}\n\n"

        except LLMUnavailableError as exc:
            yield f"data: {json.dumps({'type': 'error', 'status': 503, 'message': str(exc)})}\n\n"
        except Exception as exc:
            logger.exception("Streaming triage failed")
            yield f"data: {json.dumps({'type': 'error', 'status': 500, 'message': str(exc)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/runs/{run_id}/approve-pr", response_model=TriageRunResult)
def approve_and_open_pr(run_id: str):
    """Human-in-the-loop gate: opens a PR only after a developer reviews the diff."""
    result = RUN_STORE.get(run_id)
    if not result:
        raise HTTPException(status_code=404, detail="Run ID not found")
    if not result.proposal or not result.tests_passed:
        raise HTTPException(status_code=400, detail="Cannot open PR for unverified patch")
    if result.pr_url:
        return result

    try:
        pr_url = create_fix_pr(
            proposal=result.proposal,
            base_branch=result.incident.branch_name,
            test_summary=result.test_output,
        )
    except Exception as exc:
        logger.exception("PR creation failed")
        raise HTTPException(status_code=502, detail=f"GitHub PR creation failed: {exc}") from exc

    result.pr_url = pr_url
    result.steps.append(
        AgentStep(
            step_name="open_pr",
            status="passed",
            summary="Human approved patch; opened pull request.",
            details=pr_url,
        )
    )
    return result