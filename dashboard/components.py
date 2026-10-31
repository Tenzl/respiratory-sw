"""Các panel bên cạnh biểu đồ: danh sách lỗi, chẩn đoán, summary, bảng metrics."""

from dash import html

from .selection import err_key
from .theme import (
    FONT_MONO, FONT_UI, SEVERITY_COLOR, SLATE_50, SLATE_100, SLATE_200, SLATE_400,
    SLATE_500, SLATE_700, SLATE_800, SLATE_900, STATUS_FAIL, STATUS_PASS, STATUS_WARN,
)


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
            key = err_key(e.get("chart"), e["label"], t["trial_index"])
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
