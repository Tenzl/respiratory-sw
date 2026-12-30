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
    fvc_values = [
        m["fvc"] for m, report in zip(metrics_list, trial_reports)
        if not report["rejected"] and _is_number(m["fvc"])
    ]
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
                c["reason"] = ("Đạt EOFE theo tiêu chí 3. FVC nằm trong dung sai lặp lại "
                               "của FVC lớn nhất.")
                c["reason_key"] = "eofe_repeatability_ok"
                c["reason_params"] = {}
        rep["warnings"].append({
            "label": "EOFE by repeatability",
            "reason": "Không có plateau, FET dưới 15 s, nhưng FVC lặp lại được nên đạt EOFE theo tiêu chí 3.",
            "reason_key": "eofe_repeatability_warn",
            "reason_params": {},
            "severity": "warning", "chart": None, "region": None
        })


def _reported_measure(trial_reports, measure):
    for quality in ("acceptable", "usable"):
        best = max(
            (t[measure]["value"] for t in trial_reports
             if t[measure][quality] and _is_number(t[measure]["value"])),
            default=None,
        )
        if best is not None:
            return best
    return None


def _report_values(trial_reports):
    eligible = [t for t in trial_reports if not t["rejected"]]
    fev1 = _reported_measure(eligible, "fev1")
    fvc = _reported_measure(eligible, "fvc")
    pef_trial = max(
        (t for t in eligible if t["fev1"]["acceptable"] and _is_number(t["metrics"]["pef"])),
        key=lambda t: t["metrics"]["pef"],
        default=None,
    )
    return {
        "fev1": fev1,
        "fvc": fvc,
        "fev1_fvc": fev1 / fvc if fev1 is not None and fvc and fvc > 0 else None,
        "pef": pef_trial["metrics"]["pef"] if pef_trial else None,
        "pef_trial": pef_trial["display_name"] if pef_trial else None,
    }


def _svc_summary(trials, age):
    assessed = []
    for trial in trials:
        volumes = [point["volume"] for point in trial["volume_time"]]
        value = max(volumes) - min(volumes) if len(volumes) >= 2 else None
        reason = None
        if trial["operator_rejected"]:
            reason = "operator_rejected"
        elif value is None:
            reason = "insufficient_samples"
        elif not math.isfinite(value) or value <= 0:
            reason = "invalid_vital_capacity"
        assessed.append({**trial, "value": value, "usable": reason is None, "reason": reason})
    usable = sorted((t for t in assessed if t["usable"]), key=lambda t: t["value"], reverse=True)
    best = usable[0] if usable else None
    tolerance = repeatability_tolerance(age, best["value"]) if best else None
    difference = best["value"] - usable[1]["value"] if len(usable) >= 2 else None
    repeatable = (difference <= tolerance or math.isclose(difference, tolerance, abs_tol=1e-12)
                  if difference is not None else None)
    return {
        "quality_assessment": "technician",
        "trials": assessed,
        "selected_trial": best["display_name"] if best else None,
        "value": best["value"] if best else None,
        "repeatability": {"pass": repeatable, "difference_l": difference, "tolerance_l": tolerance,
                          "reason": "insufficient_usable_svc_trials" if difference is None else None},
    }


def _select_flow_trial(trial_reports):
    for quality in ("acceptable", "usable"):
        best = max(
            (t for t in trial_reports if not t["rejected"] and all(
                t[key][quality] and _is_number(t[key]["value"]) and math.isfinite(t[key]["value"])
                for key in ("fev1", "fvc")
            )),
            key=lambda t: t["fev1"]["value"] + t["fvc"]["value"],
            default=None,
        )
        if best is not None:
            return best
    return None


def _extended_report_values(trial_reports, svc):
    values = _report_values(trial_reports)
    reasons = {key: "no_eligible_forced_trial" for key in ("fev1", "fvc", "pef") if values[key] is None}
    if values["fev1_fvc"] is None:
        reasons["fev1_fvc"] = "fev1_or_fvc_unavailable"
    values["svc"] = svc["value"]
    values["fev1_svc"] = (values["fev1"] / values["svc"]
                          if values["fev1"] is not None and values["svc"] is not None else None)
    if values["svc"] is None:
        reasons["svc"] = "no_usable_svc_trial" if svc["trials"] else "no_svc_trials"
    if values["fev1_svc"] is None:
        reasons["fev1_svc"] = "fev1_unavailable" if values["fev1"] is None else reasons["svc"]
    flow_trial = _select_flow_trial(trial_reports)
    values["flow_trial"] = flow_trial["display_name"] if flow_trial else None
    for key in ("fef25_75", "fef50", "fif50", "fef50_fif50"):
        values[key] = flow_trial["metrics"].get(key) if flow_trial else None
        if values[key] is None:
            if flow_trial is None:
                reasons[key] = "no_eligible_forced_trial"
            elif key in ("fif50", "fef50_fif50") and not flow_trial["metrics"].get("has_inspiratory_branch"):
                reasons[key] = "no_inspiratory_branch"
            else:
                reasons[key] = "flow_interval_unavailable"
    return values, reasons


def run_quality_control(patient_session: dict, config: Optional[Config] = None) -> dict:
    config = config or Config()
    patient = patient_session["patient"]
    age = patient.get("age")

    # B1: tính metrics + phân loại sơ bộ từng lần đo
    metrics_list = []
    for trial in patient_session["trials"]:
        m = compute_trial_metrics(trial, config)
        m["_index"] = trial["index"]
        m["_display_name"] = trial.get("display_name", f"Lần {trial['index'] + 1}")
        m["_phase"] = trial.get("phase", "pre")
        metrics_list.append(m)

    trial_reports = [classify_trial(m, config) for m in metrics_list]

    # B2: EOFE tiêu chí #3
    phases = {}
    for phase in ("pre", "post"):
        phase_metrics = [m for m in metrics_list if m["_phase"] == phase]
        phase_trials = [t for t in trial_reports if t["phase"] == phase]
        svc_trials = patient_session.get("svc_trials", {}).get(phase, [])
        if phase == "post" and not phase_trials and not svc_trials:
            continue
        _apply_eofe_by_repeatability(phase_metrics, phase_trials, age)

        # B3: phân độ
        grades = {
            "fev1": calculate_grade(phase_trials, "fev1", age),
            "fvc": calculate_grade(phase_trials, "fvc", age),
        }
        svc = _svc_summary(svc_trials, age)
        values, reasons = _extended_report_values(phase_trials, svc)
        phases[phase] = {
            **classify_session(grades, config),
            "grades": grades,
            "report_values": values,
            "report_reasons": reasons,
            "svc": svc,
        }

    return _sanitize({
        "standard": "ATS/ERS 2019",
        "patient": patient,
        **phases["pre"],
        "phases": phases,
        "trials": trial_reports,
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
                "recommendation": f"Không xử lý được dữ liệu bệnh nhân. {exc}",
                "recommendation_key": "rec_patient_error",
                "recommendation_params": {"error": str(exc)},
                "grades": {"fev1": {"grade": "NA", "acceptable_count": 0, "usable_count": 0,
                                    "best_diff": None},
                           "fvc": {"grade": "NA", "acceptable_count": 0, "usable_count": 0,
                                   "best_diff": None}},
                "trials": [], "report_values": {"fvc": None, "fev1": None},
            })
    return reports
