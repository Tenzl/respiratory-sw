"""Biểu đồ Flow-Volume / Volume-Time có offset và vùng lỗi."""

import plotly.graph_objects as go

from .selection import err_key
from .theme import (
    FONT_UI, GRID_COLOR, SEVERITY_COLOR, SLATE_200, SLATE_400, SLATE_500, SLATE_600, SLATE_700,
    TRIAL_COLORS,
)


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
                key = err_key(chart, e["label"], t["trial_index"])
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
