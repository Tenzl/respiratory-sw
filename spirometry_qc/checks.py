"""Các tiêu chí chấp nhận ATS/ERS 2019 (chỉ giữ những rule thuộc Bảng 7).

Mỗi hàm `check_*` trả về một dict: `_ok(...)` nếu đạt, `_issue(...)` nếu vi phạm.
"""

from .config import Config
from .signal_processing import estimate_time_from_volume

EOFE_CRITERION = "EOFE"
EOFE_LABEL = "no plateau (EOFE not met)"


def _issue(label, severity, criterion=None, criterion_key=None, reason_key=None, reason_params=None, **kw):
    base = {"pass": False, "label": label, "criterion": criterion or label,
            "criterion_key": criterion_key or label,
            "reason_key": reason_key,
            "reason_params": reason_params or {},
            "severity": severity,
            "affects_fev1": False, "affects_fvc": False,
            "fev1_usable_false": False, "fvc_usable_false": False,
            "reject_trial": False, "reason": "",
            "chart": None,       # "flow-volume" | "volume-time" | None
            "region": None}      # {x_min, x_max, y_min, y_max} trong toạ độ dữ liệu
    base.update(kw)
    return base


def _ok(criterion, reason, criterion_key=None, reason_key=None, reason_params=None):
    """Tiêu chí ĐẠT, kèm lý do vì sao đạt."""
    return {"pass": True, "label": criterion, "criterion": criterion,
            "criterion_key": criterion_key or criterion,
            "reason_key": reason_key,
            "reason_params": reason_params or {},
            "severity": "ok", "reason": reason,
            "affects_fev1": False, "affects_fvc": False,
            "fev1_usable_false": False, "fvc_usable_false": False,
            "reject_trial": False, "chart": None, "region": None}


def _box(x_min, x_max, y_min, y_max):
    return {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max}


def check_missing_curves(metrics):
    if not metrics.get("_fv_exp", metrics["_fv"]) or not metrics["_vt"]:
        return _issue("missing curve", "critical", criterion="Đường cong",
                      criterion_key="curves", reason_key="missing_curve",
                      affects_fev1=True, affects_fvc=True,
                      fev1_usable_false=True, fvc_usable_false=True, reject_trial=True,
                      reason="Thiếu đường Flow-Volume hoặc Volume-Time.")
    return _ok("Đường cong", "Có đường Flow-Volume và Volume-Time.",
               criterion_key="curves", reason_key="curves_ok")


def check_bev(metrics, config: Config):
    """BEV phải < max(5% FVC, 0.100 L)."""
    if metrics["bev"] is None or metrics["fvc"] is None:
        return _ok("BEV", "Bỏ qua vì không tính được BEV.",
                   criterion_key="BEV", reason_key="bev_skipped")
    threshold = max(config.bev_percent_limit * metrics["fvc"], config.bev_absolute_limit)
    if metrics["bev"] <= threshold:
        return _ok("BEV",
                   f"BEV {metrics['bev']:.3f} L ≤ ngưỡng {threshold:.3f} L.",
                   criterion_key="BEV", reason_key="bev_ok",
                   reason_params={"bev": metrics["bev"], "threshold": threshold})
    t0 = metrics["t0"] or 0
    fvc = metrics["fvc"]
    return _issue("high BEV / bad start", "major", criterion="BEV",
                  criterion_key="BEV", reason_key="bev_high",
                  reason_params={"bev": metrics["bev"], "threshold": threshold},
                  affects_fev1=True, affects_fvc=True,
                  fev1_usable_false=True, fvc_usable_false=True,
                  chart="volume-time",
                  region=_box(max(0.0, t0 - 0.2), t0 + 1.0,
                              0.0, min(fvc, (metrics["bev"] or 0) + 0.4)),
                  reason=f"BEV {metrics['bev']:.3f} L > ngưỡng {threshold:.3f} L.")


def check_eofe(metrics, config: Config):
    """EOFE cho FVC: plateau (<0.025 L/1s) HOẶC FET>=15s.
    (Tiêu chí thứ 3 – FVC lặp lại – xử lý ở mức session.)"""
    plateau = metrics["plateau_delta_1s"]
    fet = metrics["fet"]
    has_plateau = plateau is not None and plateau < config.plateau_max_delta_l
    has_fet15 = fet is not None and fet >= config.fet_eofe_sec
    if has_plateau:
        return _ok(EOFE_CRITERION,
                   f"Thể tích thay đổi trong giây cuối {plateau:.3f} L < {config.plateau_max_delta_l} L.",
                   criterion_key="EOFE", reason_key="eofe_plateau_ok",
                   reason_params={"delta": plateau, "limit": config.plateau_max_delta_l})
    if has_fet15:
        return _ok(EOFE_CRITERION,
                   f"FET {fet:.1f} s ≥ {config.fet_eofe_sec:.0f} s.",
                   criterion_key="EOFE", reason_key="eofe_fet_ok",
                   reason_params={"fet": fet, "limit": config.fet_eofe_sec})
    vt = metrics["_vt"]
    last = vt[-1] if vt else {"time": 0, "volume": metrics["fvc"] or 0}
    delta = plateau if plateau is not None else 0.0
    return _issue(EOFE_LABEL, "major", criterion=EOFE_CRITERION,
                  criterion_key="EOFE", reason_key="eofe_not_met",
                  reason_params={
                      "delta": plateau,
                      "fet": fet,
                      "delta_limit": config.plateau_max_delta_l,
                      "fet_limit": config.fet_eofe_sec,
                  },
                  affects_fvc=True, fvc_usable_false=False,  # vẫn có thể usable, chờ tiêu chí #3
                  chart="volume-time",
                  region=_box(max(0.0, last["time"] - config.plateau_window_sec), last["time"],
                              max(0.0, last["volume"] - abs(delta) - 0.08), last["volume"] + 0.08),
                  reason=(f"Thể tích thay đổi trong giây cuối "
                          f"{(plateau if plateau is not None else float('nan')):.3f} L. "
                          f"FET {(fet if fet is not None else float('nan')):.1f} s. "
                          f"Để đạt EOFE, thể tích phải thay đổi < {config.plateau_max_delta_l} L "
                          f"trong giây cuối hoặc FET ≥ {config.fet_eofe_sec:g} s."))


def check_fivc(metrics, config: Config):
    """Nếu hít vào sau EOFE > FVC: FIVC - FVC phải < max(5% FVC, 0.100 L)."""
    fivc, fvc = metrics["fivc"], metrics["fvc"]
    if fivc is None or fvc is None:
        return _ok("FIVC", "Không bắt buộc kiểm tra khi thiếu nhánh hít vào.",
                   criterion_key="FIVC", reason_key="fivc_skipped")
    if fivc <= fvc:
        return _ok("FIVC",
                   f"FIVC {fivc:.3f} L ≤ FVC {fvc:.3f} L. Đạt tiêu chí.",
                   criterion_key="FIVC", reason_key="fivc_le_fvc",
                   reason_params={"fivc": fivc, "fvc": fvc})
    limit = max(config.fivc_percent_limit * fvc, config.fivc_absolute_limit)
    if (fivc - fvc) < limit:
        return _ok("FIVC",
                   f"FIVC − FVC {fivc - fvc:.3f} L < ngưỡng {limit:.3f} L.",
                   criterion_key="FIVC", reason_key="fivc_diff_ok",
                   reason_params={"diff": fivc - fvc, "limit": limit})
    return _issue("incomplete inspiration (FIVC>FVC)", "major", criterion="FIVC",
                  criterion_key="FIVC", reason_key="fivc_exceeded",
                  reason_params={"diff": fivc - fvc, "limit": limit},
                  affects_fev1=True, affects_fvc=True,
                  chart="flow-volume",
                  region=_box(max(0.0, fvc - 0.3), fivc + 0.1, -1.0, 1.0),
                  reason=f"FIVC − FVC = {(fivc - fvc):.3f} L ≥ {limit:.3f} L. Lần đo bắt đầu dưới TLC.")


def _expiratory_flow_volume(fv):
    """Lấy đoạn thở ra: từ đầu tới khi flow về ~0 sau PEF."""
    if not fv:
        return []
    peak = max(p["flow"] for p in fv)
    peak_idx = next(i for i, p in enumerate(fv) if p["flow"] == peak)
    end_idx = len(fv) - 1
    for i in range(peak_idx + 3, len(fv)):
        if fv[i]["flow"] <= 0.05:
            end_idx = i
            break
    return fv[:end_idx + 1]


def check_cough_first_second(metrics):
    """Ho trong giây đầu -> FEV1 không chấp nhận và không dùng được."""
    fv = metrics.get("_fv_exp", metrics["_fv"])
    vt = metrics["_vt"]
    exp = _expiratory_flow_volume(fv)
    if len(exp) < 8:
        return _ok("Ho giây đầu", "Bỏ qua vì thiếu dữ liệu thở ra.",
                   criterion_key="cough_first_second", reason_key="cough_skipped")
    peak = max(p["flow"] for p in exp)
    peak_idx = next(i for i, p in enumerate(exp) if p["flow"] == peak)
    fvc = max(p["volume"] for p in exp)
    for i in range(3, len(exp) - 3):
        if i <= peak_idx + 5 or exp[i]["volume"] < 0.18 * fvc:
            continue
        prev, curr, nxt = exp[i - 1]["flow"], exp[i]["flow"], exp[i + 1]["flow"]
        cough_like = curr > 1.0 and (abs(nxt - prev) > 1.8 or (prev - curr) > 1.2 or (nxt - curr) > 1.2)
        if cough_like:
            raw_t = estimate_time_from_volume(vt, exp[i]["volume"])
            corr_t = None if raw_t is None else raw_t - (metrics["t0"] or 0)
            in_first_sec = corr_t is not None and corr_t <= 1.0
            w = exp[max(0, i - 5):min(len(exp), i + 6)]
            xs = [p["volume"] for p in w]
            ys = [p["flow"] for p in w]
            x, y = exp[i]["volume"], curr
            dx, dy = (max(xs) - min(xs)) / 2 + 0.1, (max(ys) - min(ys)) / 2 + 0.5
            region = _box(x - dx, x + dx, y - dy, y + dy)
            if in_first_sec:
                return _issue("cough in first second", "critical", criterion="Ho giây đầu",
                              criterion_key="cough_first_second", reason_key="cough_first_sec",
                              affects_fev1=True, fev1_usable_false=True,
                              chart="flow-volume", region=region,
                              reason="Có dấu hiệu ho trong giây đầu. FEV1 không dùng được.")
            # Ho sau giây đầu: theo ATS không loại FEV1, chỉ ghi nhận
            return _issue("cough after first second", "major", criterion="Ho giây đầu",
                          criterion_key="cough_first_second", reason_key="cough_after_first_sec",
                          affects_fev1=False, affects_fvc=False,
                          chart="flow-volume", region=region,
                          reason="Có dấu hiệu ho sau giây đầu. FEV1 vẫn có thể dùng được.")
    return _ok("Ho giây đầu", "Không thấy dấu hiệu ho trên đường thở ra.",
               criterion_key="cough_first_second", reason_key="cough_ok")


def check_glottic_closure(metrics):
    """Đóng thanh môn: flow đột ngột về ~0. Trong giây đầu -> loại cả FEV1 và FVC."""
    fv = metrics.get("_fv_exp", metrics["_fv"])
    vt = metrics["_vt"]
    exp = _expiratory_flow_volume(fv)
    if len(exp) < 8:
        return _ok("Đóng thanh môn", "Bỏ qua vì thiếu dữ liệu thở ra.",
                   criterion_key="glottic_closure", reason_key="glottic_skipped")
    for i in range(3, len(exp) - 3):
        prev = exp[i - 1]["flow"]
        curr = exp[i]["flow"]
        after = [abs(exp[j]["flow"]) for j in range(i, min(i + 5, len(exp)))]
        sudden = prev > 1.5 and abs(curr) < 0.2 and all(f < 0.35 for f in after)
        if sudden:
            raw_t = estimate_time_from_volume(vt, exp[i]["volume"])
            corr_t = None if raw_t is None else raw_t - (metrics["t0"] or 0)
            in_first_sec = corr_t is not None and corr_t <= 1.0
            return _issue("glottic closure", "critical", criterion="Đóng thanh môn",
                          criterion_key="glottic_closure", reason_key="glottic_closure",
                          affects_fev1=in_first_sec, affects_fvc=True,
                          fev1_usable_false=in_first_sec, fvc_usable_false=True,
                          reject_trial=in_first_sec,
                          chart="flow-volume",
                          region=_box(exp[i]["volume"] - 0.3, exp[i]["volume"] + 0.3,
                                      curr - (prev + 1) / 2, curr + (prev + 1) / 2),
                          reason="Lưu lượng đột ngột về 0. Nghi đóng thanh môn.")
    return _ok("Đóng thanh môn", "Không thấy lưu lượng đột ngột về 0.",
               criterion_key="glottic_closure", reason_key="glottic_ok")


def check_metric_consistency(metrics):
    """Sanity: FEV1 không thể > FVC."""
    fev1, fvc = metrics["fev1"], metrics["fvc"]
    if fev1 is not None and fvc is not None and fev1 > fvc + 0.001:
        return _issue("FEV1 > FVC", "critical", criterion="FEV1 ≤ FVC",
                      criterion_key="fev1_le_fvc", reason_key="fev1_gt_fvc",
                      affects_fev1=True, affects_fvc=True,
                      fev1_usable_false=True, fvc_usable_false=True, reject_trial=True,
                      reason="FEV1 > FVC. Kiểm tra cách đọc dữ liệu, cách ghép đường cong và cảm biến.")
    if fev1 is None or fvc is None:
        return _ok("FEV1 ≤ FVC", "Bỏ qua vì thiếu FEV1 hoặc FVC.",
                   criterion_key="fev1_le_fvc", reason_key="consistency_skipped")
    return _ok("FEV1 ≤ FVC", f"FEV1 {fev1:.3f} L ≤ FVC {fvc:.3f} L.",
               criterion_key="fev1_le_fvc", reason_key="consistency_ok",
               reason_params={"fev1": fev1, "fvc": fvc})
