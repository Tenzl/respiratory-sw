"""Design tokens (Slate/Teal medical palette) dùng chung cho toàn bộ UI."""


# =============================================================================
# DESIGN TOKENS (Slate/Teal medical palette)
# =============================================================================
SLATE_50  = "#f8fafc"
SLATE_100 = "#f1f5f9"
SLATE_200 = "#e2e8f0"
SLATE_300 = "#cbd5e1"
SLATE_400 = "#94a3b8"
SLATE_500 = "#64748b"
SLATE_600 = "#475569"
SLATE_700 = "#334155"
SLATE_800 = "#1e293b"
SLATE_900 = "#0f172a"

ACCENT = "#0f766e"          # teal-700
ACCENT_HOVER = "#115e59"
ACCENT_LIGHT = "#ccfbf1"    # teal-100

STATUS_PASS = "#15803d"     # green-700
STATUS_WARN = "#b45309"     # amber-700
STATUS_FAIL = "#b91c1c"     # red-700

TRIAL_COLORS = [ACCENT, SLATE_800, "#c2410c", "#1d4ed8", "#7c3aed", "#be123c"]
SEVERITY_COLOR = {"critical": STATUS_FAIL, "major": STATUS_WARN,
                  "warning": "#0369a1", "ok": STATUS_PASS}

GRID_COLOR = SLATE_300
DEFAULT_OFFSET = 0.8

FONT_UI = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'SF Mono', 'Fira Code', ui-monospace, monospace"
