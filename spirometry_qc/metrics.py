"""Tính metrics từng lần đo (giữ logic back-extrapolation từ app.js)."""

from .config import Config
from .signal_processing import (
    clean_flow_volume,
    clean_volume_time,
    interpolate_volume_at_time,
    savitzky_golay,
)


def compute_back_extrapolation(vt_smooth, fvc):
    """Tìm Time 0 bằng tiếp tuyến tại điểm dốc nhất; BEV = thể tích đã thở trước Time 0."""
    if not vt_smooth or len(vt_smooth) < 5 or not fvc:
        return {"t0": None, "bev": None, "valid": False}
    start_v = vt_smooth[0]["volume"]
    start_t = vt_smooth[0]["time"]
    early = [p for p in vt_smooth
             if p["time"] <= start_t + 0.5 or p["volume"] <= start_v + 0.25 * fvc]
    candidates = [p for p in early
                  if isinstance(p.get("d_volume_dt"), (int, float)) and p["d_volume_dt"] > 0]
    if not candidates:
        return {"t0": None, "bev": None, "valid": False}
    best = max(candidates, key=lambda p: p["d_volume_dt"])
    m = best["d_volume_dt"]
    if m <= 0:
        return {"t0": None, "bev": None, "valid": False}
    t0 = best["time"] - (best["volume"] - start_v) / m
    if t0 > start_t:
        v_at_t0 = interpolate_volume_at_time(
            [{"time": p["time"], "volume": p["volume"]} for p in vt_smooth], t0)
        bev = max(0.0, (v_at_t0 - start_v))
    else:
        bev = 0.0
    return {"t0": t0, "bev": bev, "max_slope": m, "valid": True}


def compute_plateau_delta(volume_time, t0, window_sec):
    if not volume_time:
        return None
    last = volume_time[-1]
    before = interpolate_volume_at_time(volume_time, max(t0, last["time"] - window_sec))
    return last["volume"] - before


def compute_trial_metrics(trial, config: Config):
    fv_raw = clean_flow_volume(trial.get("flow_volume_raw"))
    vt_raw = clean_volume_time(trial.get("volume_time_raw"))

    # Savitzky-Golay trên V-T để lấy đạo hàm (phục vụ back-extrapolation)
    if vt_raw:
        xs = [p["time"] for p in vt_raw]
        ys = [p["volume"] for p in vt_raw]
        _, deriv = savitzky_golay(xs, ys, config.sg_window, config.sg_poly)
        vt_smooth = [{**p, "d_volume_dt": deriv[i]} for i, p in enumerate(vt_raw)]
    else:
        vt_smooth = []

    fvc_vt = max((p["volume"] for p in vt_raw), default=None)
    fvc_fv = max((p["volume"] for p in fv_raw), default=None)
    fvc = fvc_vt if fvc_vt is not None else fvc_fv

    back = compute_back_extrapolation(vt_smooth, fvc) if (vt_smooth and fvc) else {"t0": 0, "bev": None, "valid": False}
    t0 = back["t0"] if back["valid"] and back["t0"] is not None else (vt_raw[0]["time"] if vt_raw else 0)

    baseline_v = interpolate_volume_at_time(vt_raw, t0) if vt_raw else 0
    fev1_abs = interpolate_volume_at_time(vt_raw, t0 + 1.0) if vt_raw else None
    fev1 = max(0.0, fev1_abs - baseline_v) if fev1_abs is not None else None
    fev1_fvc = (fev1 / fvc) if (fev1 is not None and fvc) else None
    pef = max((p["flow"] for p in fv_raw), default=None)
    fet = max(0.0, vt_raw[-1]["time"] - t0) if vt_raw else None
    plateau_delta = compute_plateau_delta(vt_raw, t0, config.plateau_window_sec) if vt_raw else None

    # FIVC: phần hít vào (flow âm) sau khi thở ra hết, nếu có trong đường flow-volume
    fivc = None
    insp = [abs(p["flow"]) for p in fv_raw if p["flow"] < 0]
    if insp:
        fivc = max(p["volume"] for p in fv_raw)  # ước lượng thô từ thể tích cực đại của vòng

    return {
        "fvc": fvc, "fev1": fev1, "fev1_fvc": fev1_fvc, "pef": pef, "fet": fet,
        "plateau_delta_1s": plateau_delta, "t0": t0, "bev": back["bev"], "fivc": fivc,
        "_fv": fv_raw, "_vt": vt_raw, "_vt_smooth": vt_smooth,
    }
