"""Helper xác định trial đang hiển thị và khoá định danh lỗi (dùng chung giữa các view)."""


def err_key(chart, label, trial_index):
    return f"{chart}|{label}|{trial_index}"


def visible_indices(report, trial_value):
    if trial_value == "all" or trial_value is None:
        return [t["trial_index"] for t in report["trials"]]
    return [int(trial_value)]
