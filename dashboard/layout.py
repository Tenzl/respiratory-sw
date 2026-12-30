from dash import dcc, html

from .components import (
    build_checklist_counter, build_filter_bar, build_grade_card, build_hero, build_lang_switch,
    build_metrics_row, build_mobile_nav_tabs, build_nav_tabs, build_patient_list,
    build_reviewed_count, build_sticky_status,
)
from .i18n import DEFAULT_LANG, tr
from .theme import DEFAULT_OFFSET


SHOW_SVC_CHART = False


def build_layout():
    lang = DEFAULT_LANG
    return html.Div(className="app-shell", children=[
        html.Div(className="ambient-wash ambient-left", **{"aria-hidden": "true"}),
        html.Div(className="ambient-wash ambient-right", **{"aria-hidden": "true"}),

        dcc.Store(id="lang-store", storage_type="local", data=lang),
        dcc.Store(id="lang-ack", data=None),
        dcc.Store(id="run-error-store", data=None),
        dcc.Store(id="active-tab", data="overview-section"),
        dcc.Store(id="qc-store"),
        dcc.Store(id="qc-filter", data="ALL"),
        dcc.Store(id="reviewed-store", data=[]),
        dcc.Store(id="selected-patient", data=None),
        dcc.Store(id="gli-ref-visible", storage_type="local", data=True),
        dcc.Store(id="gli-ref-phase", data="pre"),
        dcc.Store(id="gli-ethnicity", data={}),
        html.Div(id="gli-selection", hidden=True, **{"data-review-key": ""}),
        dcc.Store(id="active-error", data=None),
        dcc.Store(id="selected-trial", data=None),
        dcc.Store(id="raw-open", data=False),
        dcc.Store(id="scroll-target", data=None),
        dcc.Store(id="scroll-ack", data=None),

        html.Header(id="top-bar", className="top-bar", children=[
            html.Div(className="brand-block", children=[
                html.Div(className="brand-mark", **{"aria-hidden": "true"}, children=[
                    html.Span(className="brand-bar bar-1"),
                    html.Span(className="brand-bar bar-2"),
                    html.Span(className="brand-bar bar-3"),
                ]),
                html.Span(tr("brand_name", lang), id="brand-name", className="brand-wordmark"),
            ]),

            html.Nav(
                id="nav-tabs",
                className="nav-track",
                children=build_nav_tabs("overview-section", lang),
                **{"aria-label": tr("nav_overview", lang)},
            ),

            html.Div(className="topbar-right", children=[
                html.Div(
                    id="lang-switch",
                    className="lang-switch",
                    children=build_lang_switch(lang),
                    role="group",
                    **{"aria-label": tr("lang_switch_label", lang)},
                ),
                html.Div(className="patient-pill", children=[
                    html.Button(
                        tr("btn_prev_patient", lang),
                        id="btn-prev-patient",
                        n_clicks=0,
                        disabled=True,
                        className="pill-step-btn",
                        **{"aria-label": tr("prev_aria", lang)},
                    ),
                    html.Div(
                        id="sticky-status",
                        className="topbar-status",
                        children=build_sticky_status(None, "all", None, None, lang),
                    ),
                    html.Button(
                        tr("btn_next_patient", lang),
                        id="btn-next-patient",
                        n_clicks=0,
                        disabled=True,
                        className="pill-step-btn",
                        **{"aria-label": tr("next_aria", lang)},
                    ),
                ]),
                html.Button(
                    tr("btn_load_data", lang),
                    id="btn-toggle-raw",
                    n_clicks=0,
                    className="primary-cta-btn",
                ),
            ]),
        ]),

        html.Div(className="page-body", children=[
            html.Section(id="raw-panel", className="raw-panel is-collapsed", children=[
                dcc.Textarea(
                    id="raw-input",
                    placeholder=tr("raw_placeholder", lang),
                    title=tr("raw_title", lang),
                    className="raw-textarea",
                ),
                html.Div(className="raw-actions", children=[
                    html.Button(tr("btn_run", lang), id="btn-run", n_clicks=0, className="run-btn"),
                    html.Div(id="run-error", className="run-error", role="alert"),
                ]),
            ]),

            html.Main(className="bento-main", children=[
                html.Section(
                    id="overview-section",
                    className="hero-section",
                    children=[
                        html.Div(
                            id="summary",
                            className="hero-wrap",
                            children=build_hero(None, None, "ALL", lang),
                            **{"aria-live": "polite"},
                        ),
                    ],
                ),

                html.Section(id="charts-section", className="card curves-card", children=[
                    html.Div(className="curves-head", children=[
                        html.Div(className="curves-title-block", children=[
                            html.H2(tr("curves_title", lang), id="curves-title", className="bento-title"),
                            html.P(tr("curves_subtitle", lang), id="curves-subtitle", className="bento-subtitle"),
                        ]),
                        html.Div(className="viewer-controls", children=[
                            html.Div(className="control-group control-trial", children=[
                                html.Label(tr("trial_label", lang), id="trial-dd-label",
                                           htmlFor="trial-dd", className="control-label"),
                                dcc.Dropdown(
                                    id="trial-dd",
                                    options=[{"label": tr("dd_all_trials", lang), "value": "all"}],
                                    value="all",
                                    clearable=False,
                                    labels={
                                        "search": tr("dd_search", lang),
                                        "clear_search": tr("dd_clear", lang),
                                        "no_options_found": tr("dd_empty", lang),
                                    },
                                    className="trial-dropdown",
                                ),
                            ]),
                            html.Div(className="control-group control-offset", children=[
                                html.Label(tr("offset_label", lang), id="offset-label",
                                           className="control-label"),
                                html.Div(
                                    dcc.Slider(
                                        id="offset-slider",
                                        min=0,
                                        max=2,
                                        step=0.1,
                                        value=DEFAULT_OFFSET,
                                        marks={
                                            value: {"label": str(value), "style": {"color": "var(--muted)"}}
                                            for value in (0, 0.5, 1, 1.5, 2)
                                        },
                                    ),
                                    className="offset-slider-wrap",
                                ),
                            ]),
                            html.Button(
                                tr("btn_reset_view", lang),
                                id="btn-reset-view",
                                n_clicks=0,
                                disabled=True,
                                className="reset-view-btn",
                            ),
                            html.Div(id="gli-ref-controls", className="gli-ref-controls"),
                        ]),
                    ]),
                    html.Div(className="charts-grid", children=[
                        html.Div(id="svc-card", hidden=not SHOW_SVC_CHART, className="chart-tile is-empty", children=[
                            html.H3(tr("svc_title", lang), id="svc-title", className="chart-title"),
                            html.Div(id="svc-legend", className="gli-plot-legend"),
                            html.Div(id="svc-empty", className="svc-empty-state", children=tr("svc_no_data", lang)),
                            html.Div(
                                dcc.Graph(
                                    id="svc-graph",
                                    className="spirometry-graph",
                                    style={"width": "100%", "height": "100%"},
                                    config={"displayModeBar": False, "responsive": True},
                                ),
                                className="chart-body",
                            ),
                        ]),
                        html.Div(id="fv-card", className="chart-tile", children=[
                            html.H3(tr("fv_title", lang), id="fv-title", className="chart-title"),
                            html.Div(id="fv-legend", className="gli-plot-legend"),
                            html.Div(
                                dcc.Graph(
                                    id="fv-graph",
                                    className="spirometry-graph",
                                    style={"width": "100%", "height": "100%"},
                                    config={"displayModeBar": False, "responsive": True},
                                ),
                                className="chart-body",
                            ),
                        ]),
                        html.Div(id="vt-card", className="chart-tile", children=[
                            html.H3(tr("vt_title", lang), id="vt-title", className="chart-title"),
                            html.Div(id="vt-legend", className="gli-plot-legend"),
                            html.Div(
                                dcc.Graph(
                                    id="vt-graph",
                                    className="spirometry-graph",
                                    style={"width": "100%", "height": "100%"},
                                    config={"displayModeBar": False, "responsive": True},
                                ),
                                className="chart-body",
                            ),
                        ]),
                    ]),
                    html.Div(id="gli-panel", className="gli-panel"),
                ]),

                html.Section(id="metrics-section", className="metrics-feature-row", children=[
                    html.Div(
                        className="card metrics-card",
                        children=[
                            html.Div(id="metrics-row", children=build_metrics_row(None, lang)),
                        ],
                    ),
                    html.Div(
                        id="grade-card",
                        className="dark-card",
                        children=build_grade_card(None, lang),
                    ),
                ]),

                html.Section(id="checklist-section", className="card checklist-card", children=[
                    html.Div(className="bento-head", children=[
                        html.Div(children=[
                            html.H2(tr("checklist_title", lang), id="checklist-title", className="bento-title"),
                            html.P(tr("checklist_subtitle", lang), id="checklist-subtitle", className="bento-subtitle"),
                        ]),
                        html.Span(
                            build_checklist_counter(None, [], lang),
                            id="checklist-counter",
                            className="checklist-counter mono-text",
                        ),
                    ]),
                    html.Div(className="checklist-grid", children=[
                        html.Div(className="checklist-col checklist-issues-col", children=[
                            html.Div(tr("checklist_issues_heading", lang), id="checklist-issues-heading",
                                     className="sub-label"),
                            html.Div(id="error-list", className="error-list"),
                        ]),
                        html.Div(className="checklist-col checklist-trials-col", children=[
                            html.Div(tr("checklist_trials_heading", lang), id="checklist-trials-heading",
                                     className="sub-label"),
                            html.Div(id="checks-panel"),
                        ]),
                    ]),
                ]),

                html.Section(className="bottom-row", children=[
                    html.Div(id="trials-section", className="card table-card", children=[
                        html.Div(className="bento-head", children=[
                            html.Div(children=[
                                html.H2(tr("trials_title", lang), id="trials-title", className="bento-title"),
                                html.P(tr("trials_subtitle", lang), id="trials-subtitle", className="bento-subtitle"),
                            ]),
                        ]),
                        html.Div(id="metrics-table", className="table-scroll"),
                    ]),

                    html.Aside(id="patients-section", className="card patient-panel", children=[
                        html.Div(className="bento-head", children=[
                            html.Div(children=[
                                html.H2(tr("patients_title", lang), id="patients-title", className="bento-title"),
                                html.P(tr("patients_subtitle", lang), id="patients-subtitle", className="bento-subtitle"),
                            ]),
                            html.Span(
                                build_reviewed_count(None, [], lang),
                                id="reviewed-count",
                                className="reviewed-count",
                            ),
                        ]),
                        html.Div(
                            id="filter-bar",
                            className="filter-bar",
                            children=build_filter_bar(None, "ALL", lang),
                        ),
                        html.Div(
                            id="patient-list",
                            className="patient-list",
                            children=build_patient_list(None, "ALL", [], None, lang),
                        ),
                    ]),
                ]),
            ]),
        ]),

        html.Nav(
            id="mobile-nav",
            className="mobile-nav",
            children=build_mobile_nav_tabs("overview-section", lang),
            **{"aria-label": tr("nav_overview", lang)},
        ),
    ])
