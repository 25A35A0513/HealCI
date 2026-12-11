import html
import json
import os
import time
import requests
import streamlit as st

API_BASE = os.getenv("API_BASE", "http://localhost:8000")
TRIAGE_TIMEOUT_SEC = int(os.getenv("TRIAGE_TIMEOUT_SEC", "300"))

PRESET_INCIDENTS = {
    "Bug 3 · AttributeError (Cross-File Schema Mismatch)": {
        "repo_path": "./demo_repo",
        "branch": "main",
        "severity": "HIGH",
        "error_log": """============================= test session starts ==============================
demo_repo/tests/test_billing.py::test_calculate_invoice_total_valid_order FAILED

=================================== FAILURES ===================================
___________________ test_calculate_invoice_total_valid_order ___________________
demo_repo/tests/test_billing.py:25: in test_calculate_invoice_total_valid_order
    assert calculate_invoice_total(order) == 123.75
demo_repo/billing.py:23: in calculate_invoice_total
    subtotal = sum(item.price * item.quantity for item in order.items)
E   AttributeError: 'OrderItem' object has no attribute 'price'""",
    },
    "Bug 1 · ZeroDivisionError (Empty Cart Edge Case)": {
        "repo_path": "./demo_repo",
        "branch": "main",
        "severity": "MEDIUM",
        "error_log": """============================= test session starts ==============================
collected 3 items

demo_repo/tests/test_billing.py::test_average_item_price_empty_order FAILED

=================================== FAILURES ===================================
_____________________ test_average_item_price_empty_order ______________________
demo_repo/tests/test_billing.py:10: in test_average_item_price_empty_order
    assert calculate_average_item_price(empty_order) == 0.0
demo_repo/billing.py:12: in calculate_average_item_price
    return round(total_cost / total_qty, 2)
E   ZeroDivisionError: division by zero""",
    },
    "Bug 2 · KeyError (Unhandled Discount Code)": {
        "repo_path": "./demo_repo",
        "branch": "main",
        "severity": "MEDIUM",
        "error_log": """============================= test session starts ==============================
demo_repo/tests/test_billing.py::test_apply_unknown_discount_code FAILED

=================================== FAILURES ===================================
_______________________ test_apply_unknown_discount_code _______________________
demo_repo/tests/test_billing.py:13: in test_apply_unknown_discount_code
    assert apply_discount(100.0, "EXPIRED99") == 100.0
demo_repo/billing.py:18: in apply_discount
    rate = DISCOUNT_TABLE[discount_code.upper()]
E   KeyError: 'EXPIRED99'""",
    },
}

PIPELINE_STAGES = [
    ("parse_log", "Parse Log"),
    ("locate_code", "Locate Code"),
    ("check_memory", "Memory"),
    ("generate_patch", "AI Patch"),
    ("verify_test", "Sandbox CI"),
    ("open_pr", "Pull Request"),
]


def extract_detail(resp: requests.Response) -> str:
    try:
        detail = resp.json().get("detail", resp.text)
    except ValueError:
        detail = resp.text
    return str(detail)


def check_backend_health() -> bool:
    try:
        r = requests.get(f"{API_BASE}/health", timeout=2)
        return r.ok
    except Exception:
        return False


def fetch_memory_items() -> list:
    try:
        r = requests.get(f"{API_BASE}/memory", timeout=3)
        return r.json().get("incidents", []) if r.ok else []
    except Exception:
        return []


def render_pipeline_stepper(statuses: dict) -> str:
    nodes_html = []
    for idx, (key, label) in enumerate(PIPELINE_STAGES):
        state = statuses.get(key, "pending")
        if state == "passed":
            dot, cls = "✓", "stage-passed"
        elif state == "memory":
            dot, cls = "⚡", "stage-memory"
        elif state == "skipped":
            dot, cls = "–", "stage-skipped"
        elif state == "failed":
            dot, cls = "✕", "stage-failed"
        elif state == "running":
            dot, cls = "●", "stage-running"
        else:
            dot, cls = str(idx + 1), "stage-pending"

        nodes_html.append(
            f'<div class="stage-node {cls}">'
            f'  <span class="stage-dot">{dot}</span>'
            f'  <span class="stage-label">{html.escape(label)}</span>'
            f"</div>"
        )
        if idx < len(PIPELINE_STAGES) - 1:
            nodes_html.append('<div class="stage-connector"></div>')

    return f'<div class="pipeline-bar">{"".join(nodes_html)}</div>'


def render_github_diff(diff_text: str, filename: str) -> str:
    if not diff_text.strip():
        return '<div class="empty-card">No diff generated.</div>'

    lines_html = []
    for raw in diff_text.splitlines():
        esc = html.escape(raw) or " "
        if raw.startswith("+++") or raw.startswith("---"):
            cls = "diff-meta"
        elif raw.startswith("@@"):
            cls = "diff-hunk"
        elif raw.startswith("+"):
            cls = "diff-add"
        elif raw.startswith("-"):
            cls = "diff-del"
        else:
            cls = "diff-ctx"
        lines_html.append(f'<div class="diff-line {cls}">{esc}</div>')

    return (
        f'<div class="diff-shell">'
        f'  <div class="diff-header">'
        f'    <span class="diff-file">{html.escape(filename)}</span>'
        f'    <span class="diff-badge">Unified Diff</span>'
        f"  </div>"
        f'  <div class="diff-body">{"".join(lines_html)}</div>'
        f"</div>"
    )


def inject_product_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

        :root {
            --bg-app: #0B0F17;
            --bg-surface: #111827;
            --bg-elevated: #161F30;
            --border-subtle: #1F2937;
            --border-strong: #334155;
            --text-primary: #F8FAFC;
            --text-muted: #94A3B8;
            --accent: ;
            --accent-hover: #4F46E5;
            --green: #10B981;
            --red: #EF4444;
            --amber: #F59E0B;
        }

        /* Hide default Streamlit chrome */
        #MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
        .stApp {
            background-color: var(--bg-app);
            color: var(--text-primary);
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        }
        .block-container {
            padding-top: 1.25rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1360px !important;
        }

        /* Top App Bar */
        .topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.85rem 1.25rem;
            background: var(--bg-surface);
            border: 1px solid var(--border-subtle);
            border-radius: 12px;
            margin-bottom: 1.1rem;
        }
        .brand-group { display: flex; align-items: center; gap: 0.75rem; }
        .brand-logo {
            width: 34px; height: 34px; border-radius: 8px;
            background: linear-gradient(135deg, #6366F1 0%, #3B82F6 100%);
            display: flex; align-items: center; justify-content: center;
            font-weight: 700; font-size: 0.95rem; color: #fff;
            letter-spacing: -0.02em;
        }
        .brand-title { font-size: 1.05rem; font-weight: 700; color: var(--text-primary); line-height: 1.15; }
        .brand-sub { font-size: 0.78rem; color: var(--text-muted); }
        .topbar-right { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }
        .pill {
            display: inline-flex; align-items: center; gap: 0.4rem;
            padding: 0.28rem 0.7rem; border-radius: 999px;
            font-size: 0.76rem; font-weight: 500;
            background: var(--bg-elevated); border: 1px solid var(--border-subtle);
            color: var(--text-muted);
        }
        .pill-online { color: #34D399; border-color: rgba(16,185,129,0.35); background: rgba(16,185,129,0.08); }
        .pill-offline { color: #F87171; border-color: rgba(239,68,68,0.35); background: rgba(239,68,68,0.08); }
        .pill-mem { color: #FBBF24; border-color: rgba(245,158,11,0.35); background: rgba(245,158,11,0.08); }

        /* Horizontal Pipeline Stepper */
        .pipeline-bar {
            display: flex; align-items: center; justify-content: space-between;
            background: var(--bg-surface); border: 1px solid var(--border-subtle);
            border-radius: 12px; padding: 0.85rem 1.25rem; margin: 0.75rem 0 1.15rem 0;
            overflow-x: auto; gap: 0.35rem;
        }
        .stage-node { display: flex; align-items: center; gap: 0.5rem; white-space: nowrap; }
        .stage-dot {
            width: 24px; height: 24px; border-radius: 999px;
            display: inline-flex; align-items: center; justify-content: center;
            font-size: 0.72rem; font-weight: 700;
        }
        .stage-label { font-size: 0.82rem; font-weight: 500; }
        .stage-connector { flex: 1; height: 1px; min-width: 22px; background: var(--border-strong); }

        .stage-pending .stage-dot { background: #1E293B; color: #64748B; border: 1px solid #334155; }
        .stage-pending .stage-label { color: #64748B; }
        .stage-running .stage-dot { background: rgba(99,102,241,0.2); color: #818CF8; border: 1px solid #6366F1; }
        .stage-running .stage-label { color: #E0E7FF; }
        .stage-passed .stage-dot { background: rgba(16,185,129,0.18); color: #34D399; border: 1px solid #10B981; }
        .stage-passed .stage-label { color: #E2E8F0; }
        .stage-memory .stage-dot { background: rgba(245,158,11,0.18); color: #FBBF24; border: 1px solid #F59E0B; }
        .stage-memory .stage-label { color: #FDE68A; }
        .stage-skipped .stage-dot { background: #1E293B; color: #94A3B8; border: 1px dashed #475569; }
        .stage-skipped .stage-label { color: #94A3B8; }
        .stage-failed .stage-dot { background: rgba(239,68,68,0.18); color: #F87171; border: 1px solid #EF4444; }
        .stage-failed .stage-label { color: #FCA5A5; }

        /* KPI Cards */
        .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.85rem; margin-bottom: 1.15rem; }
        .kpi-card {
            background: var(--bg-surface); border: 1px solid var(--border-subtle);
            border-radius: 10px; padding: 0.9rem 1.05rem;
        }
        .kpi-label { font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-muted); margin-bottom: 0.35rem; }
        .kpi-value { font-size: 1.25rem; font-weight: 700; color: var(--text-primary); }
        .kpi-sub { font-size: 0.76rem; color: var(--text-muted); margin-top: 0.2rem; }
        .kpi-green { color: #34D399; }
        .kpi-red { color: #F87171; }
        .kpi-amber { color: #FBBF24; }

        /* Cards & Root Cause */
        .surface-card {
            background: var(--bg-surface); border: 1px solid var(--border-subtle);
            border-radius: 12px; padding: 1.05rem 1.2rem; margin-bottom: 0.9rem;
        }
        .card-eyebrow {
            font-size: 0.72rem; font-weight: 600; text-transform: uppercase;
            letter-spacing: 0.06em; color: #818CF8; margin-bottom: 0.4rem;
        }
        .card-body { font-size: 0.92rem; color: #E2E8F0; line-height: 1.55; }

        /* GitHub-style Diff Viewer */
        .diff-shell {
            background: #0D1117; border: 1px solid var(--border-strong);
            border-radius: 10px; overflow: hidden; margin-bottom: 1rem;
        }
        .diff-header {
            display: flex; justify-content: space-between; align-items: center;
            padding: 0.55rem 0.95rem; background: #161B22;
            border-bottom: 1px solid var(--border-subtle);
        }
        .diff-file { font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: #E2E8F0; font-weight: 500; }
        .diff-badge {
            font-size: 0.7rem; color: #94A3B8; background: #1E293B;
            padding: 0.15rem 0.5rem; border-radius: 6px;
        }
        .diff-body {
            font-family: 'JetBrains Mono', monospace; font-size: 0.8rem;
            line-height: 1.55; padding: 0.5rem 0; overflow-x: auto;
        }
        .diff-line { padding: 0.06rem 0.95rem; white-space: pre; }
        .diff-add { background: rgba(16, 185, 129, 0.14); color: #A7F3D0; }
        .diff-del { background: rgba(239, 68, 68, 0.15); color: #FECACA; }
        .diff-hunk { background: rgba(99, 102, 241, 0.14); color: #A5B4FC; }
        .diff-meta { color: #64748B; }
        .diff-ctx { color: #CBD5E1; }

        /* Memory Table Cards */
        .mem-row {
            display: flex; justify-content: space-between; align-items: flex-start;
            gap: 1rem; padding: 0.85rem 1rem;
            background: var(--bg-surface); border: 1px solid var(--border-subtle);
            border-radius: 10px; margin-bottom: 0.6rem;
        }
        .mem-title { font-family: 'JetBrains Mono', monospace; font-size: 0.84rem; color: #F8FAFC; font-weight: 600; }
        .mem-cause { font-size: 0.84rem; color: var(--text-muted); margin-top: 0.25rem; }
        .mem-badge {
            font-size: 0.74rem; font-weight: 600; color: #FBBF24;
            background: rgba(245,158,11,0.12); border: 1px solid rgba(245,158,11,0.3);
            padding: 0.2rem 0.6rem; border-radius: 999px; white-space: nowrap;
        }

        /* Streamlit native widget polish */
        div[data-testid="stTextArea"] textarea {
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.8rem !important;
            background-color: #0D1117 !important;
            color: #E2E8F0 !important;
            border: 1px solid #1F2937 !important;
            border-radius: 10px !important;
        }
        div.stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #6366F1 0%, #4F46E5 100%) !important;
            border: 1px solid rgba(255,255,255,0.12) !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            padding: 0.55rem 1rem !important;
        }
        div[data-testid="stTabs"] button {
            font-weight: 600 !important;
            color: #94A3B8 !important;
        }
        div[data-testid="stTabs"] button[aria-selected="true"] {
            color: #F8FAFC !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# --- Page Config & CSS ---
st.set_page_config(page_title="HealCI · Autonomous CI/CD Remediation", page_icon="⚡", layout="wide")
inject_product_css()

if "latest_run" not in st.session_state:
    st.session_state.latest_run = None
    st.session_state.elapsed_sec = 0.0
    st.session_state.step_statuses = {k: "pending" for k, _ in PIPELINE_STAGES}

api_online = check_backend_health()
memory_items = fetch_memory_items()

# --- Top Application Header ---
status_pill = (
    '<span class="pill pill-online">● API Connected</span>'
    if api_online
    else '<span class="pill pill-offline">● API Offline</span>'
)
st.markdown(
    f"""
    <div class="topbar">
      <div class="brand-group">
        <div class="brand-logo">HC</div>
        <div>
          <div class="brand-title">HealCI</div>
          <div class="brand-sub">Autonomous CI/CD Triage, Sandbox Verification &amp; PR Remediation</div>
        </div>
      </div>
      <div class="topbar-right">
        <span class="pill">repo: <b>demo_repo</b> · main</span>
        <span class="pill pill-mem">⚡ {len(memory_items)} Learned Fixes</span>
        {status_pill}
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Live Horizontal Pipeline Stepper ---
stepper_slot = st.empty()
stepper_slot.markdown(render_pipeline_stepper(st.session_state.step_statuses), unsafe_allow_html=True)

# --- Main Workspace Tabs ---
tab_triage, tab_logs, tab_memory = st.tabs(
    ["Triage & Patch Studio", "Sandbox Execution Logs", f"Incident Memory ({len(memory_items)})"]
)

with tab_triage:
    left_pane, right_pane = st.columns([1, 1.35], gap="large")

    with left_pane:
        st.markdown("##### Failure Trigger")
        selected_preset = st.selectbox(
            "Preset CI Failure",
            list(PRESET_INCIDENTS.keys()),
            label_visibility="collapsed",
        )
        preset = PRESET_INCIDENTS[selected_preset]

        c_repo, c_branch = st.columns([1.4, 1])
        repo_path = c_repo.text_input("Repository Path", value=preset["repo_path"])
        branch_name = c_branch.text_input("Base Branch", value=preset["branch"])
        auto_open_pr = st.toggle("Auto-open Pull Request (bypass approval gate)", value=False)

        error_log = st.text_area(
            "CI Stack Trace",
            value=preset["error_log"],
            height=230,
        )

        run_clicked = st.button("Run Autonomous Remediation", type="primary", use_container_width=True)

        if run_clicked:
            start = time.time()
            st.session_state.latest_run = None
            statuses = {k: "pending" for k, _ in PIPELINE_STAGES}
            statuses["parse_log"] = "running"
            stepper_slot.markdown(render_pipeline_stepper(statuses), unsafe_allow_html=True)

            live_log = st.empty()
            stream_lines = []

            try:
                with requests.post(
                    f"{API_BASE}/triage/stream",
                    json={
                        "repo_path": repo_path,
                        "error_log": error_log,
                        "branch_name": branch_name,
                        "auto_open_pr": auto_open_pr,
                    },
                    stream=True,
                    timeout=TRIAGE_TIMEOUT_SEC,
                ) as resp:
                    resp.raise_for_status()
                    for raw_line in resp.iter_lines(decode_unicode=True):
                        if not raw_line or not raw_line.startswith("data: "):
                            continue
                        event = json.loads(raw_line[len("data: "):])

                        if event["type"] == "step":
                            step = event["step"]
                            name = step["step_name"]
                            is_mem_hit = name == "check_memory" and "Instant memory hit" in step["summary"]
                            statuses[name] = "memory" if is_mem_hit else step["status"]
                            if is_mem_hit:
                                statuses["generate_patch"] = "skipped"
                                statuses["verify_test"] = "running"
                            else:
                                # Highlight next stage as running
                                stage_keys = [k for k, _ in PIPELINE_STAGES]
                                if name in stage_keys:
                                    nxt = stage_keys.index(name) + 1
                                    if nxt < len(stage_keys) and statuses[stage_keys[nxt]] == "pending":
                                        statuses[stage_keys[nxt]] = "running"

                            stepper_slot.markdown(render_pipeline_stepper(statuses), unsafe_allow_html=True)
                            stream_lines.append(f"[{name}] {step['summary']}")
                            live_log.code("\n".join(stream_lines), language="text")

                        elif event["type"] == "final":
                            result = event["result"]
                            st.session_state.latest_run = result
                            st.session_state.elapsed_sec = round(time.time() - start, 2)
                            if not result.get("pr_url") and statuses.get("open_pr") == "running":
                                statuses["open_pr"] = "pending"
                            st.session_state.step_statuses = statuses
                            stepper_slot.markdown(render_pipeline_stepper(statuses), unsafe_allow_html=True)
                            live_log.empty()
                            st.rerun()

                        elif event["type"] == "error":
                            if event.get("status") == 503:
                                st.warning(f"Model temporarily overloaded. Retry shortly.\n\n{event['message']}")
                            else:
                                st.error(f"Backend error ({event.get('status', 500)}): {event['message']}")

            except requests.HTTPError as exc:
                detail = extract_detail(exc.response)
                if exc.response.status_code == 503:
                    st.warning(f"AI model temporarily overloaded.\n\n{detail}")
                else:
                    st.error(f"Backend returned {exc.response.status_code}: {detail}")
            except requests.Timeout:
                st.error(f"Backend timed out after {TRIAGE_TIMEOUT_SEC}s.")
            except requests.ConnectionError:
                st.error(f"Cannot connect to {API_BASE}. Make sure uvicorn is running.")
            except requests.RequestException as exc:
                st.error(f"Request failed: {exc}")

    with right_pane:
        run = st.session_state.latest_run
        if not run:
            st.markdown(
                """
                <div class="surface-card" style="text-align:center; padding: 3.2rem 1.5rem;">
                  <div class="card-eyebrow">Ready to Diagnose</div>
                  <div class="card-body" style="color:#94A3B8;">
                    Select a CI failure scenario on the left and click <b>Run Autonomous Remediation</b>
                    to stream live triage, sandbox verification, and patch review.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            proposal = run.get("proposal") or {}
            tests_passed = run.get("tests_passed", False)
            mem_hit = run.get("memory_hit", False)
            conf_pct = int(proposal.get("confidence", 0) * 100)

            verdict_cls = "kpi-green" if tests_passed else "kpi-red"
            verdict_txt = "PASSED" if tests_passed else "FAILED"
            source_cls = "kpi-amber" if mem_hit else ""
            source_txt = "Memory (0 LLM)" if mem_hit else "Gemini AI"

            st.markdown(
                f"""
                <div class="kpi-grid">
                  <div class="kpi-card">
                    <div class="kpi-label">Sandbox CI</div>
                    <div class="kpi-value {verdict_cls}">{verdict_txt}</div>
                    <div class="kpi-sub">Isolated pytest</div>
                  </div>
                  <div class="kpi-card">
                    <div class="kpi-label">Remediation Time</div>
                    <div class="kpi-value">{st.session_state.elapsed_sec}s</div>
                    <div class="kpi-sub">vs ~25m manual</div>
                  </div>
                  <div class="kpi-card">
                    <div class="kpi-label">Resolution Source</div>
                    <div class="kpi-value {source_cls}" style="font-size:1.02rem;">{source_txt}</div>
                    <div class="kpi-sub">Confidence {conf_pct}%</div>
                  </div>
                  <div class="kpi-card">
                    <div class="kpi-label">Target File</div>
                    <div class="kpi-value" style="font-size:1rem; font-family:'JetBrains Mono',monospace;">
                      {html.escape(proposal.get("target_file", "N/A"))}
                    </div>
                    <div class="kpi-sub">Run #{html.escape(run.get("run_id", ""))}</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if proposal:
                st.markdown(
                    f"""
                    <div class="surface-card">
                      <div class="card-eyebrow">Root-Cause Analysis</div>
                      <div class="card-body">{html.escape(proposal.get("root_cause", ""))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.markdown(
                    render_github_diff(
                        proposal.get("unified_diff", ""),
                        proposal.get("target_file", "patch.py"),
                    ),
                    unsafe_allow_html=True,
                )

            if run.get("pr_url"):
                st.success(f"Pull Request opened: [{run['pr_url']}]({run['pr_url']})")
            elif tests_passed:
                if st.button("Approve Verified Patch & Open Pull Request", type="primary", use_container_width=True):
                    with st.spinner("Creating branch and opening Pull Request..."):
                        try:
                            pr_resp = requests.post(f"{API_BASE}/runs/{run['run_id']}/approve-pr", timeout=60)
                            pr_resp.raise_for_status()
                            st.session_state.latest_run = pr_resp.json()
                            st.session_state.step_statuses["open_pr"] = "passed"
                            st.rerun()
                        except requests.HTTPError as exc:
                            st.error(f"PR creation failed ({exc.response.status_code}): {extract_detail(exc.response)}")
                        except requests.RequestException as exc:
                            st.error(f"Could not reach backend: {exc}")

with tab_logs:
    run = st.session_state.latest_run
    if not run:
        st.caption("Run a remediation first to inspect step-by-step trace details and full pytest output.")
    else:
        st.markdown("##### Step-by-Step Agent Trace")
        for step in run.get("steps", []):
            badge = "PASS" if step["status"] == "passed" else "FAIL"
            with st.expander(f"[{badge}] {step['step_name']} — {step['summary']}", expanded=False):
                if step.get("details"):
                    st.code(step["details"], language="text")

        st.markdown("##### Isolated Sandbox `pytest` Output")
        st.code(run.get("test_output", "No test output captured."), language="text")

with tab_memory:
    head_l, head_r = st.columns([4, 1])
    head_l.markdown("##### Learned Incident Memory")
    if memory_items and head_r.button("Clear Memory", use_container_width=True):
        requests.delete(f"{API_BASE}/memory", timeout=5)
        st.rerun()

    if not memory_items:
        st.markdown(
            """
            <div class="surface-card" style="text-align:center; padding: 2.2rem;">
              <div class="card-body" style="color:#94A3B8;">
                No verified fixes stored yet. Once a patch passes sandbox verification, it is saved here
                for sub-second reuse on repeat failures.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        for item in memory_items:
            st.markdown(
                f"""
                <div class="mem-row">
                  <div>
                    <div class="mem-title">{html.escape(item['error_signature'])}</div>
                    <div class="mem-cause">
                      <b>{html.escape(item['target_file'])}</b> · {html.escape(item['root_cause'])}
                    </div>
                  </div>
                  <div class="mem-badge">Reused {item['times_reused']}×</div>
                </div>
                """,
                unsafe_allow_html=True,
            )