"""Chạy QC cho một phiên / nhiều bệnh nhân."""

from __future__ import annotations

import math
from typing import Optional

from .checks import EOFE_CRITERION, EOFE_LABEL
from .config import Config, repeatability_tolerance
from .grading import calculate_grade, classify_session, classify_trial
from .metrics import compute_trial_metrics
from .parser import parse_multiple_patient_sessions


def _sanitize(obj):
    """Đệ quy thay NaN/inf -> None để JSON (dcc.Store) luôn hợp lệ."""
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj


def _is_number(x) -> bool:
    return isinstance(x, (int, float))


def _only_eofe_issue(rep: dict) -> bool:
    """Lần đo chỉ trượt FVC vì thiếu EOFE (không có lỗi nào khác)."""
    return (not rep["fvc"]["acceptable"]
            and not rep["rejected"]
            and bool(rep["errors"])
            and all(e["label"] == EOFE_LABEL for e in rep["errors"]))


def _apply_eofe_by_repeatability(metrics_list, trial_reports, age):
    """EOFE tiêu chí #3 — FVC lặp lại được.

    Nếu FVC của lần đo (không plateau, FET<15) >= (FVC lớn nhất - dung sai) thì
    vẫn coi như đạt EOFE -> phục hồi acceptable cho FVC (nếu không có lỗi khác).
    """
    fvc_values = [m["fvc"] for m in metrics_list if _is_number(m["fvc"])]
    if not fvc_values:
        return
    max_fvc = max(fvc_values)
    tol = repeatability_tolerance(age, max_fvc)
    for m, rep in zip(metrics_list, trial_reports):
        if not (_only_eofe_issue(rep) and _is_number(m["fvc"]) and m["fvc"] >= max_fvc - tol):
            continue
        rep["fvc"]["acceptable"] = True
        rep["errors"] = [e for e in rep["errors"] if e["label"] != EOFE_LABEL]
        for c in rep.get("checks", []):
            if c["criterion"] == EOFE_CRITERION:
                c["pass"] = True
                c["severity"] = "ok"
                c["reason"] = ("Đạt EOFE qua tiêu chí #3: FVC nằm trong dung sai lặp lại "
                               "của FVC lớn nhất.")
        rep["warnings"].append({
            "label": "EOFE by repeatability",
            "reason": "Không có plateau/FET<15s nhưng FVC lặp lại được -> đạt EOFE (tiêu chí #3).",
            "severity": "warning", "chart": None, "region": None
        })


def _best_acceptable(trial_reports, measure: str):
    """Giá trị lớn nhất trong các lần đo acceptable — dùng để báo cáo."""
    return max((t[measure]["value"] for t in trial_reports
                if t[measure]["acceptable"] and _is_number(t[measure]["value"])),
               default=None)


def run_quality_control(patient_session: dict, config: Optional[Config] = None) -> dict:
    config = config or Config()
    patient = patient_session["patient"]
    age = patient.get("age")

    # B1: tính metrics + phân loại sơ bộ từng lần đo
    metrics_list = []
    for trial in patient_session["trials"]:
        m = compute_trial_metrics(trial, config)
        m["_index"] = trial["index"]
        m["_display_name"] = trial.get("display_name", f"Trial {trial['index'] + 1}")
        m["_phase"] = trial.get("phase", "pre")
        metrics_list.append(m)

    trial_reports = [classify_trial(m, config) for m in metrics_list]

    # B2: EOFE tiêu chí #3
    _apply_eofe_by_repeatability(metrics_list, trial_reports, age)

    # B3: phân độ
    grades = {
        "fev1": calculate_grade(trial_reports, "fev1", age),
        "fvc": calculate_grade(trial_reports, "fvc", age),
    }
    session_quality = classify_session(grades, config)

    return _sanitize({
        "standard": "ATS/ERS 2019",
        "patient": patient,
        **session_quality,
        "grades": grades,
        "trials": trial_reports,
        "report_values": {
            "fvc": _best_acceptable(trial_reports, "fvc"),
            "fev1": _best_acceptable(trial_reports, "fev1"),
        },
    })


def run_all_patients(raw: str, config: Optional[Config] = None) -> list[dict]:
    config = config or Config()
    sessions = parse_multiple_patient_sessions(raw)
    reports = []
    for s in sessions:
        try:
            reports.append(run_quality_control(s, config))
        except Exception as exc:  # một bệnh nhân hỏng không làm sập cả mẻ
            p = s.get("patient", {})
            reports.append({
                "standard": "ATS/ERS 2019", "patient": p,
                "session_status": "ERROR",
                "recommendation": f"Lỗi xử lý bệnh nhân này: {exc}",
                "grades": {"fev1": {"grade": "NA", "acceptable_count": 0, "usable_count": 0,
                                    "best_diff": None},
                           "fvc": {"grade": "NA", "acceptable_count": 0, "usable_count": 0,
                                   "best_diff": None}},
                "trials": [], "report_values": {"fvc": None, "fev1": None},
            })
    return reports
