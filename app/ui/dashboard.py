import html
import json
import os
import re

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
    page_title="HealCI · Triage a failing build",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Design system
# Paper #F3F5F4 · Surface #FFFFFF · Ink #15211D · Heal teal #0E7C66
# Running amber #B86E00 · Failed red #C43D2F
# Bricolage Grotesque for interface + headings, JetBrains Mono for code only.
# ---------------------------------------------------------------------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wdth,wght@12..96,75..100,300..800&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
    --paper: #F3F5F4;
    --surface: #FFFFFF;
    --sunk: #EBEFED;
    --ink: #15211D;
    --ink-2: #4E5E58;
    --ink-3: #7F8D87;
    --line: #DCE3E0;
    --line-2: #C8D2CE;
    --heal: #0E7C66;
    --heal-dark: #0A6553;
    --heal-tint: #E3F3EE;
    --warn: #B86E00;
    --warn-tint: #FBF0DC;
    --err: #C43D2F;
    --err-tint: #FBE9E6;
    --mono: 'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace;
}

/* ---------- Shell ---------- */
html, body, [class*="css"], .stApp {
    font-family: 'Bricolage Grotesque', -apple-system, 'Segoe UI', sans-serif !important;
    font-optical-sizing: auto;
    color: var(--ink) !important;
}
.stApp { background: var(--paper) !important; }
header[data-testid="stHeader"],
[data-testid="stToolbar"] {
    background: transparent !important;
    pointer-events: none !important;
    z-index: 999999 !important;
}
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"],
[data-testid="stExpandSidebarButton"],
header[data-testid="stHeader"] button[aria-label*="sidebar" i] {
    display: inline-flex !important;
    visibility: visible !important;
    pointer-events: auto !important;
    background: #FFFFFF !important;
    border: 1px solid #C8D2CE !important;
    border-radius: 8px !important;
    color: #15211D !important;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08) !important;
}
[data-testid="stSidebarCollapsedControl"] *,
[data-testid="collapsedControl"] *,
[data-testid="stExpandSidebarButton"] *,
header[data-testid="stHeader"] button[aria-label*="sidebar" i] * {
    color: #15211D !important;
    fill: #15211D !important;
    stroke: #15211D !important;
}
[data-testid="stDeployButton"],
[data-testid="stMainMenu"],
[data-testid="stDecoration"],
#MainMenu,
footer {
    display: none !important;
}
.block-container { max-width: 1240px !important; padding: 0 2.5rem 4rem !important; }

p, li, label, span, div[data-testid="stMarkdownContainer"] p { color: var(--ink); }
:focus-visible { outline: 2px solid var(--heal) !important; outline-offset: 2px; }

/* ---------- Sidebar ---------- */
section[data-testid="stSidebar"] {
    background: var(--surface) !important;
    border-right: 1px solid var(--line);
}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding: 1.4rem 1.3rem 2rem; }
.side-h { font-size: 1.3rem; font-weight: 650; letter-spacing: -0.02em; line-height: 1.2; }
.side-p { margin: 0.35rem 0 1.2rem; font-size: 0.88rem; line-height: 1.5; color: var(--ink-2) !important; }

/* ---------- Form controls ---------- */
div[data-testid="stWidgetLabel"] p {
    font-size: 0.82rem !important;
    font-weight: 550 !important;
    color: var(--ink) !important;
}
.stTextInput input, .stTextArea textarea,
div[data-baseweb="input"] input, div[data-baseweb="textarea"] textarea,
div[data-baseweb="select"] > div {
    background-color: #F7F9F8 !important;
    color: var(--ink) !important;
    -webkit-text-fill-color: var(--ink) !important;
    border: 1px solid var(--line-2) !important;
    border-radius: 6px !important;
    font-family: var(--mono) !important;
    font-size: 0.8rem !important;
    transition: border-color .15s ease, box-shadow .15s ease;
}
div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="base-input"] { background: transparent !important; border: none !important; }
.stTextInput input:focus, .stTextArea textarea:focus, div[data-baseweb="select"] > div:focus-within {
    border-color: var(--heal) !important;
    box-shadow: 0 0 0 3px rgba(14, 124, 102, 0.16) !important;
    background-color: #FFFFFF !important;
}
.stTextInput input::placeholder, .stTextArea textarea::placeholder { color: var(--ink-3) !important; -webkit-text-fill-color: var(--ink-3) !important; }
div[data-baseweb="select"] span, div[data-baseweb="select"] svg { color: var(--ink) !important; fill: var(--ink) !important; }
ul[data-baseweb="menu"] { background: var(--surface) !important; border: 1px solid var(--line-2) !important; border-radius: 8px !important; }
ul[data-baseweb="menu"] li { color: var(--ink) !important; font-size: 0.85rem; }
ul[data-baseweb="menu"] li:hover { background: var(--sunk) !important; }

/* Source toggle */
div[data-testid="stRadio"] [role="radiogroup"] { background: var(--sunk); border-radius: 8px; padding: 3px; gap: 3px !important; width: 100%; }
div[data-testid="stRadio"] [role="radiogroup"] > label { flex: 1; justify-content: center; margin: 0 !important; padding: 0.4rem 0.5rem; border-radius: 6px; cursor: pointer; }
div[data-testid="stRadio"] [role="radiogroup"] > label:has(input:checked) { background: var(--surface); box-shadow: 0 0 0 1px var(--line-2); }
div[data-testid="stRadio"] [role="radiogroup"] > label > div:first-child,
div[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child { display: none !important; }
div[data-testid="stRadio"] label[data-baseweb="radio"] { padding-left: 0 !important; }
/* Newer Streamlit radio markup */
div[data-testid="stRadio"], div[data-testid="stElementContainer"]:has(div[data-testid="stRadio"]) { width: 100% !important; }
div[data-testid="stRadioGroup"] { display: flex !important; background: var(--sunk); border-radius: 8px; padding: 3px; gap: 3px !important; width: 100% !important; }
div[data-testid="stRadioGroup"] > div { flex: 1 1 0 !important; min-width: 0; margin: 0 !important; }
label[data-testid="stRadioOption"] p { white-space: nowrap; }
label[data-testid="stRadioOption"] { width: 100%; justify-content: center; margin: 0 !important; padding: 0.4rem 0.5rem; border-radius: 6px; cursor: pointer; }
label[data-testid="stRadioOption"][data-selected="true"] { background: var(--surface); box-shadow: 0 0 0 1px var(--line-2); }
label[data-testid="stRadioOption"] > div { width: 100%; justify-content: center; }
label[data-testid="stRadioOption"] > div > div:first-child { display: none !important; }
label[data-testid="stRadioOption"] p { font-size: 0.84rem !important; font-weight: 550 !important; color: var(--ink) !important; text-align: center; }
div[data-testid="stRadio"] [role="radiogroup"] p { font-size: 0.84rem !important; font-weight: 550 !important; color: var(--ink) !important; }

div[data-testid="stCheckbox"] label p { font-size: 0.84rem !important; font-weight: 450 !important; color: var(--ink-2) !important; }

/* ---------- Buttons ---------- */
.stButton > button {
    border-radius: 6px !important;
    font-family: inherit !important;
    font-weight: 600 !important;
    font-size: 0.9rem !important;
    padding: 0.6rem 1.1rem !important;
    background: var(--surface) !important;
    color: var(--ink) !important;
    border: 1px solid var(--line-2) !important;
    box-shadow: none !important;
    transition: background .15s ease, border-color .15s ease;
}
.stButton > button:hover { border-color: var(--ink-3) !important; background: #F7F9F8 !important; }
.stButton > button[kind="primary"] { background: var(--heal) !important; border: 1px solid var(--heal) !important; color: #FFFFFF !important; }
.stButton > button[kind="primary"] p { color: #FFFFFF !important; }
.stButton > button[kind="primary"]:hover { background: var(--heal-dark) !important; border-color: var(--heal-dark) !important; }

/* ---------- Tabs ---------- */
div[data-testid="stTabs"] [role="tablist"] { gap: 1.8rem; border-bottom: 1px solid var(--line) !important; background: transparent; padding: 0; }
button[role="tab"] { background: transparent !important; border: 0 !important; border-radius: 0 !important; padding: 0.7rem 0 !important; height: auto !important; }
button[role="tab"] * { color: var(--ink-3) !important; font-size: 0.94rem !important; font-weight: 550 !important; }
button[role="tab"]:hover * { color: var(--ink) !important; }
button[role="tab"][aria-selected="true"] * { color: var(--ink) !important; }
div[data-baseweb="tab-highlight"] { background: var(--heal) !important; height: 2px !important; }
div[data-baseweb="tab-border"] { display: none !important; }
div[data-testid="stTabs"] [data-baseweb="tab-panel"] { padding-top: 1.6rem; }
/* ---------- Expanders & alerts ---------- */
div[data-testid="stExpander"] { background: var(--surface) !important; border: 1px solid var(--line) !important; border-radius: 8px !important; margin-bottom: 0.5rem; }
div[data-testid="stExpander"] summary, div[data-testid="stExpander"] summary * { color: var(--ink) !important; font-weight: 600; font-size: 0.92rem; }
div[data-testid="stAlert"] { border-radius: 8px !important; }
[data-stale="true"],
[data-testid="stAppViewContainer"],
[data-testid="stElementContainer"] {
    opacity: 1 !important;
    transition: none !important;
}
div[data-testid="stAlert"],
div[data-testid="stAlert"] p,
div[data-testid="stAlert"] span,
div[data-testid="stAlert"] a,
div[data-testid="stAlert"] code {
    color: #FFFFFF !important;
}
div[data-testid="stAlert"] a {
    text-decoration: underline !important;
}
div[data-testid="stDialog"] p, div[data-testid="stDialog"] h2 { color: #FFFFFF !important; }
/* ---------- Top-right slide-in PR toast ---------- */
@keyframes slideInRight {
    from { opacity: 0; transform: translateX(36px); }
    to   { opacity: 1; transform: translateX(0); }
}
.pr-toast {
    position: fixed;
    top: 18px;
    right: 22px;
    z-index: 9999999;
    width: 340px;
    max-width: calc(100vw - 32px);
    background: #15211D;
    color: #FFFFFF !important;
    border: 1px solid #0E7C66;
    border-left: 4px solid #0E7C66;
    border-radius: 10px;
    padding: 0.9rem 1rem;
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.28);
    animation: slideInRight 0.28s ease-out forwards;
}
.pr-toast * { color: #FFFFFF !important; }
.pr-toast:not([open]) { display: none !important; }
.pr-toast > summary.pr-toast-close {
    list-style: none;
    position: absolute;
    top: 10px;
    right: 12px;
    cursor: pointer;
    font-size: 0.9rem;
    font-weight: 700;
    line-height: 1;
    padding: 4px 6px;
    border-radius: 5px;
    opacity: 0.75;
}
.pr-toast > summary.pr-toast-close::-webkit-details-marker { display: none; }
.pr-toast > summary.pr-toast-close:hover {
    opacity: 1;
    background: rgba(255, 255, 255, 0.12);
}
.pr-toast-title {
    font-size: 0.9rem;
    font-weight: 700;
    margin-bottom: 0.25rem;
}
.pr-toast-msg {
    font-size: 0.82rem;
    opacity: 0.9;
    margin-bottom: 0.5rem;
}
.pr-toast-url {
    display: block;
    font-family: var(--mono);
    font-size: 0.74rem;
    background: rgba(255, 255, 255, 0.08);
    padding: 0.35rem 0.5rem;
    border-radius: 6px;
    margin-bottom: 0.65rem;
    word-break: break-all;
    text-decoration: none !important;
}
.pr-toast-btn {
    display: inline-block;
    background: #0E7C66;
    color: #FFFFFF !important;
    font-size: 0.8rem;
    font-weight: 600;
    padding: 0.42rem 0.85rem;
    border-radius: 6px;
    text-decoration: none !important;
}
.pr-toast-btn:hover { background: #0A6553; }

/* ---------- Top bar ---------- */
.topbar { display: flex; align-items: center; justify-content: space-between; height: 64px; border-bottom: 1px solid var(--line); }
.stApp:has(section[data-testid="stSidebar"][aria-expanded="false"]) .topbar { padding-left: 2.8rem; }
.wordmark { display: flex; align-items: center; gap: 0.75rem; font-size: 1.45rem; font-weight: 800; letter-spacing: -0.03em; }
.wm-mark { width: 34px; height: 34px; border-radius: 9px; background: var(--heal); display: flex; align-items: center; justify-content: center; box-shadow: 0 4px 12px rgba(14, 124, 102, 0.25); }
.api { display: flex; align-items: center; gap: 0.5rem; font-size: 0.85rem; color: var(--ink-2); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ink-3); }
.dot.ok { background: var(--heal); } .dot.err { background: var(--err); }

/* ---------- Page head ---------- */
.pagehead { padding: 2.6rem 0 2rem; }
.title { font-size: 2.9rem; font-weight: 650; letter-spacing: -0.035em; line-height: 1.04; font-variation-settings: "wdth" 88; }
.lede { margin-top: 0.9rem; max-width: 100%; font-size: 1.05rem; line-height: 1.55; color: var(--ink-2) !important; }
.facts-line { display: flex; flex-wrap: wrap; gap: 0.4rem 2.2rem; margin-top: 1.3rem; font-size: 0.88rem; }
.facts-line .k { color: var(--ink-3); margin-right: 0.45rem; }
.facts-line .v { font-weight: 600; }
.facts-line .v.mono { font-family: var(--mono); font-weight: 500; font-size: 0.82rem; }
.facts-line .v.ok { color: var(--heal); } .facts-line .v.err { color: var(--err); }

/* ---------- Section headings ---------- */
.sec { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 1.1rem; }
.sec-t { font-size: 1.05rem; font-weight: 650; letter-spacing: -0.01em; }
.sec-m { font-size: 0.84rem; color: var(--ink-3); }

/* ---------- Route (pipeline) ---------- */
.stop { position: relative; display: grid; grid-template-columns: 30px 1fr; column-gap: 14px; padding-bottom: 1.35rem; }
.stop:last-child { padding-bottom: 0; }
.stop::before { content: ""; position: absolute; left: 14px; top: 27px; bottom: -3px; width: 2px; background: var(--line-2); }
.stop:last-child::before { display: none; }
.stop.passed::before { background: var(--heal); }
.pt { width: 24px; height: 24px; margin: 0 0 0 3px; border-radius: 50%; border: 2px solid var(--line-2); background: var(--paper); display: flex; align-items: center; justify-content: center; font-size: 0.7rem; font-weight: 700; color: #FFFFFF; }
.stop.running .pt { border-color: var(--warn); background: var(--warn-tint); animation: pulse 1.8s ease-out infinite; }
.stop.running .pt::after { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--warn); }
.stop.passed .pt { background: var(--heal); border-color: var(--heal); }
.stop.failed .pt { background: var(--err); border-color: var(--err); }
.stop-name { font-size: 0.98rem; font-weight: 600; line-height: 24px; }
.stop.pending .stop-name { color: var(--ink-3); font-weight: 500; }
.stop-note { margin-top: 1px; font-size: 0.88rem; line-height: 1.5; color: var(--ink-2); word-break: break-word; }
.stop.pending .stop-note { color: var(--ink-3); }
.stop.running .stop-note { color: var(--warn); }
.stop.failed .stop-note { color: var(--err); }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(184, 110, 0, 0.40); } 100% { box-shadow: 0 0 0 10px rgba(184, 110, 0, 0); } }

/* ---------- Outcome ---------- */
.verdict { font-size: 2.2rem; font-weight: 650; letter-spacing: -0.03em; line-height: 1.08; font-variation-settings: "wdth" 90; }
.verdict.ok { color: var(--heal); } .verdict.err { color: var(--err); }
.verdict-sub { margin-top: 0.6rem; max-width: 56ch; font-size: 1rem; line-height: 1.55; color: var(--ink-2) !important; }
.mini { display: flex; flex-wrap: wrap; gap: 0.6rem 2.4rem; margin: 1.3rem 0 2rem; padding: 1rem 0; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.mini .k { font-size: 0.82rem; color: var(--ink-3); }
.mini .v { margin-top: 0.15rem; font-size: 1.05rem; font-weight: 650; }
.meter { margin-top: 0.4rem; width: 120px; height: 4px; border-radius: 4px; background: var(--line); overflow: hidden; }
.meter > i { display: block; height: 100%; background: var(--heal); }
.h3 { font-size: 1.02rem; font-weight: 650; letter-spacing: -0.01em; margin-bottom: 0.5rem; }
.prose { max-width: 62ch; font-size: 0.98rem; line-height: 1.65; color: var(--ink-2) !important; margin-bottom: 1.8rem; }

/* ---------- Code blocks (diff + logs) ---------- */
.code { background: var(--surface); border: 1px solid var(--line-2); border-radius: 8px; overflow: hidden; margin-bottom: 1.2rem; }
.code-head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; padding: 0.6rem 0.9rem; background: #F7F9F8; border-bottom: 1px solid var(--line); }
.code-path { font-family: var(--mono); font-size: 0.8rem; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.code-stat { font-family: var(--mono); font-size: 0.78rem; display: flex; gap: 0.7rem; font-weight: 600; }
.code-stat .a { color: var(--heal); } .code-stat .d { color: var(--err); }
.code-body { padding: 0.5rem 0; font-family: var(--mono); font-size: 0.8rem; line-height: 1.7; overflow: auto; max-height: 520px; }
.dl { display: flex; white-space: pre; min-width: max-content; border-left: 3px solid transparent; }
.gn { width: 42px; flex-shrink: 0; text-align: right; padding-right: 10px; color: #A3AFA9; user-select: none; }
.gs { width: 18px; flex-shrink: 0; text-align: center; user-select: none; }
.gc { padding-right: 16px; }
.dl.add { background: var(--heal-tint); border-left-color: var(--heal); color: #0A5444; }
.dl.del { background: var(--err-tint); border-left-color: var(--err); color: #8E2A1F; }
.dl.ctx { color: var(--ink-2); }
.dl.hunk { background: #F1F5F3; color: var(--ink-3); margin: 3px 0; }
.dl.meta { color: var(--ink-3); }
.ln { padding: 0 0.9rem; white-space: pre-wrap; word-break: break-word; color: var(--ink-2); }
.ln.good { color: #0A6553; } .ln.bad { color: var(--err); } .ln.head { color: var(--ink-3); }

/* ---------- Empty + waiting ---------- */
.empty { padding: 1.6rem 1.7rem; border: 1px dashed var(--line-2); border-radius: 8px; }
.empty .h3 { margin-bottom: 0.35rem; }
.empty p { margin: 0; max-width: 52ch; font-size: 0.94rem; line-height: 1.6; color: var(--ink-2) !important; }

@media (prefers-reduced-motion: reduce) { .stop.running .pt { animation: none; } }
@media (max-width: 900px) {
    .block-container { padding: 0 1.1rem 3rem !important; }
    .title { font-size: 2.2rem; }
}
</style>
""",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
PIPELINE_STAGES = [
    ("clone_repo", "Clone repository"),
    ("parse_log", "Read the failure log"),
    ("locate_code", "Locate the broken code"),
    ("check_memory", "Check learned fixes"),
    ("generate_patch", "Write a patch"),
    ("verify_test", "Test in the sandbox"),
    ("open_pr", "Open a pull request"),
]
KNOWN_STATES = ("pending", "running", "passed", "failed")

MARK_SVG = (
    '<svg width="19" height="19" viewBox="0 0 24 24" fill="none">'
    '<path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z" fill="#fff" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>'
)


def compact(s: str) -> str:
    """Strip indentation/newlines so Markdown never mistakes HTML for a code block."""
    return "".join(line.strip() for line in s.splitlines())


def show_pr_success_popup(pr_url: str):
    safe_url = html.escape(pr_url, quote=True)
    st.markdown(
        compact(
            f"""
            <details open class="pr-toast">
                <summary class="pr-toast-close" title="Close">✕</summary>
                <div class="pr-toast-title">✓ Pull Request Opened</div>
                <div class="pr-toast-msg">Your pull request is successful, merge in GitHub.</div>
                <a class="pr-toast-url" href="{safe_url}" target="_blank" rel="noopener">{safe_url}</a>
                <a class="pr-toast-btn" href="{safe_url}" target="_blank" rel="noopener">Merge in GitHub →</a>
            </details>
            """
        ),
        unsafe_allow_html=True,
    )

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


def render_header(api_ok: bool) -> str:
    last = st.session_state.last_result
    items = []
    if last:
        inc = last.get("incident", {})
        if inc.get("github_repo_url"):
            repo = inc["github_repo_url"].replace("https://github.com/", "")
        else:
            repo = f"{inc.get('repo_path', './demo_repo')} ({inc.get('branch_name', 'main')})"
        items.append(f'<span><span class="k">Repository</span><span class="v mono">{html.escape(repo)}</span></span>')
        if last.get("tests_passed"):
            items.append('<span><span class="k">Last run</span><span class="v ok">Patch verified</span></span>')
        else:
            items.append('<span><span class="k">Last run</span><span class="v err">Patch failed verification</span></span>')
    facts = f'<div class="facts-line">{"".join(items)}</div>' if items else ""

    status = (
        '<span class="dot ok"></span>API connected'
        if api_ok
        else '<span class="dot err"></span>API offline. Start the backend and refresh.'
    )
    return compact(
        f"""
        <div class="topbar">
            <div class="wordmark"><span class="wm-mark">{MARK_SVG}</span>HealCI</div>
            <div class="api">{status}</div>
        </div>
        <div class="pagehead">
            <div class="title">Triage a failing build</div>
            <div class="lede">Point HealCI at a repository and its failing CI log. It finds the broken code, writes a fix, tests the fix in a sandbox, and prepares a pull request for you to review.</div>
            {facts}
        </div>
        """
    )


def render_route(step_statuses: dict, steps: list, in_progress: bool = False) -> str:
    latest = {}
    for s in steps:
        if isinstance(s, dict):
            latest[s.get("step_name")] = s

    statuses = {}
    for key, _ in PIPELINE_STAGES:
        stt = step_statuses.get(key, "pending")
        statuses[key] = stt if stt in KNOWN_STATES else "passed"

    # While a run is live, show the next waiting stage as the one in progress.
    if in_progress and not any(v in ("running", "failed") for v in statuses.values()):
        for key, _ in PIPELINE_STAGES:
            if statuses[key] == "pending":
                statuses[key] = "running"
                break

    done = sum(1 for v in statuses.values() if v == "passed")
    rows = []
    for key, label in PIPELINE_STAGES:
        stt = statuses[key]
        summary = str(latest.get(key, {}).get("summary", "")).strip()
        if stt == "pending":
            note = "Waiting"
        elif stt == "running":
            note = summary or "In progress"
        elif stt == "passed":
            note = summary or "Done"
        else:
            note = summary or "Failed"
        icon = {"passed": "✓", "failed": "✕"}.get(stt, "")
        rows.append(
            f'<div class="stop {stt}"><div class="pt">{icon}</div>'
            f'<div><div class="stop-name">{html.escape(label)}</div>'
            f'<div class="stop-note">{html.escape(note)}</div></div></div>'
        )
    return compact(
        f"""
        <div class="sec"><span class="sec-t">Progress</span><span class="sec-m">{done} of {len(PIPELINE_STAGES)} steps done</span></div>
        <div class="route">{"".join(rows)}</div>
        """
    )


def render_empty(title: str, body: str) -> str:
    return compact(
        f'<div class="empty"><div class="h3">{html.escape(title)}</div><p>{html.escape(body)}</p></div>'
    )


def render_outcome(tests_passed: bool, proposal, memory_hit: bool) -> str:
    source = "a learned fix" if memory_hit else "Gemini"
    if not proposal:
        cls, headline = "err", "No patch produced"
        sub = "HealCI could not propose a fix for this failure. Check the progress steps for where it stopped."
    elif tests_passed:
        cls, headline = "ok", "Patch verified"
        sub = "Every test passes in the sandbox with this change. Review the diff below, then open the pull request."
    else:
        cls, headline = "err", "Patch failed verification"
        sub = "The proposed change still fails the sandbox tests. Read the output in the Sandbox output tab before using it."

    mini = ""
    if proposal:
        conf = int(proposal.get("confidence", 0) * 100)
        mini = compact(
            f"""
            <div class="mini">
                <div><div class="k">Confidence</div><div class="v">{conf}%</div>
                <div class="meter"><i style="width:{conf}%"></i></div></div>
                <div><div class="k">Fix came from</div><div class="v">{html.escape(source)}</div></div>
            </div>
            """
        )
    return compact(
        f"""
        <div class="verdict {cls}">{headline}</div>
        <div class="verdict-sub">{sub}</div>
        {mini}
        """
    )


def render_diff_html(diff_text: str, filename: str = "") -> str:
    if not diff_text.strip():
        return compact('<div class="code"><div class="code-body"><div class="ln">No diff generated.</div></div></div>')
    rows, adds, dels = [], 0, 0
    old_n = new_n = 0
    for raw in diff_text.splitlines():
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", raw)
        if m:
            old_n, new_n = int(m.group(1)), int(m.group(2))
            rows.append(
                f'<div class="dl hunk"><span class="gn"></span><span class="gn"></span>'
                f'<span class="gs"></span><span class="gc">{html.escape(raw)}</span></div>'
            )
        elif raw.startswith(("+++", "---", "diff ", "index ")):
            rows.append(
                f'<div class="dl meta"><span class="gn"></span><span class="gn"></span>'
                f'<span class="gs"></span><span class="gc">{html.escape(raw)}</span></div>'
            )
        elif raw.startswith("+"):
            adds += 1
            rows.append(
                f'<div class="dl add"><span class="gn"></span><span class="gn">{new_n}</span>'
                f'<span class="gs">+</span><span class="gc">{html.escape(raw[1:]) or " "}</span></div>'
            )
            new_n += 1
        elif raw.startswith("-"):
            dels += 1
            rows.append(
                f'<div class="dl del"><span class="gn">{old_n}</span><span class="gn"></span>'
                f'<span class="gs">−</span><span class="gc">{html.escape(raw[1:]) or " "}</span></div>'
            )
            old_n += 1
        else:
            body = raw[1:] if raw.startswith(" ") else raw
            rows.append(
                f'<div class="dl ctx"><span class="gn">{old_n}</span><span class="gn">{new_n}</span>'
                f'<span class="gs"></span><span class="gc">{html.escape(body) or " "}</span></div>'
            )
            old_n += 1
            new_n += 1
    title = html.escape(filename) if filename else "patch.diff"
    return compact(
        f"""
        <div class="code">
            <div class="code-head"><span class="code-path">{title}</span>
            <span class="code-stat"><span class="a">+{adds}</span><span class="d">−{dels}</span></span></div>
            <div class="code-body">{"".join(rows)}</div>
        </div>
        """
    )


def render_terminal_html(output: str, title: str = "pytest output") -> str:
    lines = []
    for raw in output.splitlines():
        low = raw.lower()
        cls = ""
        if "failed" in low or "error" in low or raw.startswith("E "):
            cls = "bad"
        elif "passed" in low:
            cls = "good"
        elif raw.startswith("=") or raw.startswith("_"):
            cls = "head"
        lines.append(f'<div class="ln {cls}">{html.escape(raw) or " "}</div>')
    return compact(
        f"""
        <div class="code">
            <div class="code-head"><span class="code-path">{html.escape(title)}</span></div>
            <div class="code-body">{"".join(lines)}</div>
        </div>
        """
    )


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "live_steps" not in st.session_state:
    st.session_state.live_steps = []
if "step_statuses" not in st.session_state:
    st.session_state.step_statuses = {}
if "popup_shown_pr" not in st.session_state:
    st.session_state.popup_shown_pr = None

api_ok = fetch_health()
memory_items = fetch_memory()

# ---------------------------------------------------------------------------
# Sidebar: new incident
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        '<div class="side-h">New incident</div>'
        '<div class="side-p">Describe the failing build, then run triage.</div>',
        unsafe_allow_html=True,
    )

    source_labels = {"Live GitHub Repo URL": "GitHub repo", "Local Demo Repo": "Local demo"}
    source_mode = st.radio(
        "Source",
        list(source_labels.keys()),
        horizontal=True,
        format_func=lambda k: source_labels[k],
    )

    github_repo_url = None
    subdir = None
    repo_path = "./demo_repo"

    if source_mode == "Live GitHub Repo URL":
        github_repo_url = st.text_input(
            "Repository URL",
            value="https://github.com/25A35A0513/HealCI",
            placeholder="https://github.com/owner/repo",
        )
        c1, c2 = st.columns(2)
        with c1:
            branch_name = st.text_input("Branch", value="main")
        with c2:
            subdir = st.text_input("Subfolder", value="demo_repo", placeholder="optional")

        error_log = st.text_area(
            "CI log",
            value="",
            height=200,
            help="Leave this blank and HealCI will clone the repository and run pytest itself to capture the failure.",
            placeholder="Paste the failing CI log, or leave blank to capture it automatically.",
        )
    else:
        preset_name = st.selectbox("Planted failure", list(PRESET_INCIDENTS.keys()))
        preset = PRESET_INCIDENTS[preset_name]
        c1, c2 = st.columns(2)
        with c1:
            repo_path = st.text_input("Repository path", value=preset["repo_path"])
        with c2:
            branch_name = st.text_input("Branch", value=preset["branch"])
        error_log = st.text_area("CI log", value=preset["error_log"], height=230)

    auto_open_pr = st.checkbox("Open the pull request without waiting for my approval", value=False)
    run_clicked = st.button("Run triage", type="primary", use_container_width=True)

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
header_placeholder = st.empty()
header_placeholder.markdown(render_header(api_ok), unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Main tabs
# ---------------------------------------------------------------------------
tab_run, tab_logs, tab_memory = st.tabs(
    ["Run", "Sandbox output", f"Learned fixes ({len(memory_items)})"]
)

with tab_run:
    col_route, col_find = st.columns([0.36, 0.64], gap="large")

    with col_route:
        route_placeholder = st.empty()
        route_placeholder.markdown(
            render_route(st.session_state.step_statuses, st.session_state.live_steps),
            unsafe_allow_html=True,
        )

    with col_find:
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

            route_placeholder.markdown(render_route({}, [], in_progress=True), unsafe_allow_html=True)
            output_placeholder.markdown(
                render_empty(
                    "Working on it",
                    "The patch, its test results and the diff will appear here when the sandbox run finishes.",
                ),
                unsafe_allow_html=True,
            )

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
                                    route_placeholder.markdown(
                                        render_route(
                                            st.session_state.step_statuses,
                                            st.session_state.live_steps,
                                            in_progress=True,
                                        ),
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

        # Final route state (no longer in progress)
        route_placeholder.markdown(
            render_route(st.session_state.step_statuses, st.session_state.live_steps),
            unsafe_allow_html=True,
        )

        result = st.session_state.last_result
        if result:
            proposal = result.get("proposal")
            tests_passed = result.get("tests_passed", False)
            memory_hit = result.get("memory_hit", False)
            pr_url = result.get("pr_url")

            with output_placeholder.container():
                st.markdown(render_outcome(tests_passed, proposal, memory_hit), unsafe_allow_html=True)

                if proposal:
                    target_file = proposal.get("target_file", "")
                    st.markdown(
                        compact(
                            f"""
                            <div class="h3">Root cause</div>
                            <div class="prose">{html.escape(proposal.get('root_cause', ''))}</div>
                            <div class="sec"><span class="sec-t">Proposed change</span></div>
                            """
                        ),
                        unsafe_allow_html=True,
                    )
                    st.markdown(render_diff_html(proposal.get("unified_diff", ""), target_file), unsafe_allow_html=True)

                    if pr_url:
                        st.success(f"Pull request opened: {pr_url}")
                        if st.session_state.popup_shown_pr != pr_url:
                            st.session_state.popup_shown_pr = pr_url
                            show_pr_success_popup(pr_url)
                    elif tests_passed:
                        if st.button("Open pull request", type="primary"):
                            try:
                                pr_resp = requests.post(
                                    f"{API_BASE}/runs/{result['run_id']}/approve-pr",
                                    timeout=30,
                                )
                                if pr_resp.status_code == 200:
                                    pr_data = pr_resp.json()
                                    new_pr_url = pr_data.get("pr_url")
                                    st.session_state.last_result["pr_url"] = new_pr_url
                                    st.session_state.step_statuses["open_pr"] = "passed"
                                    if pr_data.get("steps"):
                                        st.session_state.live_steps = pr_data["steps"]
                                    st.success(f"Pull request opened: {new_pr_url}")
                                    if new_pr_url:
                                        st.session_state.popup_shown_pr = new_pr_url
                                        show_pr_success_popup(new_pr_url)
                                else:
                                    st.error(f"Could not open the pull request ({pr_resp.status_code}): {pr_resp.text}")
                            except Exception as exc:
                                st.error(f"Could not open the pull request: {exc}")
        else:
            if not run_clicked:
                output_placeholder.markdown(
                    render_empty(
                        "Nothing to review yet",
                        "Fill in the incident on the left and choose Run triage. The proposed patch, its test results and the diff will appear here.",
                    ),
                    unsafe_allow_html=True,
                )
            else:
                output_placeholder.markdown(
                    render_empty(
                        "The run ended without a result",
                        "Check the message above and the backend terminal, then run triage again.",
                    ),
                    unsafe_allow_html=True,
                )

    # Refresh header so the repository and last-run facts reflect the run that just finished
    header_placeholder.markdown(render_header(api_ok), unsafe_allow_html=True)

with tab_logs:
    result = st.session_state.last_result
    if result and result.get("test_output"):
        st.markdown(
            compact(
                """
                <div class="sec"><span class="sec-t">Sandbox output</span></div>
                <div class="prose" style="margin-bottom:1rem">Tests ran inside a temporary directory with path-traversal guards. The directory is discarded after the run.</div>
                """
            ),
            unsafe_allow_html=True,
        )
        st.markdown(render_terminal_html(result["test_output"]), unsafe_allow_html=True)
    else:
        st.markdown(
            render_empty(
                "No test output yet",
                "Run triage and the pytest output from the sandbox will appear here.",
            ),
            unsafe_allow_html=True,
        )

with tab_memory:
    col_m1, col_m2 = st.columns([0.78, 0.22], gap="medium")
    with col_m1:
        st.markdown(
            compact(
                """
                <div class="sec"><span class="sec-t">Learned fixes</span></div>
                <div class="prose" style="margin-bottom:1rem">Patches that pass verification are saved by their error signature. When the same failure comes back, HealCI replays the saved fix instantly without calling the model.</div>
                """
            ),
            unsafe_allow_html=True,
        )
    with col_m2:
        if st.button("Clear learned fixes", use_container_width=True):
            try:
                requests.delete(f"{API_BASE}/memory", timeout=5)
                st.rerun()
            except Exception as exc:
                st.error(f"Could not clear learned fixes: {exc}")

    if not memory_items:
        st.markdown(
            render_empty(
                "No learned fixes yet",
                "The first patch that passes verification will be saved here.",
            ),
            unsafe_allow_html=True,
        )
    else:
        for item in memory_items:
            title = f"{item.get('error_type', 'Incident')} in {item.get('target_file', 'unknown file')}"
            with st.expander(title):
                st.write(item.get("root_cause", ""))
                if item.get("unified_diff"):
                    st.markdown(
                        render_diff_html(item["unified_diff"], item.get("target_file", "")),
                        unsafe_allow_html=True,
                    )