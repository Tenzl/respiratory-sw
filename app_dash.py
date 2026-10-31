"""
Dash app cho QC hô hấp ký (ATS/ERS 2019)
========================================

Chạy:
    pip install dash plotly
    python app_dash.py
    mở http://127.0.0.1:8050

Logic QC nằm trong package `spirometry_qc/`, giao diện trong `dashboard/`.
"""

from dashboard import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
