"""Helper xác định trial đang hiển thị và khoá định danh lỗi (dùng chung giữa các view)."""

from .i18n import issue_text


def issue_label(label, lang="vi"):
    return issue_text(label, lang)


def err_key(chart, label, trial_index):
    return f"{chart}|{label}|{trial_index}"


def parse_err_key(key):
    if not key or "|" not in key:
        return None, None, None
    chart, rest = key.split("|", 1)
    if "|" not in rest:
        return None, None, None
    label, trial_str = rest.rsplit("|", 1)
    try:
        return chart, label, int(trial_str)
    except (ValueError, TypeError):
        return None, None, None


def focused_trial_index(active_key, selected_trial):
    _, _, err_trial = parse_err_key(active_key)
    if err_trial is not None:
        return err_trial
    if selected_trial is None:
        return None
    try:
        return int(selected_trial)
    except (ValueError, TypeError):
        return None


def report_status(report):
    if not report:
        return None
    if report.get("_error"):
        return "ERROR"
    return report.get("session_status") or "ERROR"


def phase_reports(report):
    phases = (report or {}).get("phases", {})
    if "post" not in phases:
        return [(None, report)]
    trials = report["trials"]
    return [
        (phase, {
            **report,
            **result,
            "trials": [t for t in trials if t.get("phase", "pre") == phase],
        })
        for phase, result in phases.items()
    ]


def report_statuses(report):
    return {report_status(view) for _, view in phase_reports(report)}


def filter_patient_indices(store, status_filter="ALL"):
    if not store:
        return []
    if not status_filter or status_filter == "ALL":
        return list(range(len(store)))
    return [i for i, r in enumerate(store) if status_filter in report_statuses(r)]


def step_patient(current_pidx, filtered_indices, delta):
    if not filtered_indices:
        return None
    if current_pidx not in filtered_indices:
        return filtered_indices[0] if delta >= 0 else filtered_indices[-1]
    pos = filtered_indices.index(current_pidx)
    new_pos = max(0, min(len(filtered_indices) - 1, pos + delta))
    return filtered_indices[new_pos]


def nav_button_states(current_pidx, filtered_indices):
    if not filtered_indices or current_pidx not in filtered_indices:
        return True, True
    pos = filtered_indices.index(current_pidx)
    return pos <= 0, pos >= len(filtered_indices) - 1


def visible_indices(report, trial_value):
    if trial_value == "all" or trial_value is None:
        return [t["trial_index"] for t in report["trials"]]
    return [int(trial_value)]
