"""Visual style: palette, fonts and element styles.

One place for all colours, so charts, the network graph and the page share the same
look. Default elements (buttons, selects, metrics,
tables) are styled with CSS to look like a terminal: dense, dark,
monospaced numbers and one accent colour.
"""

from __future__ import annotations

# --- Palette -------------------------------------------------------------------------
BG = "#0a0d12"            # page and chart background
SURFACE = "#10141b"       # panels, sidebar
SURFACE_2 = "#161b24"     # selected, hover
BORDER = "#222936"
BORDER_STRONG = "#323b4b"
INK = "#e7eaf0"
MUTED = "#8a94a6"
FAINT = "#5d6779"
ACCENT = "#f5a623"        # terminal amber: active selection, highlight
ACCENT_SOFT = "rgba(245,166,35,0.12)"
LINK = "#6aa8ff"
UP = "#2ebd85"
DOWN = "#f0524d"
GRID = "#1a202b"

SANS = "'Inter', 'Segoe UI', system-ui, -apple-system, sans-serif"
MONO = "'JetBrains Mono', 'Cascadia Mono', Consolas, monospace"

# Chart series colours: calm, distinguishable on a dark background.
COLORWAY = ["#6aa8ff", "#f5a623", "#2ebd85", "#c38bff", "#ff7a90", "#4fd1c5",
            "#e0c35a", "#8a94a6"]


def plotly_template() -> dict:
    """Default Plotly template used by all charts (see install_plotly_template)."""
    axis = dict(gridcolor=GRID, linecolor=BORDER, zerolinecolor=BORDER_STRONG,
                tickfont=dict(color=MUTED, size=11), title=dict(font=dict(color=MUTED, size=11)))
    return dict(layout=dict(
        font=dict(family=SANS, color=INK, size=12),
        paper_bgcolor=BG, plot_bgcolor=BG, colorway=COLORWAY,
        xaxis=axis, yaxis=axis,
        hoverlabel=dict(bgcolor=SURFACE_2, bordercolor=BORDER_STRONG,
                        font=dict(family=SANS, color=INK, size=12)),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=MUTED, size=11)),
        margin=dict(l=10, r=10, t=10, b=10),
    ))


def install_plotly_template() -> None:
    import plotly.io as pio

    pio.templates["mgt"] = plotly_template()
    pio.templates.default = "plotly_dark+mgt"


FONTS = (
    "@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700"
    "&family=JetBrains+Mono:wght@400;500;600&display=swap');"
)

GLOBAL_CSS = f"""
<style>
{FONTS}
:root {{
  --mgt-bg: {BG}; --mgt-surface: {SURFACE}; --mgt-surface-2: {SURFACE_2};
  --mgt-border: {BORDER}; --mgt-border-strong: {BORDER_STRONG};
  --mgt-ink: {INK}; --mgt-muted: {MUTED}; --mgt-faint: {FAINT};
  --mgt-accent: {ACCENT}; --mgt-accent-soft: {ACCENT_SOFT}; --mgt-link: {LINK};
  --mgt-up: {UP}; --mgt-down: {DOWN};
}}

/* ---------- Base ---------- */
html, body, .stApp, [data-testid="stAppViewContainer"] {{
  background: var(--mgt-bg) !important; font-family: {SANS};
  -webkit-font-smoothing: antialiased;
}}
.stApp p, .stApp li, .stApp label, .stApp input, .stApp button {{ font-family: {SANS}; }}
[data-testid="stHeader"] {{ background: transparent; height: 0; }}
[data-testid="stDecoration"], [data-testid="stAppDeployButton"],
[data-testid="stMainMenu"], [data-testid="stStatusWidget"], footer {{ display: none !important; }}
[data-testid="stMainBlockContainer"], .block-container {{
  padding: 1.1rem 2rem 3rem 2rem !important; max-width: 1560px;
}}
a {{ color: var(--mgt-link); }}
::selection {{ background: var(--mgt-accent-soft); }}
::-webkit-scrollbar {{ width: 10px; height: 10px; }}
::-webkit-scrollbar-thumb {{ background: var(--mgt-border-strong); border-radius: 6px;
  border: 2px solid var(--mgt-bg); }}
::-webkit-scrollbar-track {{ background: transparent; }}

/* ---------- Headings: section headings as a panel title bar ---------- */
[data-testid="stHeading"] h2, [data-testid="stHeading"] h3 {{
  font-size: 0.74rem !important; font-weight: 600 !important; text-transform: uppercase;
  letter-spacing: 0.12em; color: var(--mgt-muted) !important;
  padding: 0 0 0.55rem 0 !important; margin: 1.3rem 0 0.75rem 0 !important;
  border-bottom: 1px solid var(--mgt-border); display: flex; align-items: center; gap: 0.55rem;
}}
[data-testid="stHeading"] h2::before, [data-testid="stHeading"] h3::before {{
  content: ""; width: 3px; height: 0.85rem; background: var(--mgt-accent); border-radius: 2px;
}}
[data-testid="stHeading"] [data-testid="stHeaderActionElements"] {{ display: none; }}
[data-testid="stCaptionContainer"], .stCaption {{ color: var(--mgt-faint) !important;
  font-size: 0.76rem !important; }}
hr {{ border-color: var(--mgt-border) !important; margin: 1.4rem 0 !important; }}

/* ---------- Sidebar ---------- */
section[data-testid="stSidebar"] {{
  background: var(--mgt-surface) !important; border-right: 1px solid var(--mgt-border);
  min-width: 268px !important; max-width: 268px !important;
}}
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{ padding-top: 0; }}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding: 0.9rem 1rem 1.5rem; }}
[data-testid="stSidebarHeader"] {{ height: 2.2rem; padding: 0.4rem 0.6rem; }}

.mgt-brand {{ display: flex; align-items: center; gap: 0.65rem; margin: 0 0 1.2rem 0; }}
.mgt-logo {{
  width: 30px; height: 30px; border-radius: 7px; background: var(--mgt-accent);
  color: #111; font: 700 0.82rem {MONO}; display: grid; place-items: center;
  letter-spacing: -0.04em;
}}
.mgt-brand-name {{ font: 600 0.92rem {MONO}; color: var(--mgt-ink); letter-spacing: 0.06em; }}
.mgt-brand-sub {{ font-size: 0.68rem; color: var(--mgt-faint); margin-top: 1px; }}

.mgt-side-label {{
  font-size: 0.66rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.14em;
  color: var(--mgt-faint); margin: 1.2rem 0 0.4rem 0.15rem;
}}
.mgt-side-nav {{ display: flex; flex-direction: column; gap: 1px; }}
.mgt-side-nav a {{
  display: flex; align-items: center; gap: 0.6rem; padding: 0.42rem 0.6rem;
  border-radius: 6px; color: var(--mgt-muted) !important; text-decoration: none !important;
  font-size: 0.85rem; font-weight: 500; border-left: 2px solid transparent;
}}
.mgt-side-nav a .mi {{ font-size: 18px; color: var(--mgt-faint); }}
.mgt-side-nav a:hover {{ background: var(--mgt-surface-2); color: var(--mgt-ink) !important; }}
.mgt-side-nav a.active {{
  background: var(--mgt-accent-soft); color: var(--mgt-ink) !important;
  border-left-color: var(--mgt-accent);
}}
.mgt-side-nav a.active .mi {{ color: var(--mgt-accent); }}
.mgt-side-foot {{
  margin-top: 1.4rem; padding-top: 0.9rem; border-top: 1px solid var(--mgt-border);
  font-size: 0.7rem; color: var(--mgt-faint); line-height: 1.6;
}}
.mgt-side-foot b {{ color: var(--mgt-muted); font: 500 0.72rem {MONO}; }}

.stApp .mi, .mi {{
  font-family: 'Material Symbols Rounded' !important; font-weight: normal; font-style: normal;
  font-size: 18px; line-height: 1; display: inline-block; letter-spacing: normal;
  text-transform: none; white-space: nowrap; direction: ltr;
  -webkit-font-feature-settings: 'liga'; font-feature-settings: 'liga';
  font-variation-settings: 'FILL' 0, 'wght' 400, 'GRAD' 0, 'opsz' 20;
}}

/* ---------- Shortcuts ---------- */
kbd {{
  font: 500 0.68rem {MONO}; color: var(--mgt-ink); background: var(--mgt-surface-2);
  border: 1px solid var(--mgt-border-strong); border-bottom-width: 2px; border-radius: 4px;
  padding: 0.02rem 0.32rem; margin: 0 0.1rem;
}}
/* Shortcut frame hidden by a class. The earlier :has(iframe[srcdoc*=...]) searched text
   inside every iframe (network graph 128 kB) on every DOM change and
   froze the browser for tens of seconds. */
.st-key-mgt-shortcuts {{ display: none !important; }}
.mgt-side-keys {{ font-size: 0.7rem; color: var(--mgt-faint); margin-top: 1.1rem; line-height: 1.9; }}
#mgt-cmd {{
  position: fixed; inset: 0; z-index: 999999; background: rgba(5,7,10,0.55);
  display: none; align-items: flex-start; justify-content: center; padding-top: 14vh;
}}
.mgt-cmd-card {{
  width: 560px; max-width: calc(100vw - 32px); background: var(--mgt-surface);
  border: 1px solid var(--mgt-border-strong); border-radius: 12px; overflow: hidden;
  box-shadow: 0 24px 70px rgba(0,0,0,0.65); font-family: {SANS};
}}
#mgt-cmd-input {{
  width: 100%; box-sizing: border-box; background: transparent; border: 0; outline: 0;
  border-bottom: 1px solid var(--mgt-border); color: var(--mgt-ink);
  font: 500 1.05rem {MONO}; padding: 0.95rem 1.1rem; text-transform: none;
}}
#mgt-cmd-input::placeholder {{ color: var(--mgt-faint); font-family: {SANS}; font-size: 0.88rem; }}
.mgt-cmd-row {{
  display: grid; grid-template-columns: 4.5rem 1fr auto; align-items: center; gap: 0.8rem;
  padding: 0.55rem 1.1rem; cursor: pointer; font-size: 0.86rem; color: var(--mgt-muted);
  border-left: 2px solid transparent;
}}
.mgt-cmd-row b {{ font: 600 0.86rem {MONO}; color: var(--mgt-ink); }}
.mgt-cmd-row span {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.mgt-cmd-row em {{ font-style: normal; font-size: 0.66rem; color: var(--mgt-faint);
  text-transform: uppercase; letter-spacing: 0.1em; }}
.mgt-cmd-row.sel, .mgt-cmd-row:hover {{ background: var(--mgt-accent-soft); border-left-color: var(--mgt-accent); }}
.mgt-cmd-row.sel b {{ color: var(--mgt-accent); }}
.mgt-cmd-empty {{ padding: 0.8rem 1.1rem; color: var(--mgt-faint); font-size: 0.85rem; }}
#mgt-help {{
  position: fixed; inset: 0; z-index: 999999; background: rgba(5,7,10,0.72);
  display: none; align-items: center; justify-content: center; backdrop-filter: blur(2px);
}}
.mgt-help-card {{
  background: var(--mgt-surface); border: 1px solid var(--mgt-border-strong); border-radius: 12px;
  padding: 1.1rem 1.3rem; width: 380px; max-height: 80vh; overflow-y: auto;
  box-shadow: 0 20px 60px rgba(0,0,0,0.6); font-family: {SANS};
}}
.mgt-help-head {{
  display: flex; justify-content: space-between; align-items: baseline; color: var(--mgt-ink);
  font-weight: 600; font-size: 0.92rem; margin-bottom: 0.7rem;
}}
.mgt-help-head span {{ font-size: 0.7rem; color: var(--mgt-faint); font-weight: 400; }}
.mgt-help-row {{
  display: flex; align-items: center; gap: 0.8rem; padding: 0.3rem 0;
  border-top: 1px solid var(--mgt-border); font-size: 0.84rem; color: var(--mgt-muted);
}}
.mgt-help-row kbd {{ min-width: 1.6rem; text-align: center; }}

/* ---------- Top bar ---------- */
.mgt-topbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 1.5rem;
  padding: 0.2rem 0 0.85rem 0; margin-bottom: 1rem; border-bottom: 1px solid var(--mgt-border);
}}
.mgt-crumb {{ font-size: 0.78rem; color: var(--mgt-faint); letter-spacing: 0.02em; }}
.mgt-crumb b {{ color: var(--mgt-muted); font-weight: 500; }}
.mgt-chips {{ display: flex; gap: 0.45rem; flex-wrap: wrap; }}
.mgt-chip {{
  display: inline-flex; align-items: baseline; gap: 0.4rem; padding: 0.22rem 0.6rem;
  border: 1px solid var(--mgt-border); border-radius: 999px; background: var(--mgt-surface);
  font-size: 0.7rem; color: var(--mgt-faint); text-transform: uppercase; letter-spacing: 0.08em;
}}
.mgt-chip b {{ font: 500 0.76rem {MONO}; color: var(--mgt-ink); letter-spacing: 0; }}
.mgt-chip .dot {{ width: 6px; height: 6px; border-radius: 50%; background: var(--mgt-up);
  align-self: center; box-shadow: 0 0 6px var(--mgt-up); }}

.mgt-page-title {{ display: flex; align-items: flex-end; justify-content: space-between;
  margin: 0.2rem 0 1rem 0; }}
.mgt-page-title h1 {{ font-size: 1.45rem !important; font-weight: 600 !important; margin: 0 !important;
  padding: 0 !important; color: var(--mgt-ink) !important; letter-spacing: -0.01em; }}
.mgt-page-title p {{ margin: 0.25rem 0 0 0; color: var(--mgt-muted); font-size: 0.85rem; }}

/* ---------- Company header ---------- */
.mgt-company {{
  display: flex; align-items: stretch; justify-content: space-between; gap: 1.5rem;
  flex-wrap: wrap; background: var(--mgt-surface); border: 1px solid var(--mgt-border);
  border-radius: 10px; padding: 1rem 1.2rem; margin: 0.1rem 0 0 0;
}}
.mgt-id {{ display: flex; align-items: center; gap: 0.9rem; min-width: 0; }}
.mgt-ticker {{
  font: 600 1.55rem {MONO}; color: var(--mgt-ink); line-height: 1; letter-spacing: -0.02em;
}}
.mgt-ticker-badge {{
  font: 600 0.66rem {MONO}; color: var(--mgt-accent); border: 1px solid rgba(245,166,35,.35);
  background: var(--mgt-accent-soft); border-radius: 4px; padding: 0.1rem 0.35rem;
  letter-spacing: 0.06em; vertical-align: middle;
}}
.mgt-name {{ font-size: 0.95rem; color: var(--mgt-ink); margin-top: 0.35rem; font-weight: 500; }}
.mgt-meta {{ font-size: 0.76rem; color: var(--mgt-faint); margin-top: 0.2rem; }}
.mgt-quote {{ display: flex; gap: 0; flex-wrap: wrap; }}
.mgt-quote > div {{
  padding: 0.1rem 1.15rem; border-left: 1px solid var(--mgt-border); text-align: right;
  display: flex; flex-direction: column; justify-content: center;
}}
.mgt-quote > div:first-child {{ border-left: 0; }}
.mgt-quote b {{
  display: block; font: 500 1.12rem {MONO}; color: var(--mgt-ink); line-height: 1.2;
  font-variant-numeric: tabular-nums; white-space: nowrap;
}}
.mgt-quote > div:first-child b {{ font-size: 1.45rem; font-weight: 600; }}
.mgt-quote span {{
  font-size: 0.64rem; color: var(--mgt-faint); text-transform: uppercase;
  letter-spacing: 0.1em; margin-top: 0.2rem; white-space: nowrap;
}}
.mgt-quote b.mgt-up {{ color: var(--mgt-up); }}
.mgt-quote b.mgt-down {{ color: var(--mgt-down); }}

/* View tabs: underline, no boxes */
.mgt-nav {{
  display: flex; gap: 0.15rem; overflow-x: auto; scrollbar-width: none;
  border-bottom: 1px solid var(--mgt-border); margin: 0.6rem 0 1.1rem 0;
}}
.mgt-nav::-webkit-scrollbar {{ display: none; }}
.mgt-nav a {{
  padding: 0.6rem 0.85rem 0.55rem; text-decoration: none !important; white-space: nowrap;
  color: var(--mgt-muted) !important; font-size: 0.84rem; font-weight: 500;
  border-bottom: 2px solid transparent; margin-bottom: -1px;
}}
.mgt-nav a:hover {{ color: var(--mgt-ink) !important; }}
.mgt-nav a.active {{ color: var(--mgt-ink) !important; border-bottom-color: var(--mgt-accent); }}

/* ---------- Cards and inputs ---------- */
.mgt-card {{
  background: var(--mgt-surface); border: 1px solid var(--mgt-border); border-radius: 10px;
  padding: 0.9rem 1rem; margin-bottom: 0.75rem; transition: border-color .15s, background .15s;
}}
.mgt-card:hover {{ border-color: var(--mgt-border-strong); background: var(--mgt-surface-2); }}
.mgt-card h5 {{ margin: 0 0 0.3rem 0; font-size: 0.88rem; font-weight: 600; color: var(--mgt-ink);
  padding: 0; }}
.mgt-card p {{ margin: 0 0 0.5rem 0; font-size: 0.82rem; color: var(--mgt-muted); line-height: 1.45; }}
.mgt-card a, .mgt-feed a {{ color: var(--mgt-link) !important; text-decoration: none; font-size: 0.84rem; }}
.mgt-card a:hover, .mgt-feed a:hover {{ text-decoration: underline; }}
.mgt-feed {{ border-top: 1px solid var(--mgt-border); padding: 0.6rem 0; font-size: 0.86rem; line-height: 1.4; }}
.mgt-feed:first-child {{ border-top: 0; }}
.mgt-feed small {{ color: var(--mgt-faint); display: block; margin-top: 0.2rem; font-size: 0.72rem; }}
.mgt-tag {{
  display: inline-block; font-size: 0.68rem; padding: 0.08rem 0.45rem; margin: 0 0.3rem 0.15rem 0;
  border-radius: 4px; background: var(--mgt-surface-2); border: 1px solid var(--mgt-border);
  color: var(--mgt-muted); font-weight: 500;
}}
.mgt-tag.hot {{ color: var(--mgt-accent); border-color: rgba(245,166,35,.35); background: var(--mgt-accent-soft); }}
.mgt-swatch {{ width: 10px; height: 10px; border-radius: 3px; margin-top: 0.55rem; }}

/* ---------- Metrics ---------- */
[data-testid="stMetric"] {{
  background: var(--mgt-surface); border: 1px solid var(--mgt-border); border-radius: 10px;
  padding: 0.75rem 0.95rem; height: 100%;
}}
[data-testid="stMetricLabel"] p {{
  font-size: 0.66rem !important; text-transform: uppercase; letter-spacing: 0.1em;
  color: var(--mgt-faint) !important; font-weight: 600;
}}
[data-testid="stMetricValue"] {{ font: 500 1.3rem {MONO} !important; color: var(--mgt-ink);
  font-variant-numeric: tabular-nums; }}
[data-testid="stMetricValue"] * {{ font-family: {MONO} !important; }}
[data-testid="stMetricDelta"] {{ font-size: 0.75rem; }}
[data-testid="stMetricDelta"] * {{ font-family: {MONO} !important; }}

/* ---------- Buttons ---------- */
.stButton > button, .stDownloadButton > button, .stLinkButton > a {{
  background: var(--mgt-surface-2) !important; color: var(--mgt-ink) !important;
  border: 1px solid var(--mgt-border-strong) !important; border-radius: 7px !important;
  font-weight: 500 !important; font-size: 0.82rem !important; min-height: 2.2rem;
  box-shadow: none !important; transition: border-color .15s, background .15s;
}}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {{
  border-color: var(--mgt-accent) !important; color: var(--mgt-accent) !important;
}}
.stButton > button:focus-visible {{ outline: 2px solid var(--mgt-accent) !important; }}
.stButton > button[kind="primary"] {{
  background: var(--mgt-accent) !important; color: #111 !important; border-color: var(--mgt-accent) !important;
}}

/* ---------- Selects: horizontal radio as a segmented control ---------- */
[data-testid="stRadio"] > label, [data-testid="stWidgetLabel"] p {{
  font-size: 0.68rem !important; text-transform: uppercase; letter-spacing: 0.1em;
  color: var(--mgt-faint) !important; font-weight: 600 !important;
}}
[data-testid="stRadio"] div[role="radiogroup"] {{
  display: inline-flex !important; flex-wrap: wrap; gap: 2px !important; width: auto;
  background: var(--mgt-surface); border: 1px solid var(--mgt-border); border-radius: 8px;
  padding: 3px;
}}
[data-testid="stRadio"] div[role="radiogroup"] label {{
  margin: 0 !important; padding: 0.28rem 0.85rem !important; border-radius: 6px;
  cursor: pointer; transition: background .12s; min-height: 0;
}}
[data-testid="stRadio"] div[role="radiogroup"] label > div > div:first-child {{ display: none !important; }}
[data-testid="stRadio"] div[role="radiogroup"] label > div {{ gap: 0 !important; padding: 0 !important; }}
[data-testid="stRadio"] div[role="radiogroup"] label p {{
  font-size: 0.8rem !important; color: var(--mgt-muted); font-weight: 500;
  font-family: {MONO} !important;
}}
[data-testid="stRadio"] div[role="radiogroup"] label:hover {{ background: var(--mgt-surface-2); }}
[data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) {{
  background: var(--mgt-surface-2); box-shadow: inset 0 0 0 1px var(--mgt-border-strong);
}}
[data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) p {{ color: var(--mgt-accent); }}

/* Select lists and text fields */
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="base-input"] {{
  background: var(--mgt-surface) !important; border-color: var(--mgt-border-strong) !important;
  border-radius: 7px !important; font-size: 0.86rem;
}}
[data-baseweb="select"] > div:hover {{ border-color: var(--mgt-faint) !important; }}
[data-baseweb="popover"] ul, [data-baseweb="menu"] {{ background: var(--mgt-surface-2) !important; }}
[data-baseweb="tag"] {{ background: var(--mgt-accent-soft) !important; color: var(--mgt-accent) !important;
  border: 1px solid rgba(245,166,35,.35); border-radius: 5px !important; }}
[data-baseweb="tag"] span {{ color: var(--mgt-accent) !important; }}

/* ---------- Expanders, tabs, notifications ---------- */
[data-testid="stExpander"] details {{
  background: var(--mgt-surface); border: 1px solid var(--mgt-border) !important; border-radius: 10px !important;
}}
[data-testid="stExpander"] summary {{ font-size: 0.85rem; font-weight: 500; }}
[data-testid="stExpander"] summary:hover {{ color: var(--mgt-accent); }}
[data-testid="stTabs"] [role="tablist"] {{ border-bottom: 1px solid var(--mgt-border); gap: 0.2rem; }}
[data-testid="stTabs"] button[role="tab"] p {{ font-size: 0.84rem; font-weight: 500; }}
[data-testid="stTabs"] [data-baseweb="tab-highlight"] {{ background: var(--mgt-accent) !important; }}
[data-testid="stTabs"] [data-baseweb="tab-border"] {{ display: none; }}
[data-testid="stAlert"] > div, [data-testid="stAlertContainer"] {{
  background: var(--mgt-surface) !important; border: 1px solid var(--mgt-border) !important;
  border-left: 3px solid var(--mgt-link) !important; border-radius: 8px !important;
  color: var(--mgt-muted) !important; font-size: 0.85rem;
}}
[data-testid="stAlertContentWarning"] {{
  border-left-color: var(--mgt-accent) !important;
}}

/* ---------- Tables and charts ---------- */
[data-testid="stDataFrame"], [data-testid="stTable"] {{
  border: 1px solid var(--mgt-border); border-radius: 10px; overflow: hidden;
}}
[data-testid="stTable"] table {{ font-size: 0.82rem; }}
[data-testid="stTable"] th {{ color: var(--mgt-faint) !important; font-weight: 600;
  text-transform: uppercase; font-size: 0.68rem; letter-spacing: 0.08em; }}
[data-testid="stTable"] td {{ font-family: {MONO}; font-variant-numeric: tabular-nums; }}
[data-testid="stPlotlyChart"] {{
  background: var(--mgt-bg); border: 1px solid var(--mgt-border); border-radius: 10px;
  padding: 0.35rem; overflow: hidden;
}}
div[data-testid="stIFrame"] iframe, iframe[title="st.iframe"],
[data-testid="stCustomComponentV1"] {{
  border: 1px solid var(--mgt-border) !important; border-radius: 10px; background: var(--mgt-bg);
  display: block;
}}
[data-testid="stProgress"] [role="progressbar"] > div > div {{ background: var(--mgt-accent) !important; }}
[data-testid="stSlider"] [role="slider"] {{ background: var(--mgt-accent) !important;
  box-shadow: 0 0 0 4px var(--mgt-accent-soft) !important; }}
[data-testid="stCheckbox"] label p {{ font-size: 0.85rem; }}
</style>
<link rel="stylesheet"
  href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20,400,0,0&display=block">
"""
