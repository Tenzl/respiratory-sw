"""Tính metrics từng lần đo (giữ logic back-extrapolation từ app.js)."""

from .config import Config
from .signal_processing import (
    clean_flow_volume,
    clean_volume_time,
    estimate_time_from_volume,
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


def compute_pef_back_extrapolation(vt, fv, fvc):
    if len(vt) < 5 or not fv or not fvc:
        return {"t0": None, "bev": None, "valid": False}
    peak = max(fv, key=lambda p: p["flow"])
    pef = peak["flow"]
    if pef <= 0:
        return {"t0": None, "bev": None, "valid": False}
    i = peak["sample_index"]
    start_v = vt[0]["volume"]
    if len(vt) == len(fv) and vt[i]["volume"] == peak["volume"]:
        peak_time, peak_volume = vt[i]["time"], vt[i]["volume"]
    else:
        peak_volume = peak["volume"] - fv[0]["volume"] + start_v
        if not start_v <= peak_volume <= fvc:
            return {"t0": None, "bev": None, "valid": False}
        peak_time = estimate_time_from_volume(vt, peak_volume)
    t0 = peak_time - (peak_volume - start_v) / pef
    bev = max(0.0, interpolate_volume_at_time(vt, t0) - start_v)
    return {"t0": t0, "bev": bev, "valid": True}


def compute_plateau_delta(volume_time, t0, window_sec):
    if not volume_time:
        return None
    last = volume_time[-1]
    before = interpolate_volume_at_time(volume_time, max(t0, last["time"] - window_sec))
    return last["volume"] - before


def _flow_at_volume(points, target, direction):
    for a, b in zip(points, points[1:]):
        span = direction * (b["volume"] - a["volume"])
        offset = direction * (target - a["volume"])
        if span > 0 and 0 <= offset <= span:
            return a["flow"] + (b["flow"] - a["flow"]) * offset / span
    return None


def _inspiratory_branch(fv, start):
    if start == len(fv) or start == 0:
        return []
    end = next((i for i in range(start, len(fv)) if fv[i]["flow"] >= 0), len(fv))
    branch = fv[start:end]
    if fv[start - 1]["flow"] == 0:
        branch = fv[start - 1:start] + branch
    if end < len(fv) and fv[end]["flow"] == 0:
        branch = branch + fv[end:end + 1]
    volumes = [p["volume"] for p in fv[start - 1:start] + branch]
    if volumes[-1] >= volumes[0] or any(b > a for a, b in zip(volumes, volumes[1:])):
        return []
    return branch


def _mid_expiratory_flow(vt, fvc):
    if len(vt) < 2 or not fvc or fvc <= 0:
        return None
    low = vt[0]["volume"] + 0.25 * fvc
    high = vt[0]["volume"] + 0.75 * fvc
    t_low, t_high = (_time_at_volume(vt, target) for target in (low, high))
    return 0.5 * fvc / (t_high - t_low) if t_low is not None and t_high is not None and t_high > t_low else None


def _time_at_volume(vt, target):
    for a, b in zip(vt, vt[1:]):
        span = b["volume"] - a["volume"]
        if span > 0 and a["volume"] <= target <= b["volume"]:
            fraction = (target - a["volume"]) / span
            return a["time"] + fraction * (b["time"] - a["time"])
    return None


def compute_trial_metrics(trial, config: Config):
    fv_raw = clean_flow_volume(trial.get("flow_volume_raw"))
    vt_raw = clean_volume_time(trial.get("volume_time_raw"))
    fv_exp = fv_raw
    fv_insp = []
    has_expiratory_flow = False
    for i, point in enumerate(fv_raw):
        has_expiratory_flow |= point["flow"] > 0
        if has_expiratory_flow and point["flow"] < 0 <= fv_raw[i - 1]["flow"]:
            fv_insp = _inspiratory_branch(fv_raw, i)
            if fv_insp:
                fv_exp = fv_raw[:i]
                break

    # Savitzky-Golay trên V-T để lấy đạo hàm (phục vụ back-extrapolation)
    if vt_raw:
        xs = [p["time"] for p in vt_raw]
        ys = [p["volume"] for p in vt_raw]
        _, deriv = savitzky_golay(xs, ys, config.sg_window, config.sg_poly)
        vt_smooth = [{**p, "d_volume_dt": deriv[i]} for i, p in enumerate(vt_raw)]
    else:
        vt_smooth = []

    fvc_vt = max((p["volume"] for p in vt_raw), default=None)
    fvc_fv = max((p["volume"] for p in fv_exp), default=None)
    fvc = fvc_vt if fvc_vt is not None else fvc_fv

    back = compute_pef_back_extrapolation(vt_raw, fv_exp, fvc)
    if not back["valid"]:
        back = compute_back_extrapolation(vt_smooth, fvc)
    t0 = back["t0"] if back["valid"] and back["t0"] is not None else (vt_raw[0]["time"] if vt_raw else 0)

    baseline_v = vt_raw[0]["volume"] if vt_raw else 0
    fev1_abs = interpolate_volume_at_time(vt_raw, t0 + 1.0) if vt_raw else None
    fev1 = max(0.0, fev1_abs - baseline_v) if fev1_abs is not None else None
    fev1_fvc = (fev1 / fvc) if (fev1 is not None and fvc) else None
    pef = max((p["flow"] for p in fv_exp), default=None)
    fet = max(0.0, vt_raw[-1]["time"] - t0) if vt_raw else None
    plateau_delta = compute_plateau_delta(vt_raw, t0, config.plateau_window_sec) if vt_raw else None

    # FIVC: phần hít vào (flow âm) sau khi thở ra hết, nếu có trong đường flow-volume
    fivc = None
    if fv_insp and fv_insp[0]["flow"] == fv_insp[-1]["flow"] == 0:
        fivc = fv_insp[0]["volume"] - fv_insp[-1]["volume"]
    target = fv_exp[0]["volume"] + fvc / 2 if fv_exp and fvc and fvc > 0 else None
    fef50 = _flow_at_volume(fv_exp, target, 1) if target is not None else None
    signed_fif50 = _flow_at_volume(fv_insp, target, -1) if target is not None else None
    fef50 = fef50 if fef50 is not None and fef50 > 0 else None
    fif50 = -signed_fif50 if signed_fif50 is not None and signed_fif50 < 0 else None

    return {
        "fvc": fvc, "fev1": fev1, "fev1_fvc": fev1_fvc, "pef": pef, "fet": fet,
        "plateau_delta_1s": plateau_delta, "t0": t0, "bev": back["bev"], "fivc": fivc,
        "fef25_75": _mid_expiratory_flow(vt_raw, fvc),
        "fef50": fef50, "fif50": fif50,
        "fef50_fif50": fef50 / fif50 if fef50 is not None and fif50 is not None else None,
        "has_inspiratory_branch": bool(fv_insp),
        "_fv": fv_raw, "_fv_exp": fv_exp, "_vt": vt_raw, "_vt_smooth": vt_smooth,
    }
