"""Giao diện Dash cho Spirometry QC."""

import dash

from . import callbacks  # noqa: F401  (đăng ký callbacks)
from .layout import build_layout


def create_app() -> dash.Dash:
    app = dash.Dash(__name__, update_title=None)
    app.title = "Hô hấp ký theo ATS/ERS 2019"
    app.layout = build_layout()
    return app
