"""Các tiêu chí chấp nhận ATS/ERS 2019 (chỉ giữ những rule thuộc Bảng 7).

Mỗi hàm `check_*` trả về một dict: `_ok(...)` nếu đạt, `_issue(...)` nếu vi phạm.
"""

from .config import Config
from .signal_processing import estimate_time_from_volume

EOFE_CRITERION = "EOFE (kết thúc thở ra)"
EOFE_LABEL = "no plateau (EOFE not met)"


def _issue(label, severity, criterion=None, **kw):
    base = {"pass": False, "label": label, "criterion": criterion or label,
            "severity": severity,
            "affects_fev1": False, "affects_fvc": False,
            "fev1_usable_false": False, "fvc_usable_false": False,
            "reject_trial": False, "reason": "",
            "chart": None,       # "flow-volume" | "volume-time" | None
            "region": None}      # {x_min, x_max, y_min, y_max} trong toạ độ dữ liệu
    base.update(kw)
    return base


def _ok(criterion, reason):
    """Tiêu chí ĐẠT, kèm lý do vì sao đạt."""
    return {"pass": True, "label": criterion, "criterion": criterion,
            "severity": "ok", "reason": reason,
            "affects_fev1": False, "affects_fvc": False,
            "fev1_usable_false": False, "fvc_usable_false": False,
            "reject_trial": False, "chart": None, "region": None}


def _box(x_min, x_max, y_min, y_max):
    return {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max}


def check_missing_curves(metrics):
    if not metrics["_fv"] or not metrics["_vt"]:
        return _issue("missing curve", "critical", criterion="Đủ đường cong",
                      affects_fev1=True, affects_fvc=True,
                      fev1_usable_false=True, fvc_usable_false=True, reject_trial=True,
                      reason="Thiếu đường Flow-Volume hoặc Volume-Time.")
    return _ok("Đủ đường cong", "Có đủ cả đường Flow-Volume và Volume-Time.")


def check_bev(metrics, config: Config):
    """BEV phải < max(5% FVC, 0.100 L)."""
    if metrics["bev"] is None or metrics["fvc"] is None:
        return _ok("BEV (khởi đầu)", "Không tính được BEV — bỏ qua tiêu chí này.")
    threshold = max(config.bev_percent_limit * metrics["fvc"], config.bev_absolute_limit)
    if metrics["bev"] <= threshold:
        return _ok("BEV (khởi đầu)",
                   f"BEV {metrics['bev']:.3f} L ≤ ngưỡng {threshold:.3f} L → khởi đầu tốt.")
    t0 = metrics["t0"] or 0
    fvc = metrics["fvc"]
    return _issue("high BEV / bad start", "major", criterion="BEV (khởi đầu)",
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
                   f"Đạt plateau: Δthể tích 1s cuối {plateau:.3f} L < {config.plateau_max_delta_l} L.")
    if has_fet15:
        return _ok(EOFE_CRITERION,
                   f"FET {fet:.1f}s ≥ {config.fet_eofe_sec:.0f}s.")
    vt = metrics["_vt"]
    last = vt[-1] if vt else {"time": 0, "volume": metrics["fvc"] or 0}
    delta = plateau if plateau is not None else 0.0
    return _issue(EOFE_LABEL, "major", criterion=EOFE_CRITERION,
                  affects_fvc=True, fvc_usable_false=False,  # vẫn có thể usable, chờ tiêu chí #3
                  chart="volume-time",
                  region=_box(max(0.0, last["time"] - config.plateau_window_sec), last["time"],
                              max(0.0, last["volume"] - abs(delta) - 0.08), last["volume"] + 0.08),
                  reason=(f"Không đạt EOFE: Δthể tích 1s cuối = "
                          f"{(plateau if plateau is not None else float('nan')):.3f} L "
                          f"(cần <{config.plateau_max_delta_l}) và FET = "
                          f"{(fet if fet is not None else float('nan')):.1f}s (cần >=15s)."))


def check_fivc(metrics, config: Config):
    """Nếu hít vào sau EOFE > FVC: FIVC - FVC phải < max(5% FVC, 0.100 L)."""
    fivc, fvc = metrics["fivc"], metrics["fvc"]
    if fivc is None or fvc is None:
        return _ok("FIVC (hít vào lại)", "Không có nhánh hít vào để kiểm tra — không bắt buộc.")
    if fivc <= fvc:
        return _ok("FIVC (hít vào lại)",
                   f"FIVC {fivc:.3f} L ≤ FVC {fvc:.3f} L → không cần kiểm tra (vẫn đạt).")
    limit = max(config.fivc_percent_limit * fvc, config.fivc_absolute_limit)
    if (fivc - fvc) < limit:
        return _ok("FIVC (hít vào lại)",
                   f"FIVC−FVC {fivc - fvc:.3f} L < ngưỡng {limit:.3f} L.")
    return _issue("incomplete inspiration (FIVC>FVC)", "major", criterion="FIVC (hít vào lại)",
                  affects_fev1=True, affects_fvc=True,
                  chart="flow-volume",
                  region=_box(max(0.0, fvc - 0.3), fivc + 0.1, -1.0, 1.0),
                  reason=f"FIVC - FVC = {(fivc - fvc):.3f} L > {limit:.3f} L; không bắt đầu từ TLC.")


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
    fv = metrics["_fv"]
    vt = metrics["_vt"]
    exp = _expiratory_flow_volume(fv)
    if len(exp) < 8:
        return _ok("Ho giây đầu", "Không đủ dữ liệu thì thở ra để xét — bỏ qua.")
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
            region = _box(min(xs) - 0.1, max(xs) + 0.1, min(ys) - 0.5, max(ys) + 0.5)
            if in_first_sec:
                return _issue("cough in first second", "critical", criterion="Ho giây đầu",
                              affects_fev1=True, fev1_usable_false=True,
                              chart="flow-volume", region=region,
                              reason="Phát hiện ho trong giây đầu; FEV1 không dùng được.")
            # Ho sau giây đầu: theo ATS không loại FEV1, chỉ ghi nhận
            return _issue("cough after first second", "major", criterion="Ho giây đầu",
                          affects_fev1=False, affects_fvc=False,
                          chart="flow-volume", region=region,
                          reason="Phát hiện ho sau giây đầu; FEV1 vẫn có thể dùng được.")
    return _ok("Ho giây đầu", "Không phát hiện dạng ho bất thường trên đường thở ra.")


def check_glottic_closure(metrics):
    """Đóng thanh môn: flow đột ngột về ~0. Trong giây đầu -> loại cả FEV1 và FVC."""
    fv = metrics["_fv"]
    vt = metrics["_vt"]
    exp = _expiratory_flow_volume(fv)
    if len(exp) < 8:
        return _ok("Đóng thanh môn", "Không đủ dữ liệu thì thở ra để xét — bỏ qua.")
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
                          affects_fev1=in_first_sec, affects_fvc=True,
                          fev1_usable_false=in_first_sec, fvc_usable_false=True,
                          reject_trial=in_first_sec,
                          chart="flow-volume",
                          region=_box(max(0.0, exp[i]["volume"] - 0.2), exp[i]["volume"] + 0.4,
                                      -0.5, prev + 0.5),
                          reason="Flow đột ngột về 0 — nghi đóng thanh môn.")
    return _ok("Đóng thanh môn", "Không thấy lưu lượng đột ngột về 0.")


def check_metric_consistency(metrics):
    """Sanity: FEV1 không thể > FVC."""
    fev1, fvc = metrics["fev1"], metrics["fvc"]
    if fev1 is not None and fvc is not None and fev1 > fvc + 0.001:
        return _issue("FEV1 > FVC", "critical", criterion="FEV1 ≤ FVC",
                      affects_fev1=True, affects_fvc=True,
                      fev1_usable_false=True, fvc_usable_false=True, reject_trial=True,
                      reason="FEV1 > FVC — kiểm tra parsing / ghép cặp đường / cảm biến.")
    if fev1 is None or fvc is None:
        return _ok("FEV1 ≤ FVC", "Thiếu FEV1 hoặc FVC — bỏ qua kiểm tra nhất quán.")
    return _ok("FEV1 ≤ FVC", f"FEV1 {fev1:.3f} L ≤ FVC {fvc:.3f} L — hợp lệ.")
