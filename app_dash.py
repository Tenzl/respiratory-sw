"""
Dash app cho QC hô hấp ký (ATS/ERS 2019) — giao diện chuyên nghiệp
===============================================================

Chạy:
    pip install dash plotly
    python app_dash.py
    mở http://127.0.0.1:8050
"""

import dash
from dash import dcc, html, Input, Output, State, ctx, ALL
import plotly.graph_objects as go

import spirometry_qc as qc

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


def _err_key(chart, label, trial_index):
    return f"{chart}|{label}|{trial_index}"


def visible_indices(report, trial_value):
    if trial_value == "all" or trial_value is None:
        return [t["trial_index"] for t in report["trials"]]
    return [int(trial_value)]


def _grid_layout(fig, chart, xr, yr):
    if chart == "flow-volume":
        x_major, x_minor, y_major, y_minor = 2, 1, 4, 2
        x_lab, y_lab = "Volume (L)", "Flow (L/s)"
        corner = "F / V"
    else:
        x_major, x_minor, y_major, y_minor = 1, 0.5, 1, 0.5
        x_lab, y_lab = "Time (s)", "Volume (L)"
        corner = "V / T"

    fig.update_xaxes(
        range=xr, gridcolor=GRID_COLOR, gridwidth=1, dtick=x_major,
        zeroline=True, zerolinecolor=SLATE_400, zerolinewidth=1,
        showline=False, ticks="outside", tickfont=dict(size=10, color=SLATE_600),
        minor=dict(dtick=x_minor, gridcolor=SLATE_200, gridwidth=0.5),
    )
    fig.update_yaxes(
        range=yr, gridcolor=GRID_COLOR, gridwidth=1, dtick=y_major,
        zeroline=True, zerolinecolor=SLATE_400, zerolinewidth=1,
        showline=False, ticks="outside", tickfont=dict(size=10, color=SLATE_600),
        minor=dict(dtick=y_minor, gridcolor=SLATE_200, gridwidth=0.5),
    )
    fig.add_annotation(text=y_lab, xref="paper", yref="paper", x=0.01, y=1.01,
                       showarrow=False, font=dict(size=11, color=SLATE_500, family=FONT_UI),
                       xanchor="left", yanchor="bottom")
    fig.add_annotation(text=corner, xref="paper", yref="paper", x=0.99, y=1.01,
                       showarrow=False, font=dict(size=11, color=SLATE_500, family=FONT_UI),
                       xanchor="right", yanchor="bottom")
    fig.add_annotation(text=x_lab, xref="paper", yref="paper", x=0.99, y=-0.04,
                       showarrow=False, font=dict(size=11, color=SLATE_500, family=FONT_UI),
                       xanchor="right", yanchor="top")
    fig.update_layout(
        plot_bgcolor="white", paper_bgcolor="white",
        margin=dict(l=56, r=18, t=28, b=44), height=420,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    font=dict(size=10, color=SLATE_600, family=FONT_UI),
                    bgcolor="rgba(0,0,0,0)"),
        title=None, font=dict(family=FONT_UI, color=SLATE_700),
    )


def build_figure(report, chart, vis, active_key, offset_step):
    fig = go.Figure()
    if report is None:
        _grid_layout(fig, chart, [0, 9], [-8, 8])
        return fig

    all_x, all_y = [], []
    for t in report["trials"]:
        if t["trial_index"] not in vis:
            continue
        try:
            off = vis.index(t["trial_index"]) * offset_step
            color = TRIAL_COLORS[t["trial_index"] % len(TRIAL_COLORS)]
            if chart == "flow-volume":
                pts = [p for p in t.get("flow_volume", [])
                       if p.get("volume") is not None and p.get("flow") is not None]
                xs = [p["volume"] + off for p in pts]
                ys = [p["flow"] for p in pts]
            else:
                pts = [p for p in t.get("volume_time", [])
                       if p.get("time") is not None and p.get("volume") is not None]
                xs = [p["time"] + off for p in pts]
                ys = [p["volume"] for p in pts]
            if not xs:
                continue
            all_x += xs
            all_y += ys
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode="lines", name=t["display_name"],
                line=dict(color=color, width=1.6),
                hovertemplate=(f"<b>{t['display_name']}</b><br>"
                               f"x=%{{x:.2f}}&nbsp;&nbsp;y=%{{y:.2f}}<extra></extra>"),
            ))
        except Exception:
            continue

    for t in report["trials"]:
        if t["trial_index"] not in vis:
            continue
        off = vis.index(t["trial_index"]) * offset_step
        for e in t.get("errors", []) + t.get("warnings", []):
            r = e.get("region")
            if e.get("chart") != chart or not r:
                continue
            if any(r.get(k) is None for k in ("x_min", "x_max", "y_min", "y_max")):
                continue
            try:
                key = _err_key(chart, e["label"], t["trial_index"])
                is_active = (key == active_key)
                c = SEVERITY_COLOR.get(e["severity"], SLATE_500)
                x0, x1 = r["x_min"] + off, r["x_max"] + off
                y0, y1 = r["y_min"], r["y_max"]
                fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                              line=dict(color=c, width=3 if is_active else 1),
                              fillcolor=c, opacity=0.35 if is_active else 0.10, layer="above")
                fig.add_trace(go.Scatter(
                    x=[(x0 + x1) / 2], y=[(y0 + y1) / 2], mode="markers",
                    marker=dict(symbol="square", size=11 if is_active else 7, color=c,
                                line=dict(width=1, color="white")),
                    showlegend=False,
                    hovertext=f"<b>{e['label']}</b> · {t['display_name']}<br>{e['reason']}",
                    hoverinfo="text"))
            except Exception:
                continue

    if all_x:
        xr = [min(0, min(all_x)) - 0.3, max(2, max(all_x)) + 0.8]
    else:
        xr = [-0.3, 9]
    if chart == "flow-volume":
        ypk = max([5] + [abs(v) for v in all_y]) if all_y else 6
        bound = 4 * (int(ypk / 4) + 1)
        yr = [-bound, bound]
    else:
        yr = [0, (max(all_y) + 0.5) if all_y else 4]
    _grid_layout(fig, chart, xr, yr)
    return fig


# =============================================================================
# ERROR LIST (chỉ lỗi có vùng — bấm để soi box)
# =============================================================================
def build_error_list(report, vis):
    if report is None:
        return [html.Div("Chưa có dữ liệu.",
                         style={"color": SLATE_400, "fontSize": "13px", "padding": "16px 0"})]
    items = []
    for t in report["trials"]:
        if t["trial_index"] not in vis:
            continue
        for e in t.get("errors", []) + t.get("warnings", []):
            if not e.get("region"):
                continue
            key = _err_key(e.get("chart"), e["label"], t["trial_index"])
            c = SEVERITY_COLOR.get(e.get("severity"), SLATE_500)
            items.append(html.Button(
                html.Div([
                    html.Span(t["display_name"],
                              style={"fontSize": "10px", "textTransform": "uppercase",
                                     "letterSpacing": "0.05em", "color": SLATE_400,
                                     "display": "block", "marginBottom": "2px"}),
                    html.Span(e["label"], style={"fontSize": "13px", "color": SLATE_800,
                                                  "fontWeight": "500"}),
                ]),
                id={"type": "err-btn", "key": key}, n_clicks=0, title=e.get("reason", ""),
                style={"display": "block", "width": "100%", "textAlign": "left",
                       "margin": "0 0 6px 0", "padding": "8px 10px",
                       "border": f"1px solid {SLATE_200}",
                       "borderLeft": f"4px solid {c}", "borderRadius": "6px",
                       "background": "#fff", "cursor": "pointer",
                       "fontFamily": FONT_UI, "transition": "all 0.15s ease"},
            ))
    if not items:
        return [html.Div("Không phát hiện lỗi có vùng trong view hiện tại.",
                         style={"color": STATUS_PASS, "fontSize": "13px", "padding": "12px 0"})]
    return items


# =============================================================================
# CHECKS PANEL — tất cả chẩn đoán từng lần đo (đạt + lý do, lỗi + lý do)
# =============================================================================
def _check_row(c):
    passed = c.get("pass")
    sev = c.get("severity", "ok")
    color = SEVERITY_COLOR.get(sev, SLATE_500)
    icon = "✓" if passed else "✕"
    return html.Div(
        style={"display": "flex", "alignItems": "flex-start", "gap": "8px",
               "padding": "5px 0", "borderBottom": f"1px solid {SLATE_100}"},
        children=[
            html.Span(icon, style={"color": color, "fontWeight": "700", "fontSize": "13px",
                                   "lineHeight": "1.3", "width": "14px", "flexShrink": "0"}),
            html.Div([
                html.Span(c.get("criterion", ""),
                          style={"fontSize": "12.5px", "fontWeight": "600",
                                 "color": SLATE_800 if passed else color}),
                html.Span(c.get("reason", ""),
                          style={"fontSize": "11.5px", "color": SLATE_500,
                                 "display": "block", "marginTop": "1px", "lineHeight": "1.4"}),
            ]),
        ])


def _trial_card(t):
    fev1 = t["fev1"]; fvc = t["fvc"]

    def _badge(name, st):
        if st["acceptable"]:
            txt, col = "Acceptable", STATUS_PASS
        elif st["usable"]:
            txt, col = "Usable", STATUS_WARN
        else:
            txt, col = "Rejected", STATUS_FAIL
        return html.Span(f"{name}: {txt}",
                         style={"fontSize": "10px", "fontWeight": "600", "color": "#fff",
                                "background": col, "padding": "2px 8px", "borderRadius": "999px",
                                "marginRight": "6px"})

    return html.Div(
        style={"border": f"1px solid {SLATE_200}", "borderRadius": "10px",
               "padding": "12px 14px", "background": "#fff"},
        children=[
            html.Div(style={"display": "flex", "alignItems": "center",
                            "justifyContent": "space-between", "marginBottom": "8px",
                            "flexWrap": "wrap", "gap": "6px"},
                     children=[
                         html.Span(t["display_name"],
                                   style={"fontSize": "14px", "fontWeight": "700",
                                          "color": SLATE_900}),
                         html.Div([_badge("FEV1", fev1), _badge("FVC", fvc)]),
                     ]),
            html.Div([_check_row(c) for c in t.get("checks", [])]),
        ])


def build_checks_panel(report, vis):
    if report is None:
        return html.Div("Chưa có dữ liệu.", style={"color": SLATE_400, "padding": "16px 0"})
    cards = [_trial_card(t) for t in report["trials"] if t["trial_index"] in vis]
    if not cards:
        return html.Div("Không có lần đo nào trong view.",
                        style={"color": SLATE_400, "padding": "16px 0"})
    return html.Div(
        style={"display": "grid",
               "gridTemplateColumns": "repeat(auto-fill, minmax(300px, 1fr))",
               "gap": "12px"},
        children=cards)


# =============================================================================
# SUMMARY PANEL
# =============================================================================
def build_summary(report):
    if report is None:
        return html.Div([
            html.Div("Dán raw data vào khung bên trên, sau đó bấm Run QC.",
                     style={"color": SLATE_500, "fontSize": "14px"}),
        ], style={"padding": "16px 0"})

    g = report["grades"]; rv = report["report_values"]; p = report["patient"]
    status = report["session_status"]
    sc = {"PASS": STATUS_PASS, "USABLE_WITH_CAUTION": STATUS_WARN}.get(status, STATUS_FAIL)

    def _row(label, value, mono=False):
        return html.Div(style={"display": "flex", "justifyContent": "space-between",
                               "padding": "3px 0"},
                        children=[
                            html.Span(label, style={"color": SLATE_500, "fontSize": "12px"}),
                            html.Span(value, style={"color": SLATE_800, "fontSize": "13px",
                                                    "fontFamily": FONT_MONO if mono else FONT_UI,
                                                    "fontWeight": "500"}),
                        ])
    return html.Div([
        html.Div(f"{p.get('id')}", style={"fontSize": "18px", "fontWeight": "600",
                                          "color": SLATE_900, "letterSpacing": "-0.01em"}),
        html.Div(f"{p.get('age')} tuổi  ·  {p.get('sex')}",
                 style={"fontSize": "12px", "color": SLATE_500, "marginBottom": "10px"}),
        html.Div(status, style={"display": "inline-block", "fontSize": "11px",
                                "fontWeight": "600", "textTransform": "uppercase",
                                "letterSpacing": "0.06em", "color": "#fff", "background": sc,
                                "padding": "3px 10px", "borderRadius": "999px",
                                "marginBottom": "12px"}),
        _row("FEV1 grade", f"{g['fev1']['grade']}  ({g['fev1']['acceptable_count']}A / {g['fev1']['usable_count']}U)", mono=True),
        _row("FVC grade",  f"{g['fvc']['grade']}  ({g['fvc']['acceptable_count']}A / {g['fvc']['usable_count']}U)", mono=True),
        html.Div(style={"borderTop": f"1px solid {SLATE_200}", "margin": "10px 0"}),
        _row("FVC (report)",  f"{rv['fvc']} L" if rv.get('fvc') is not None else "—", mono=True),
        _row("FEV1 (report)", f"{rv['fev1']} L" if rv.get('fev1') is not None else "—", mono=True),
        html.Div(report.get("recommendation", ""),
                 style={"fontSize": "11px", "color": SLATE_500, "marginTop": "10px",
                        "lineHeight": "1.5"}),
    ])


# =============================================================================
# METRICS TABLE
# =============================================================================
def build_metrics_table(report, vis):
    if report is None:
        return html.Div("Chưa có dữ liệu.", style={"color": SLATE_400, "padding": "24px 0"})
    header = ["Lần đo", "FVC (L)", "FEV1 (L)", "FEV1/FVC", "PEF", "FET", "BEV", "FEV1", "FVC"]
    th_style = {"padding": "8px 6px", "fontSize": "10px", "fontWeight": "600",
                "textTransform": "uppercase", "letterSpacing": "0.05em", "color": SLATE_500,
                "borderBottom": f"2px solid {SLATE_200}", "textAlign": "center", "fontFamily": FONT_UI}
    rows = [html.Tr([html.Th(h, style=th_style) for h in header])]
    for idx, t in enumerate(report["trials"]):
        if t["trial_index"] not in vis:
            continue
        m = t["metrics"]; bg = SLATE_50 if idx % 2 == 0 else "#fff"

        def fmt(x):
            return f"{x:.3f}" if isinstance(x, (int, float)) else "—"
        a_fev1 = "A" if t["fev1"]["acceptable"] else ("U" if t["fev1"]["usable"] else "—")
        a_fvc = "A" if t["fvc"]["acceptable"] else ("U" if t["fvc"]["usable"] else "—")

        def _td(val):
            return html.Td(val, style={"padding": "7px 6px", "fontSize": "12px",
                                       "fontFamily": FONT_MONO, "color": SLATE_800,
                                       "textAlign": "center", "borderBottom": f"1px solid {SLATE_100}"})
        fev1_color = STATUS_PASS if t["fev1"]["acceptable"] else (STATUS_WARN if t["fev1"]["usable"] else STATUS_FAIL)
        fvc_color = STATUS_PASS if t["fvc"]["acceptable"] else (STATUS_WARN if t["fvc"]["usable"] else STATUS_FAIL)
        rows.append(html.Tr(style={"background": bg}, children=[
            html.Td(t["display_name"], style={"padding": "7px 6px", "fontSize": "12px",
                                              "fontWeight": "500", "color": SLATE_700,
                                              "textAlign": "left",
                                              "borderBottom": f"1px solid {SLATE_100}",
                                              "paddingLeft": "10px"}),
            _td(fmt(m.get("fvc"))), _td(fmt(m.get("fev1"))), _td(fmt(m.get("fev1_fvc"))),
            _td(fmt(m.get("pef"))), _td(fmt(m.get("fet"))), _td(fmt(m.get("bev"))),
            html.Td(a_fev1, style={"padding": "7px 6px", "fontSize": "12px", "fontWeight": "600",
                                   "color": fev1_color, "textAlign": "center",
                                   "borderBottom": f"1px solid {SLATE_100}"}),
            html.Td(a_fvc, style={"padding": "7px 6px", "fontSize": "12px", "fontWeight": "600",
                                  "color": fvc_color, "textAlign": "center",
                                  "borderBottom": f"1px solid {SLATE_100}"}),
        ]))
    return html.Table(rows, style={"width": "100%", "borderCollapse": "collapse",
                                   "fontFamily": FONT_UI, "marginTop": "4px"})


# =============================================================================
# APP LAYOUT
# =============================================================================
app = dash.Dash(__name__)
app.title = "Spirometry QC — ATS/ERS 2019"

_TOOLBAR_BTN = {"padding": "8px 18px", "background": ACCENT, "color": "#fff", "border": "none",
                "borderRadius": "6px", "cursor": "pointer", "fontFamily": FONT_UI,
                "fontSize": "13px", "fontWeight": "500"}
_SECTION_LBL = {"fontSize": "11px", "fontWeight": "600", "color": SLATE_500,
                "textTransform": "uppercase", "letterSpacing": "0.06em", "marginBottom": "10px"}

app.layout = html.Div(style={"fontFamily": FONT_UI, "color": SLATE_800, "maxWidth": "1280px",
                             "margin": "0 auto", "padding": "24px"},
                      children=[
    html.Div(style={"marginBottom": "20px"}, children=[
        html.H1("Spirometry QC", style={"fontSize": "22px", "fontWeight": "700",
                                        "color": SLATE_900, "letterSpacing": "-0.02em",
                                        "margin": "0 0 2px 0"}),
        html.Div("ATS/ERS 2019 — Offset view", style={"fontSize": "12px", "color": SLATE_500,
                                                      "letterSpacing": "0.04em",
                                                      "textTransform": "uppercase"}),
    ]),
    html.Div(style={"marginBottom": "16px"}, children=[
        dcc.Textarea(id="raw-input", placeholder="Paste raw spirometry data here...",
                     style={"width": "100%", "height": "100px", "fontFamily": FONT_MONO,
                            "fontSize": "11px", "color": SLATE_700, "lineHeight": "1.4",
                            "padding": "10px 12px", "border": f"1px solid {SLATE_300}",
                            "borderRadius": "8px", "resize": "vertical", "outline": "none",
                            "boxSizing": "border-box"}),
        html.Div(style={"marginTop": "10px", "display": "flex", "gap": "12px",
                        "alignItems": "center", "flexWrap": "wrap"}, children=[
            html.Button("Run QC", id="btn-run", n_clicks=0, style=_TOOLBAR_BTN),
            html.Label("Patient", style={"fontSize": "11px", "color": SLATE_500,
                                         "textTransform": "uppercase", "letterSpacing": "0.06em"}),
            dcc.Dropdown(id="patient-dd", options=[], style={"width": "260px", "fontSize": "13px"}),
            html.Label("Trial", style={"fontSize": "11px", "color": SLATE_500,
                                       "textTransform": "uppercase", "letterSpacing": "0.06em"}),
            dcc.Dropdown(id="trial-dd", options=[{"label": "All trials", "value": "all"}],
                         value="all", style={"width": "160px", "fontSize": "13px"}),
            html.Label("Offset", style={"fontSize": "11px", "color": SLATE_500,
                                        "textTransform": "uppercase", "letterSpacing": "0.06em"}),
            html.Div(dcc.Slider(id="offset-slider", min=0, max=2, step=0.1, value=DEFAULT_OFFSET,
                                marks={0: "0", 0.5: "0.5", 1: "1", 1.5: "1.5", 2: "2"}),
                     style={"width": "200px"}),
        ]),
    ]),

    dcc.Store(id="qc-store"),
    dcc.Store(id="active-error"),

    html.Div(style={"display": "grid", "gridTemplateColumns": "1fr 320px", "gap": "20px",
                    "alignItems": "start"}, children=[
        html.Div(children=[
            dcc.Graph(id="fv-graph", config={"displayModeBar": False}),
            dcc.Graph(id="vt-graph", config={"displayModeBar": False}),
        ]),
        html.Div(style={"position": "sticky", "top": "16px"}, children=[
            html.Div(style={"border": f"1px solid {SLATE_200}", "borderRadius": "10px",
                            "padding": "14px", "marginBottom": "14px"},
                     children=[html.Div(id="summary")]),
            html.Div(style={"border": f"1px solid {SLATE_200}", "borderRadius": "10px",
                            "padding": "14px"}, children=[
                html.Div("Detected issues", style=_SECTION_LBL),
                html.Div(id="error-list"),
            ]),
        ]),
    ]),

    # ---- Chẩn đoán chi tiết theo lần đo ----
    html.Div(style={"marginTop": "24px"}, children=[
        html.Div("Chẩn đoán chi tiết theo lần đo (tất cả tiêu chí + lý do)", style=_SECTION_LBL),
        html.Div(id="checks-panel"),
    ]),

    html.Div(style={"marginTop": "24px"}, children=[
        html.Div("Metrics", style=_SECTION_LBL),
        html.Div(style={"border": f"1px solid {SLATE_200}", "borderRadius": "10px",
                        "padding": "12px 16px", "overflowX": "auto"},
                 children=[html.Div(id="metrics-table")]),
    ]),
])


@app.callback(
    Output("qc-store", "data"), Output("patient-dd", "options"), Output("patient-dd", "value"),
    Input("btn-run", "n_clicks"), State("raw-input", "value"), prevent_initial_call=True,
)
def run_qc(_, raw):
    if not raw or not raw.strip():
        return None, [], None
    try:
        reports = qc.run_all_patients(raw)
    except Exception as exc:
        return [{"_error": str(exc)}], [], None
    opts = [{"label": f"{r['patient'].get('id')} · {r['patient'].get('sex')} · {r['session_status']}",
             "value": i} for i, r in enumerate(reports)]
    return reports, opts, (0 if reports else None)


@app.callback(
    Output("trial-dd", "options"), Output("trial-dd", "value"), Output("active-error", "data"),
    Input("patient-dd", "value"), State("qc-store", "data"),
)
def update_trial_dd(pidx, store):
    opts = [{"label": "Tất cả 6 lần", "value": "all"}]
    if store is not None and pidx is not None and pidx < len(store):
        for t in store[pidx].get("trials", []):
            opts.append({"label": f"{t['display_name']} (Trial {t['trial_index'] + 1})",
                         "value": str(t["trial_index"])})
    return opts, "all", None


@app.callback(
    Output("active-error", "data", allow_duplicate=True),
    Input({"type": "err-btn", "key": ALL}, "n_clicks"),
    State("active-error", "data"), prevent_initial_call=True,
)
def set_active(_, current):
    tid = ctx.triggered_id
    if not tid:
        return current
    key = tid["key"]
    return None if key == current else key


@app.callback(
    Output("fv-graph", "figure"), Output("vt-graph", "figure"), Output("summary", "children"),
    Output("error-list", "children"), Output("checks-panel", "children"),
    Output("metrics-table", "children"),
    Input("patient-dd", "value"), Input("trial-dd", "value"), Input("active-error", "data"),
    Input("offset-slider", "value"), State("qc-store", "data"),
)
def render(pidx, trial_value, active_key, offset_step, store):
    offset_step = offset_step if offset_step is not None else DEFAULT_OFFSET
    empty = build_figure(None, "flow-volume", [], None, offset_step)
    empty2 = build_figure(None, "volume-time", [], None, offset_step)
    if store is None or pidx is None or pidx >= len(store):
        return (empty, empty2, build_summary(None), build_error_list(None, []),
                build_checks_panel(None, []), build_metrics_table(None, []))
    report = store[pidx]
    if report.get("_error") or report.get("session_status") == "ERROR":
        msg = report.get("_error") or report.get("recommendation", "")
        err = html.Div(f"Lỗi xử lý: {msg}", style={"color": STATUS_FAIL, "fontSize": "13px"})
        return empty, empty2, err, [], err, None
    vis = visible_indices(report, trial_value)
    return (
        build_figure(report, "flow-volume", vis, active_key, offset_step),
        build_figure(report, "volume-time", vis, active_key, offset_step),
        build_summary(report),
        build_error_list(report, vis),
        build_checks_panel(report, vis),
        build_metrics_table(report, vis),
    )


if __name__ == "__main__":
    app.run(debug=True)