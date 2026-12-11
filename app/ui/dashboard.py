import html
import json
import os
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
demo_repo/billing.py:31: in apply_discount
    rate = DISCOUNT_RATES[code]
E   KeyError: 'EXPIRED99'""",
    },
}

st.set_page_config(
    page_title="HealCI · Autonomous CI/CD Remediation",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# Startup-Grade Design System (#0B0F17 / #131A26 / #F1F5F9 / #8B5CF6 / #06B6D4)
# ---------------------------------------------------------------------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
    --bg: #0B0F17;
    --surface: #131A26;
    --surface-hover: #182131;
    --surface-soft: rgba(19, 26, 38, 0.72);
    --border: rgba(148, 163, 184, 0.14);
    --border-strong: rgba(139, 92, 246, 0.35);
    --text: #F1F5F9;
    --text-secondary: #CBD5E1;
    --muted: #F1F5F9;
    --violet: #8B5CF6;
    --violet-glow: rgba(139, 92, 246, 0.18);
    --cyan: #06B6D4;
    --cyan-glow: rgba(6, 182, 212, 0.16);
    --emerald: #10B981;
    --amber: #F59E0B;
    --rose: #F43F5E;
}

/* Base App Shell */
html, body, [class*="css"], .stApp {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    background-color: var(--bg) !important;
    color: var(--text) !important;
}

.stApp {
    background-image:
        radial-gradient(900px 420px at 12% -6%, rgba(139, 92, 246, 0.14), transparent 60%),
        radial-gradient(750px 380px at 88% -4%, rgba(6, 182, 212, 0.12), transparent 60%);
    background-attachment: fixed;
}

/* Hide Streamlit Chrome */
#MainMenu, footer, header[data-testid="stHeader"] {
    visibility: hidden;
    height: 0;
}

.block-container {
    max-width: 1380px !important;
    padding-top: 1.4rem !important;
    padding-bottom: 3rem !important;
}

/* Global Text Contrast Fixes */
p, span, label, div[data-testid="stMarkdownContainer"] p,
div[data-testid="stWidgetLabel"] label,
div[data-testid="stWidgetLabel"] p,
div[data-testid="stRadio"] label,
div[data-testid="stRadio"] label p,
div[data-testid="stCheckbox"] label,
div[data-testid="stCheckbox"] label p,
div[data-testid="stCaptionContainer"] p {
    color: var(--text) !important;
}

/* Inputs, Textareas, Selectboxes */
.stTextInput input,
.stTextArea textarea,
div[data-baseweb="input"] input,
div[data-baseweb="textarea"] textarea,
div[data-baseweb="select"] > div {
    background-color: #0E1420 !important;
    color: var(--text) !important;
    -webkit-text-fill-color: var(--text) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.85rem !important;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
}

.stTextInput input:focus,
.stTextArea textarea:focus,
div[data-baseweb="select"] > div:focus-within {
    border-color: var(--violet) !important;
    box-shadow: 0 0 0 3px rgba(139, 92, 246, 0.2) !important;
}

.stTextInput input::placeholder,
.stTextArea textarea::placeholder {
    color: var(--muted) !important;
    -webkit-text-fill-color: var(--muted) !important;
}

div[data-baseweb="select"] span,
div[data-baseweb="select"] svg {
    color: var(--text) !important;
    fill: var(--text) !important;
}

/* Dropdown Popover Menu */
ul[data-baseweb="menu"] {
    background-color: var(--surface) !important;
    border: 1px solid var(--border) !important;
}
ul[data-baseweb="menu"] li {
    color: var(--text) !important;
}
ul[data-baseweb="menu"] li:hover {
    background-color: var(--surface-hover) !important;
}

/* Buttons */
.stButton > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 0.88rem !important;
    padding: 0.58rem 1.15rem !important;
    border: 1px solid var(--border) !important;
    background-color: var(--surface) !important;
    color: var(--text) !important;
    transition: all 0.2s ease !important;
}
.stButton > button:hover {
    border-color: var(--cyan) !important;
    background-color: var(--surface-hover) !important;
    transform: translateY(-1px);
}
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #8B5CF6 0%, #06B6D4 100%) !important;
    border: none !important;
    color: #FFFFFF !important;
    box-shadow: 0 8px 24px -6px rgba(139, 92, 246, 0.5) !important;
}
.stButton > button[kind="primary"]:hover {
    filter: brightness(1.08);
    box-shadow: 0 12px 28px -6px rgba(6, 182, 212, 0.45) !important;
}

/* Tabs — High Contrast Override */
div[data-testid="stTabs"] {
    margin-top: 0.5rem;
}
div[data-testid="stTabs"] [role="tablist"] {
    gap: 0.45rem;
    border-bottom: 1px solid var(--border) !important;
    padding-bottom: 0.35rem;
}
button[role="tab"],
button[data-baseweb="tab"],
div[data-testid="stTabs"] button {
    background-color: transparent !important;
    border-radius: 8px !important;
    padding: 0.45rem 0.95rem !important;
    border: 1px solid transparent !important;
    opacity: 1 !important;
}
button[role="tab"] *,
button[data-baseweb="tab"] *,
div[data-testid="stTabs"] button * {
    color: var(--muted) !important;
    font-weight: 500 !important;
    font-size: 0.9rem !important;
}
button[role="tab"]:hover *,
button[data-baseweb="tab"]:hover * {
    color: var(--text) !important;
}
button[role="tab"][aria-selected="true"],
button[data-baseweb="tab"][aria-selected="true"] {
    background: linear-gradient(135deg, rgba(139, 92, 246, 0.16), rgba(6, 182, 212, 0.12)) !important;
    border: 1px solid rgba(139, 92, 246, 0.4) !important;
}
button[role="tab"][aria-selected="true"] *,
button[data-baseweb="tab"][aria-selected="true"] * {
    color: var(--text) !important;
    font-weight: 600 !important;
}
div[data-baseweb="tab-highlight"] {
    display: none !important;
}

/* Expanders */
div[data-testid="stExpander"] {
    background-color: var(--surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 12px !important;
}
div[data-testid="stExpander"] summary,
div[data-testid="stExpander"] summary * {
    color: var(--text) !important;
}

/* Top Navbar */
.nav-shell {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.9rem 1.25rem;
    background: rgba(19, 26, 38, 0.82);
    backdrop-filter: blur(14px);
    border: 1px solid var(--border);
    border-radius: 16px;
    margin-bottom: 1.25rem;
    box-shadow: 0 12px 32px -16px rgba(0, 0, 0, 0.65);
}
.brand-wrap {
    display: flex;
    align-items: center;
    gap: 0.85rem;
}
.brand-logo {
    width: 40px;
    height: 40px;
    border-radius: 11px;
    background: linear-gradient(135deg, #8B5CF6 0%, #06B6D4 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 0.95rem;
    color: #FFFFFF;
    letter-spacing: -0.02em;
    box-shadow: 0 6px 18px rgba(139, 92, 246, 0.35);
}
.brand-title {
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--text);
    letter-spacing: -0.02em;
    line-height: 1.2;
}
.brand-sub {
    font-size: 0.78rem;
    color: var(--muted);
}
.nav-pills {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
}
.pill {
    display: inline-flex;
    align-items: center;
    gap: 0.42rem;
    padding: 0.36rem 0.75rem;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    background: #0E1420;
    border: 1px solid var(--border);
    color: var(--text-secondary);
}
.pill-cyan {
    border-color: rgba(6, 182, 212, 0.35);
    background: rgba(6, 182, 212, 0.1);
    color: #67E8F9;
}
.pill-violet {
    border-color: rgba(139, 92, 246, 0.35);
    background: rgba(139, 92, 246, 0.12);
    color: #DDD6FE;
}
.pill-ok {
    border-color: rgba(16, 185, 129, 0.35);
    background: rgba(16, 185, 129, 0.1);
    color: #6EE7B7;
}
.pill-err {
    border-color: rgba(244, 63, 94, 0.35);
    background: rgba(244, 63, 94, 0.12);
    color: #FDA4AF;
}
.dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    display: inline-block;
}
.dot-ok { background: #10B981; box-shadow: 0 0 8px #10B981; }
.dot-err { background: #F43F5E; box-shadow: 0 0 8px #F43F5E; }

/* Pipeline Stepper */
.stepper-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1rem 1.25rem;
    margin-bottom: 1.25rem;
}
.stepper-row {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 0.6rem;
}
.step-item {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.55rem 0.7rem;
    border-radius: 11px;
    background: #0E1420;
    border: 1px solid var(--border);
}
.step-item.running {
    border-color: rgba(6, 182, 212, 0.55);
    background: rgba(6, 182, 212, 0.08);
    box-shadow: 0 0 18px -6px rgba(6, 182, 212, 0.45);
}
.step-item.passed {
    border-color: rgba(16, 185, 129, 0.4);
    background: rgba(16, 185, 129, 0.07);
}
.step-item.failed {
    border-color: rgba(244, 63, 94, 0.45);
    background: rgba(244, 63, 94, 0.08);
}
.step-badge {
    width: 24px;
    height: 24px;
    border-radius: 7px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 0.74rem;
    font-weight: 700;
    flex-shrink: 0;
    background: rgba(148, 163, 184, 0.14);
    color: var(--muted);
}
.step-item.running .step-badge { background: var(--cyan); color: #06121A; }
.step-item.passed .step-badge { background: var(--emerald); color: #052016; }
.step-item.failed .step-badge { background: var(--rose); color: #FFFFFF; }
.step-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

/* Section Cards */
.panel-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 1.15rem 1.25rem;
    margin-bottom: 1rem;
}
.panel-kicker {
    font-size: 0.7rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--cyan);
    margin-bottom: 0.25rem;
}
.panel-title {
    font-size: 1.02rem;
    font-weight: 700;
    color: var(--text);
    margin-bottom: 0.35rem;
}
.panel-desc {
    font-size: 0.84rem;
    color: var(--muted);
    line-height: 1.5;
}

/* Trace Feed */
.trace-row {
    display: flex;
    align-items: flex-start;
    gap: 0.7rem;
    padding: 0.62rem 0.8rem;
    border-radius: 10px;
    background: #0E1420;
    border: 1px solid var(--border);
    margin-bottom: 0.45rem;
    font-size: 0.83rem;
}
.trace-tag {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.72rem;
    font-weight: 600;
    padding: 0.15rem 0.48rem;
    border-radius: 6px;
    background: rgba(139, 92, 246, 0.16);
    color: #DDD6FE;
    flex-shrink: 0;
}
.trace-msg { color: var(--text-secondary); line-height: 1.45; }

/* Metrics Strip */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.75rem;
    margin-bottom: 1rem;
}
.kpi-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.85rem 1rem;
}
.kpi-label {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
}
.kpi-val {
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--text);
    margin-top: 0.2rem;
    font-family: 'JetBrains Mono', monospace;
}

/* Diff Viewer */
.diff-box {
    background: #090D14;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.85rem 1rem;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    line-height: 1.55;
    overflow-x: auto;
}
.diff-line { white-space: pre; padding: 1px 6px; border-radius: 4px; }
.diff-add { background: rgba(16, 185, 129, 0.14); color: #6EE7B7; }
.diff-del { background: rgba(244, 63, 94, 0.14); color: #FDA4AF; }
.diff-hunk { color: #67E8F9; font-weight: 600; margin-top: 4px; }
.diff-ctx { color: #94A3B8; }

@media (max-width: 1024px) {
    .stepper-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .kpi-grid { grid-template-columns: 1fr; }
}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
PIPELINE_STAGES = [
    ("clone_repo", "Clone Repo"),
    ("parse_log", "Parse Log"),
    ("locate_code", "Locate Code"),
    ("check_memory", "Memory"),
    ("generate_patch", "AI Patch"),
    ("verify_test", "Sandbox CI"),
    ("open_pr", "Pull Request"),
]


def fetch_health() -> bool:
    try:
        r = requests.get(f"{API_BASE}/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def fetch_memory() -> list:
    try:
        r = requests.get(f"{API_BASE}/memory", timeout=4)
        if r.status_code == 200:
            return r.json().get("incidents", [])
    except Exception:
        pass
    return []


def render_stepper(step_statuses: dict) -> str:
    items_html = []
    for idx, (key, label) in enumerate(PIPELINE_STAGES, start=1):
        status = step_statuses.get(key, "pending")
        icon = str(idx)
        if status == "passed":
            icon = "✓"
        elif status == "failed":
            icon = "✕"
        elif status == "running":
            icon = "●"
        items_html.append(
            f'<div class="step-item {status}">'
            f'<div class="step-badge">{icon}</div>'
            f'<div class="step-label">{html.escape(label)}</div>'
            f"</div>"
        )
    return f'<div class="stepper-card"><div class="stepper-row">{"".join(items_html)}</div></div>'


def render_diff_html(diff_text: str) -> str:
    if not diff_text.strip():
        return '<div class="diff-box"><span class="diff-ctx">No diff generated.</span></div>'
    lines = []
    for raw in diff_text.splitlines():
        esc = html.escape(raw)
        if raw.startswith("+") and not raw.startswith("+++"):
            cls = "diff-add"
        elif raw.startswith("-") and not raw.startswith("---"):
            cls = "diff-del"
        elif raw.startswith("@@") or raw.startswith("+++") or raw.startswith("---"):
            cls = "diff-hunk"
        else:
            cls = "diff-ctx"
        lines.append(f'<div class="diff-line {cls}">{esc or " "}</div>')
    return f'<div class="diff-box">{"".join(lines)}</div>'


def render_trace_html(steps: list) -> str:
    if not steps:
        return (
            '<div class="panel-card">'
            '<div class="panel-kicker">Execution Stream</div>'
            '<div class="panel-title">Waiting for incident trigger</div>'
            '<div class="panel-desc">Select a preset or paste a live GitHub repository URL on the left, then launch autonomous triage.</div>'
            "</div>"
        )
    rows = []
    for s in steps:
        name = html.escape(str(s.get("step_name", "step")))
        summary = html.escape(str(s.get("summary", "")))
        rows.append(
            f'<div class="trace-row">'
            f'<span class="trace-tag">{name}</span>'
            f'<span class="trace-msg">{summary}</span>'
            f"</div>"
        )
    return "".join(rows)


# ---------------------------------------------------------------------------
# Session State
# ---------------------------------------------------------------------------
if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "live_steps" not in st.session_state:
    st.session_state.live_steps = []
if "step_statuses" not in st.session_state:
    st.session_state.step_statuses = {}

api_ok = fetch_health()
memory_items = fetch_memory()

# ---------------------------------------------------------------------------
# Top Bar
# ---------------------------------------------------------------------------
active_repo_label = "demo_repo · main"
if st.session_state.last_result:
    inc = st.session_state.last_result.get("incident", {})
    if inc.get("github_repo_url"):
        active_repo_label = inc["github_repo_url"].replace("https://github.com/", "")
    else:
        active_repo_label = f"{inc.get('repo_path', './demo_repo')} · {inc.get('branch_name', 'main')}"

api_pill = (
    '<span class="pill pill-ok"><span class="dot dot-ok"></span>API Connected</span>'
    if api_ok
    else '<span class="pill pill-err"><span class="dot dot-err"></span>API Offline</span>'
)

st.markdown(
    f"""
<div class="nav-shell">
    <div class="brand-wrap">
        <div class="brand-logo">HC</div>
        <div>
            <div class="brand-title">HealCI</div>
            <div class="brand-sub">Autonomous CI/CD Triage, Sandbox Verification &amp; PR Remediation</div>
        </div>
    </div>
    <div class="nav-pills">
        <span class="pill pill-cyan">repo: {html.escape(active_repo_label)}</span>
        <span class="pill pill-violet">⚡ {len(memory_items)} Learned Fixes</span>
        {api_pill}
    </div>
</div>
""",
    unsafe_allow_html=True,
)

# Pipeline Stepper Placeholder
stepper_placeholder = st.empty()
stepper_placeholder.markdown(render_stepper(st.session_state.step_statuses), unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Main Tabs
# ---------------------------------------------------------------------------
tab_studio, tab_logs, tab_memory = st.tabs(
    [
        "Triage & Patch Studio",
        "Sandbox Execution Logs",
        f"Incident Memory ({len(memory_items)})",
    ]
)

with tab_studio:
    col_left, col_right = st.columns([0.42, 0.58], gap="large")

    with col_left:
        st.markdown(
            """
            <div class="panel-card">
                <div class="panel-kicker">Source &amp; Trigger</div>
                <div class="panel-title">Configure CI Failure Input</div>
                <div class="panel-desc">Run against a live public GitHub repository or test locally with planted billing incidents.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        source_mode = st.radio(
            "Target Mode",
            ["Live GitHub Repo URL", "Local Demo Repo"],
            horizontal=True,
        )

        github_repo_url = None
        subdir = None
        repo_path = "./demo_repo"

        if source_mode == "Live GitHub Repo URL":
            github_repo_url = st.text_input(
                "GitHub Repository URL",
                value="https://github.com/25A35A0513/HealCI",
                placeholder="https://github.com/owner/repo",
            )
            c1, c2 = st.columns(2)
            with c1:
                branch_name = st.text_input("Base Branch", value="main")
            with c2:
                subdir = st.text_input("Subfolder (optional)", value="demo_repo", placeholder="e.g. demo_repo")

            error_log = st.text_area(
                "CI Stack Trace (leave blank to auto-run pytest live)",
                value="",
                height=190,
                placeholder="Leave blank to clone the repo and capture live pytest failures automatically, or paste a CI log...",
            )
        else:
            preset_name = st.selectbox("Failure Trigger", list(PRESET_INCIDENTS.keys()))
            preset = PRESET_INCIDENTS[preset_name]
            c1, c2 = st.columns(2)
            with c1:
                repo_path = st.text_input("Repository Path", value=preset["repo_path"])
            with c2:
                branch_name = st.text_input("Base Branch", value=preset["branch"])
            error_log = st.text_area("CI Stack Trace", value=preset["error_log"], height=210)

        auto_open_pr = st.checkbox("Auto-open Pull Request (bypass approval gate)", value=False)
        run_clicked = st.button("⚡ Run Autonomous Triage", type="primary", use_container_width=True)

    with col_right:
        trace_placeholder = st.empty()
        output_placeholder = st.empty()

        if run_clicked:
            st.session_state.live_steps = []
            st.session_state.step_statuses = {}
            st.session_state.last_result = None

            payload = {
                "repo_path": repo_path,
                "github_repo_url": github_repo_url.strip() if github_repo_url else None,
                "subdir": subdir.strip() if subdir else None,
                "error_log": error_log,
                "branch_name": branch_name.strip() or "main",
                "auto_open_pr": auto_open_pr,
            }

            trace_placeholder.info("⏳ Running autonomous triage (cloning repo / analyzing logs)...")

            try:
                with requests.post(
                    f"{API_BASE}/triage/stream",
                    json=payload,
                    stream=True,
                    timeout=TRIAGE_TIMEOUT_SEC,
                ) as resp:
                    if resp.status_code != 200:
                        st.error(f"Backend error ({resp.status_code}): {resp.text}")
                    else:
                        current_event = "message"
                        received_any = False
                        for raw_line in resp.iter_lines(chunk_size=1, decode_unicode=True):
                            if not raw_line:
                                continue
                            if raw_line.startswith("event:"):
                                current_event = raw_line.split(":", 1)[1].strip()
                                continue
                            if raw_line.startswith("data:"):
                                data_str = raw_line.split(":", 1)[1].strip()
                                try:
                                    data = json.loads(data_str)
                                except json.JSONDecodeError:
                                    continue

                                received_any = True
                                step_obj = data.get("step", data) if isinstance(data, dict) else {}
                                result_obj = data.get("result", data) if isinstance(data, dict) else {}

                                if current_event == "step" or "step_name" in step_obj:
                                    st.session_state.live_steps.append(step_obj)
                                    st.session_state.step_statuses[step_obj["step_name"]] = step_obj.get("status", "passed")
                                    stepper_placeholder.markdown(
                                        render_stepper(st.session_state.step_statuses),
                                        unsafe_allow_html=True,
                                    )
                                    trace_placeholder.markdown(
                                        render_trace_html(st.session_state.live_steps),
                                        unsafe_allow_html=True,
                                    )
                                elif current_event in ("result", "complete", "done") or "run_id" in result_obj:
                                    st.session_state.last_result = result_obj
                                elif current_event == "error" or "error" in data or "detail" in data:
                                    st.error(data.get("detail") or data.get("error") or data.get("message") or str(data))
                                else:
                                    st.warning(f"Unhandled event ({current_event}): {data}")

                        if not received_any:
                            st.warning("Stream closed with 0 events. Check the uvicorn terminal for errors.")
            except Exception as exc:
                st.error(f"Connection error: {exc}")

        # Render current trace & final result
        trace_placeholder.markdown(render_trace_html(st.session_state.live_steps), unsafe_allow_html=True)

        result = st.session_state.last_result
        if result:
            proposal = result.get("proposal")
            tests_passed = result.get("tests_passed", False)
            memory_hit = result.get("memory_hit", False)
            pr_url = result.get("pr_url")

            with output_placeholder.container():
                confidence_str = f"{int(proposal['confidence'] * 100)}%" if proposal else "—"
                verify_str = "PASSED" if tests_passed else "FAILED"
                source_str = "MEMORY HIT" if memory_hit else "GEMINI PATCH"

                st.markdown(
                    f"""
                    <div class="kpi-grid">
                        <div class="kpi-card">
                            <div class="kpi-label">Verification</div>
                            <div class="kpi-val">{verify_str}</div>
                        </div>
                        <div class="kpi-card">
                            <div class="kpi-label">Confidence</div>
                            <div class="kpi-val">{confidence_str}</div>
                        </div>
                        <div class="kpi-card">
                            <div class="kpi-label">Resolution Mode</div>
                            <div class="kpi-val">{source_str}</div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if proposal:
                    st.markdown(
                        f"""
                        <div class="panel-card">
                            <div class="panel-kicker">Root Cause · {html.escape(proposal.get('target_file', ''))}</div>
                            <div class="panel-title">Verified Patch Proposal</div>
                            <div class="panel-desc">{html.escape(proposal.get('root_cause', ''))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    st.markdown(render_diff_html(proposal.get("unified_diff", "")), unsafe_allow_html=True)

                    if pr_url:
                        st.success(f"Pull Request Opened: {pr_url}")
                    elif tests_passed:
                        st.write("")
                        if st.button("🚀 Approve & Open GitHub Pull Request", type="primary"):
                            try:
                                pr_resp = requests.post(
                                    f"{API_BASE}/runs/{result['run_id']}/approve-pr",
                                    timeout=30,
                                )
                                if pr_resp.status_code == 200:
                                    pr_data = pr_resp.json()
                                    st.session_state.last_result["pr_url"] = pr_data.get("pr_url")
                                    st.success(f"Pull Request Opened: {pr_data.get('pr_url')}")
                                else:
                                    st.error(f"PR Error ({pr_resp.status_code}): {pr_resp.text}")
                            except Exception as exc:
                                st.error(f"Failed to open PR: {exc}")

with tab_logs:
    result = st.session_state.last_result
    if result and result.get("test_output"):
        st.markdown(
            """
            <div class="panel-card">
                <div class="panel-kicker">Isolated Sandbox</div>
                <div class="panel-title">Pytest Verification Output</div>
                <div class="panel-desc">Executed inside an ephemeral temporary directory with strict path-traversal guards.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.code(result["test_output"], language="bash")
    else:
        st.info("Run a triage job to inspect isolated sandbox test output.")

with tab_memory:
    col_m1, col_m2 = st.columns([0.8, 0.2])
    with col_m1:
        st.markdown(
            """
            <div class="panel-card">
                <div class="panel-kicker">SQLite Incident Memory</div>
                <div class="panel-title">Learned Fixes &amp; Zero-LLM Replay Cache</div>
                <div class="panel-desc">Verified patches are indexed by error signature for instant sub-second replay on recurring CI failures.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_m2:
        if st.button("🗑 Clear Memory", use_container_width=True):
            try:
                requests.delete(f"{API_BASE}/memory", timeout=5)
                st.rerun()
            except Exception as exc:
                st.error(f"Failed to clear memory: {exc}")

    if not memory_items:
        st.info("No learned incidents stored yet. Run a successful triage to populate memory.")
    else:
        for item in memory_items:
            title = f"{item.get('error_type', 'Incident')} · {item.get('target_file', 'unknown')}"
            with st.expander(title):
                st.write(item.get("root_cause", ""))
                if item.get("unified_diff"):
                    st.markdown(render_diff_html(item["unified_diff"]), unsafe_allow_html=True)