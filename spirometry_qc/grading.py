"""Phân loại acceptable / usable (Bảng 7) và phân độ chất lượng (Bảng 10)."""

from __future__ import annotations

from typing import Optional

from .checks import (
    check_bev,
    check_cough_first_second,
    check_eofe,
    check_fivc,
    check_glottic_closure,
    check_metric_consistency,
    check_missing_curves,
)
from .config import Config


def classify_trial(metrics, config: Config):
    checks = [
        check_missing_curves(metrics),
        check_bev(metrics, config),
        check_eofe(metrics, config),
        check_fivc(metrics, config),
        check_cough_first_second(metrics),
        check_glottic_closure(metrics),
        check_metric_consistency(metrics),
    ]

    fev1_acceptable = fvc_acceptable = fev1_usable = fvc_usable = True
    rejected = False
    errors, warnings = [], []
    all_checks = []

    for r in checks:
        if not r:
            continue
        all_checks.append({
            "criterion": r.get("criterion", r.get("label", "")),
            "criterion_key": r.get("criterion_key", r.get("criterion", r.get("label", ""))),
            "pass": bool(r.get("pass")),
            "reason": r.get("reason", ""),
            "reason_key": r.get("reason_key"),
            "reason_params": r.get("reason_params", {}),
            "severity": r.get("severity", "ok"),
        })
        if r.get("pass") is True:
            continue
        (warnings if r["severity"] == "warning" else errors).append(r)
        if r["affects_fev1"]:
            fev1_acceptable = False
        if r["affects_fvc"]:
            fvc_acceptable = False
        if r["fev1_usable_false"]:
            fev1_usable = False
        if r["fvc_usable_false"]:
            fvc_usable = False
        if r["reject_trial"]:
            rejected = True

    if rejected:
        fev1_acceptable = fvc_acceptable = fev1_usable = fvc_usable = False

    return {
        "trial_index": metrics.get("_index"),
        "display_name": metrics.get("_display_name", f"Lần {metrics.get('_index', 0) + 1}"),
        "phase": metrics.get("_phase", "pre"),
        "metrics": {k: v for k, v in metrics.items() if not k.startswith("_")},
        "flow_volume": metrics["_fv"],
        "volume_time": metrics["_vt"],
        "fev1": {"value": metrics["fev1"], "acceptable": fev1_acceptable, "usable": fev1_usable},
        "fvc": {"value": metrics["fvc"], "acceptable": fvc_acceptable, "usable": fvc_usable},
        "rejected": rejected,
        "checks": all_checks,
        "errors": [_public_issue(e) for e in errors],
        "warnings": [_public_issue(w) for w in warnings],
    }


def _public_issue(issue: dict) -> dict:
    """Chỉ giữ các trường UI cần (bỏ cờ nội bộ affects_* / usable_false)."""
    return {k: issue.get(k) for k in ("label", "reason", "reason_key", "reason_params", "severity", "chart", "region")}


def calculate_grade(trial_reports, measure: str, age: Optional[float]):
    acceptable = sorted(
        (t[measure]["value"] for t in trial_reports
         if t[measure]["acceptable"] and isinstance(t[measure]["value"], (int, float))),
        reverse=True)
    usable = [t[measure]["value"] for t in trial_reports
              if t[measure]["usable"] and isinstance(t[measure]["value"], (int, float))]

    diff = abs(acceptable[0] - acceptable[1]) if len(acceptable) >= 2 else None
    largest = acceptable[0] if acceptable else 0.0

    if age is not None and age <= 6:
        t150 = max(0.100, 0.10 * largest)
        t200 = max(0.150, 0.10 * largest)
        t250 = max(0.200, 0.10 * largest)
    else:
        t150, t200, t250 = 0.150, 0.200, 0.250

    n = len(acceptable)
    if n >= 3 and diff is not None and diff <= t150:
        grade = "A"
    elif n == 2 and diff is not None and diff <= t150:
        grade = "B"
    elif n >= 2 and diff is not None and diff <= t200:
        grade = "C"
    elif n >= 2 and diff is not None and diff <= t250:
        grade = "D"
    elif n >= 2 and diff is not None and diff > t250:
        grade = "E"
    elif n == 1:
        grade = "E"
    elif n == 0 and len(usable) >= 1:
        grade = "U"
    else:
        grade = "F"

    return {"grade": grade, "acceptable_count": n, "usable_count": len(usable), "best_diff": diff}


def classify_session(grades, config: Config):
    pass_grades = ["A", "B", "C"] if config.pass_level == "ABC" else ["A", "B"]
    fev1_pass = grades["fev1"]["grade"] in pass_grades
    fvc_pass = grades["fvc"]["grade"] in pass_grades
    any_usable = {"A", "B", "C", "D", "E", "U"}

    if fev1_pass and fvc_pass:
        status = "PASS"
        rec = "Có thể diễn giải theo GLI."
        rec_key = "rec_pass"
    elif grades["fev1"]["grade"] in any_usable and grades["fvc"]["grade"] in any_usable:
        status = "USABLE_WITH_CAUTION"
        rec = "Một số chỉ số có thể dùng thận trọng. Trước khi diễn giải, kiểm tra FEV1 và FVC nào dùng được."
        rec_key = "rec_caution"
    else:
        status = "NEED_REPEAT"
        rec = "Phiên đo chưa đạt chuẩn. Cần đo lại hoặc kiểm tra lỗi kỹ thuật."
        rec_key = "rec_repeat"
    return {
        "session_status": status,
        "recommendation": rec,
        "recommendation_key": rec_key,
        "recommendation_params": {},
    }
