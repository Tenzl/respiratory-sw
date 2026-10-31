"""Callbacks Dash: chạy QC, chọn bệnh nhân / trial, bấm lỗi để soi vùng, vẽ lại view.

Dùng `dash.callback` (đăng ký toàn cục) — chỉ cần import module này trước khi chạy app.
"""

from dash import ALL, Input, Output, State, callback, ctx, html

import spirometry_qc as qc

from .components import (
    build_checks_panel, build_error_list, build_metrics_table, build_summary,
)
from .figures import build_figure
from .selection import visible_indices
from .theme import DEFAULT_OFFSET, STATUS_FAIL


@callback(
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


@callback(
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


@callback(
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


@callback(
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
