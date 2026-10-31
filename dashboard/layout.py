"""Bố cục trang: thanh công cụ, 2 biểu đồ, panel tóm tắt, chẩn đoán và bảng metrics."""

from dash import dcc, html

from .theme import (
    ACCENT, DEFAULT_OFFSET, FONT_MONO, FONT_UI, SLATE_200, SLATE_300, SLATE_500,
    SLATE_700, SLATE_800, SLATE_900,
)

_TOOLBAR_BTN = {"padding": "8px 18px", "background": ACCENT, "color": "#fff", "border": "none",
                "borderRadius": "6px", "cursor": "pointer", "fontFamily": FONT_UI,
                "fontSize": "13px", "fontWeight": "500"}
_SECTION_LBL = {"fontSize": "11px", "fontWeight": "600", "color": SLATE_500,
                "textTransform": "uppercase", "letterSpacing": "0.06em", "marginBottom": "10px"}



def build_layout():
    return html.Div(style={"fontFamily": FONT_UI, "color": SLATE_800, "maxWidth": "1280px",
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
