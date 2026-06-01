"""
Spirometry Quality Control – ATS/ERS 2019
==========================================

Chuyển từ app.js sang Python.

- GIỮ LẠI: toàn bộ cách đọc / parse dữ liệu thô (header bệnh nhân + các group "x@y")
  và phần tính metrics (back-extrapolation, FEV1, FVC, PEF, FET, plateau).
- ĐÃ BỎ (không thuộc tiêu chí chấp nhận của ATS): sputum vibration, variable flow,
  flow plateau, low PEF/FEV1, suspected cough/notch/burst, suspected air leak,
  mouthpiece-obstruction heuristic, inspiration-during-expiration, bronchospasm.
- ĐÃ SỬA cho thống nhất ATS/ERS 2019:
    * Bỏ yêu cầu FET tối thiểu (3s/6s) — ATS 2019 không còn dùng. FET chỉ còn là
      1 trong 3 tiêu chí EOFE (>=15s).
    * BEV: ngưỡng = max(5% * FVC, 0.100 L).
    * EOFE (chỉ cho FVC): plateau (<0.025 L trong 1s cuối) HOẶC FET>=15s
      HOẶC FVC >= (FVC lớn nhất trước đó - dung sai lặp lại).
    * Dung sai lặp lại theo tuổi: >6 tuổi = 0.150 L; <=6 tuổi = max(0.100 L, 10%).
    * Phân độ Bảng 10 đúng theo tuổi (A/B/C/D/E/U/F).

Tham chiếu: Graham BL, et al. Standardization of Spirometry 2019 Update.
ATS/ERS Technical Statement. Am J Respir Crit Care Med 2019;200(8):e70-e88.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field, asdict
from typing import Optional

# =============================================================================
# CẤU HÌNH CHUẨN ATS/ERS 2019 (cố định)
# =============================================================================

@dataclass
class Config:
    bev_percent_limit: float = 0.05      # BEV < 5% FVC ...
    bev_absolute_limit: float = 0.100    # ... hoặc 0.100 L, lấy lớn hơn
    plateau_window_sec: float = 1.0      # cửa sổ kiểm tra plateau
    plateau_max_delta_l: float = 0.025   # plateau: < 0.025 L trong 1 s cuối
    fet_eofe_sec: float = 15.0           # EOFE thay thế: FET >= 15 s
    fivc_percent_limit: float = 0.05     # FIVC - FVC < 5% FVC ...
    fivc_absolute_limit: float = 0.100   # ... hoặc 0.100 L, lấy lớn hơn
    min_acceptable_trials: int = 3
    max_maneuvers: int = 8
    pass_level: str = "AB"               # "AB" hoặc "ABC"
    sg_window: int = 7                   # Savitzky-Golay (để lấy đạo hàm V-T)
    sg_poly: int = 2


def repeatability_tolerance(age: Optional[float], largest_value: float) -> float:
    """Dung sai lặp lại theo tuổi (ATS 2019)."""
    if age is not None and age <= 6:
        return max(0.100, 0.10 * (largest_value or 0.0))
    return 0.150


def _sanitize(obj):
    """Đệ quy thay NaN/inf -> None để JSON (dcc.Store) luôn hợp lệ."""
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj


# =============================================================================
# PHẦN ĐỌC / PARSE DỮ LIỆU  (giữ nguyên logic từ app.js)
# =============================================================================

_SEX_TOKENS = {"Male", "Female", "M", "F", "Nam", "Nữ", "Nu"}


def tokenize_raw(raw: str) -> list[str]:
    normalized = str(raw).replace("\r", ",").replace("\n", ",")
    return [t.strip() for t in normalized.split(",") if t.strip() != ""]


def _to_number(token: Optional[str]) -> Optional[float]:
    if token is None:
        return None
    try:
        return float(token)
    except (ValueError, TypeError):
        return None


def is_patient_header_at(tokens: list[str], index: int) -> bool:
    """Header bệnh nhân = age, height, id, sex, '---'."""
    if index + 4 >= len(tokens):
        return False
    age = _to_number(tokens[index])
    height = _to_number(tokens[index + 1])
    pid = tokens[index + 2]
    sex = tokens[index + 3]
    sep = tokens[index + 4]
    sex_ok = sex in _SEX_TOKENS
    return (
        age is not None and 0 <= age <= 120
        and height is not None and 50 <= height <= 250
        and bool(pid) and "@" not in str(pid)
        and sex_ok and sep == "---"
    )


def parse_one_raw_group(tokens: list[str], start_index: int):
    """1 group = N rồi N token dạng 'x@y' (giá trị /100)."""
    try:
        n = int(tokens[start_index])
    except (ValueError, IndexError):
        return None
    if n <= 0:
        return None
    if start_index + 1 >= len(tokens) or "@" not in tokens[start_index + 1]:
        return None

    points = []
    consumed = 0
    j = start_index + 1
    while j < len(tokens) and consumed < n:
        token = tokens[j]
        if not token or "@" not in token:
            break
        parts = token.split("@")
        raw_x = _to_number(parts[0])
        raw_y = _to_number(parts[1]) if len(parts) > 1 else None
        if raw_x is not None and raw_y is not None:
            points.append({"x": raw_x / 100.0, "y": raw_y / 100.0, "sample_index": consumed})
        consumed += 1
        j += 1

    if not points:
        return None
    return {"group": {"count": n, "points": points}, "next_index": j}


def _patient_key(p: dict) -> str:
    return f"{p.get('id')}|{p.get('sex')}|{p.get('age')}|{p.get('height_cm')}"


def parse_multiple_patient_sessions(raw: str) -> list[dict]:
    tokens = tokenize_raw(raw)
    sessions = []
    current_patient = None
    current_groups: list[dict] = []

    def finalize():
        nonlocal current_patient, current_groups
        if not current_patient or not current_groups:
            return
        s = build_patient_session_from_groups(current_patient, current_groups)
        if s["trials"]:
            sessions.append(s)

    i = 0
    while i < len(tokens):
        if is_patient_header_at(tokens, i):
            header = {
                "age": _to_number(tokens[i]),
                "height_cm": _to_number(tokens[i + 1]),
                "id": tokens[i + 2],
                "sex": tokens[i + 3],
            }
            if current_patient is None:
                current_patient = header
            elif _patient_key(header) != _patient_key(current_patient):
                finalize()
                current_patient = header
                current_groups = []
            i += 5
            continue

        parsed = parse_one_raw_group(tokens, i)
        if parsed:
            if current_patient is None:
                current_patient = {"age": None, "height_cm": None, "id": "Unknown", "sex": "Unknown"}
            current_groups.append(parsed["group"])
            i = parsed["next_index"]
            continue
        i += 1

    finalize()
    return sessions


def build_patient_session_from_groups(patient: dict, groups: list[dict]) -> dict:
    """Mỗi block 6 group = 3 đường Flow-Volume + 3 đường Volume-Time.
    Block 0 = pre (trước thuốc), block 1 = post (sau thuốc)."""
    PHASE_SHORT = ["Pre", "Post"]
    trials = []
    max_blocks = min(2, len(groups) // 6)
    for block in range(max_blocks):
        base = block * 6
        phase_short = PHASE_SHORT[block] if block < len(PHASE_SHORT) else f"Set{block + 1}"
        for k in range(3):
            fv_group = groups[base + k] if base + k < len(groups) else None
            vt_group = groups[base + 3 + k] if base + 3 + k < len(groups) else None
            if not fv_group and not vt_group:
                continue
            fv = (
                [{"sample_index": idx, "volume": p["x"], "flow": p["y"]}
                 for idx, p in enumerate(fv_group["points"])]
                if fv_group else []
            )
            vt = (
                [{"sample_index": idx, "time": p["x"], "volume": p["y"]}
                 for idx, p in enumerate(vt_group["points"])]
                if vt_group else []
            )
            trials.append({
                "index": len(trials),
                "flow_volume_raw": fv,
                "volume_time_raw": vt,
                "phase": "pre" if block == 0 else "post",
                "phase_short": phase_short,
                "trial_in_phase": k,
                "display_name": f"{phase_short} {k + 1}",
            })
    return {"patient": patient, "groups": groups,
            "label": f"Bệnh nhân {patient.get('id', 'Unknown')} - {len(trials)}/6 lần đo",
            "trials": trials}


# =============================================================================
# HÀM TÍN HIỆU PHỤ TRỢ (cho metrics)
# =============================================================================

def clean_flow_volume(points):
    out = [p for p in (points or [])
           if isinstance(p.get("volume"), (int, float)) and isinstance(p.get("flow"), (int, float))]
    for idx, p in enumerate(out):
        p["sample_index"] = idx
    return out


def clean_volume_time(points):
    pts = [p for p in (points or [])
           if isinstance(p.get("time"), (int, float)) and isinstance(p.get("volume"), (int, float))]
    pts.sort(key=lambda p: p["time"])
    out = []
    for p in pts:
        if not out or abs(out[-1]["time"] - p["time"]) > 1e-9:
            out.append({**p, "sample_index": len(out)})
    return out


def _poly_least_squares(xs, ys, order):
    """Trả về hệ số [a0, a1, ...] của đa thức bậc `order` (a0 = giá trị, a1 = đạo hàm tại tâm)."""
    m = order + 1
    A = [[sum(x ** (r + c) for x in xs) for c in range(m)] for r in range(m)]
    b = [sum(ys[i] * (xs[i] ** r) for i in range(len(xs))) for r in range(m)]
    return _solve_linear(A, b) or [0.0] * m


def _solve_linear(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for i in range(n):
        max_row = max(range(i, n), key=lambda k: abs(M[k][i]))
        M[i], M[max_row] = M[max_row], M[i]
        pivot = M[i][i]
        if abs(pivot) < 1e-12:
            return None
        M[i] = [v / pivot for v in M[i]]
        for k in range(n):
            if k != i:
                factor = M[k][i]
                M[k] = [M[k][j] - factor * M[i][j] for j in range(n + 1)]
    return [M[i][n] for i in range(n)]


def savitzky_golay(x, y, window_length, poly_order):
    """SG sliding-window: trả về (smooth, deriv) – deriv là dy/dx tại mỗi điểm."""
    n = len(y)
    if n == 0:
        return [], []
    w = min(window_length, n if n % 2 == 1 else n - 1)
    if w < poly_order + 2:
        w = min(n, poly_order + 2)
    if w % 2 == 0:
        w -= 1
    if w < 3:
        return list(y), [0.0] * n
    half = w // 2
    smooth, deriv = [], []
    for i in range(n):
        start = max(0, i - half)
        end = min(n - 1, i + half)
        while end - start + 1 < w:
            if start > 0:
                start -= 1
            elif end < n - 1:
                end += 1
            else:
                break
        center = x[i]
        xs = [x[j] - center for j in range(start, end + 1)]
        ys = [y[j] for j in range(start, end + 1)]
        coeff = _poly_least_squares(xs, ys, min(poly_order, len(xs) - 1))
        smooth.append(coeff[0] if len(coeff) > 0 else y[i])
        deriv.append(coeff[1] if len(coeff) > 1 else 0.0)
    return smooth, deriv


def interpolate_volume_at_time(volume_time, target_time):
    if not volume_time:
        return None
    pts = sorted(volume_time, key=lambda p: p["time"])
    if target_time <= pts[0]["time"]:
        return pts[0]["volume"]
    for i in range(1, len(pts)):
        prev, curr = pts[i - 1], pts[i]
        if curr["time"] >= target_time:
            t = (target_time - prev["time"]) / max(curr["time"] - prev["time"], 1e-4)
            return prev["volume"] + t * (curr["volume"] - prev["volume"])
    return pts[-1]["volume"]


def estimate_time_from_volume(volume_time, target_volume):
    if not volume_time:
        return None
    pts = sorted(volume_time, key=lambda p: p["volume"])
    if target_volume <= pts[0]["volume"]:
        return pts[0]["time"]
    for i in range(1, len(pts)):
        prev, curr = pts[i - 1], pts[i]
        if curr["volume"] >= target_volume:
            t = (target_volume - prev["volume"]) / max(curr["volume"] - prev["volume"], 1e-4)
            return prev["time"] + t * (curr["time"] - prev["time"])
    return pts[-1]["time"]


# =============================================================================
# TÍNH METRICS  (giữ logic back-extrapolation từ app.js)
# =============================================================================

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


# =============================================================================
# CÁC TIÊU CHÍ ATS/ERS 2019  (chỉ giữ những rule thuộc Bảng 7)
# =============================================================================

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
        return _ok("EOFE (kết thúc thở ra)",
                   f"Đạt plateau: Δthể tích 1s cuối {plateau:.3f} L < {config.plateau_max_delta_l} L.")
    if has_fet15:
        return _ok("EOFE (kết thúc thở ra)",
                   f"FET {fet:.1f}s ≥ {config.fet_eofe_sec:.0f}s.")
    vt = metrics["_vt"]
    last = vt[-1] if vt else {"time": 0, "volume": metrics["fvc"] or 0}
    delta = plateau if plateau is not None else 0.0
    return _issue("no plateau (EOFE not met)", "major", criterion="EOFE (kết thúc thở ra)",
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


# =============================================================================
# PHÂN LOẠI ACCEPTABLE / USABLE  (Bảng 7)
# =============================================================================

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
            "pass": bool(r.get("pass")),
            "reason": r.get("reason", ""),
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
        "display_name": metrics.get("_display_name", f"Trial {metrics.get('_index', 0) + 1}"),
        "phase": metrics.get("_phase", "pre"),
        "metrics": {k: v for k, v in metrics.items() if not k.startswith("_")},
        "flow_volume": metrics["_fv"],
        "volume_time": metrics["_vt"],
        "fev1": {"value": metrics["fev1"], "acceptable": fev1_acceptable, "usable": fev1_usable},
        "fvc": {"value": metrics["fvc"], "acceptable": fvc_acceptable, "usable": fvc_usable},
        "rejected": rejected,
        "checks": all_checks,
        "errors": [{"label": e["label"], "reason": e["reason"],
                    "severity": e["severity"], "chart": e["chart"], "region": e["region"]}
                   for e in errors],
        "warnings": [{"label": w["label"], "reason": w["reason"],
                      "severity": w["severity"], "chart": w["chart"], "region": w["region"]}
                     for w in warnings],
    }


# =============================================================================
# PHÂN ĐỘ CHẤT LƯỢNG  (Bảng 10 ATS/ERS 2019)
# =============================================================================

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
        rec = "Hô hấp đồ đạt chuẩn. Có thể chuyển sang diễn giải (GLI)."
    elif grades["fev1"]["grade"] in any_usable and grades["fvc"]["grade"] in any_usable:
        status = "USABLE_WITH_CAUTION"
        rec = "Một số chỉ số có thể dùng thận trọng. Kiểm tra FEV1/FVC usable trước khi diễn giải."
    else:
        status = "NEED_REPEAT"
        rec = "Chưa đạt chuẩn. Cần đo lại hoặc kiểm tra lỗi kỹ thuật."
    return {"session_status": status, "recommendation": rec}


# =============================================================================
# CHẠY QC
# =============================================================================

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

    # B2: EOFE tiêu chí #3 — FVC lặp lại được.
    # Nếu FVC của lần đo (không plateau, FET<15) >= (FVC lớn nhất - dung sai) thì
    # vẫn coi như đạt EOFE -> phục hồi acceptable cho FVC (nếu không có lỗi khác).
    acceptable_or_close = [m["fvc"] for m in metrics_list if isinstance(m["fvc"], (int, float))]
    if acceptable_or_close:
        max_fvc = max(acceptable_or_close)
        tol = repeatability_tolerance(age, max_fvc)
        for m, rep in zip(metrics_list, trial_reports):
            only_eofe_issue = (
                not rep["fvc"]["acceptable"]
                and not rep["rejected"]
                and all(e["label"].startswith("no plateau") for e in rep["errors"]
                        if e["label"] in ("no plateau (EOFE not met)",))
                and any(e["label"] == "no plateau (EOFE not met)" for e in rep["errors"])
                and len([e for e in rep["errors"]
                         if e["label"] != "no plateau (EOFE not met)"]) == 0
            )
            if only_eofe_issue and isinstance(m["fvc"], (int, float)) and m["fvc"] >= (max_fvc - tol):
                rep["fvc"]["acceptable"] = True
                rep["errors"] = [e for e in rep["errors"] if e["label"] != "no plateau (EOFE not met)"]
                for c in rep.get("checks", []):
                    if c["criterion"] == "EOFE (kết thúc thở ra)":
                        c["pass"] = True
                        c["severity"] = "ok"
                        c["reason"] = ("Đạt EOFE qua tiêu chí #3: FVC nằm trong dung sai lặp lại "
                                       "của FVC lớn nhất.")
                rep["warnings"].append({
                    "label": "EOFE by repeatability",
                    "reason": "Không có plateau/FET<15s nhưng FVC lặp lại được -> đạt EOFE (tiêu chí #3).",
                    "severity": "warning", "chart": None, "region": None
                })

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
            "fvc": max((t["fvc"]["value"] for t in trial_reports
                        if t["fvc"]["acceptable"] and isinstance(t["fvc"]["value"], (int, float))),
                       default=None),
            "fev1": max((t["fev1"]["value"] for t in trial_reports
                         if t["fev1"]["acceptable"] and isinstance(t["fev1"]["value"], (int, float))),
                        default=None),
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


# =============================================================================
# CLI
# =============================================================================

if __name__ == "__main__":
    # Đọc raw từ file (đối số 1) hoặc từ stdin.
    if len(sys.argv) > 1:
        with open(sys.argv[1], "r", encoding="utf-8") as f:
            raw_data = f.read()
    else:
        raw_data = sys.stdin.read()

    reports = run_all_patients(raw_data)
    if not reports:
        print("Không parse được dữ liệu. Kiểm tra header bệnh nhân và các group x@y.",
              file=sys.stderr)
        sys.exit(1)

    for i, r in enumerate(reports, 1):
        p = r["patient"]
        print(f"\n=== Bệnh nhân {i}: {p.get('id')} | tuổi {p.get('age')} | "
              f"{p.get('sex')} | {len(r['trials'])} lần đo ===")
        print(f"  Trạng thái: {r['session_status']}")
        print(f"  FEV1 grade: {r['grades']['fev1']['grade']} "
              f"(acceptable={r['grades']['fev1']['acceptable_count']}, "
              f"usable={r['grades']['fev1']['usable_count']}, "
              f"diff={r['grades']['fev1']['best_diff']})")
        print(f"  FVC  grade: {r['grades']['fvc']['grade']} "
              f"(acceptable={r['grades']['fvc']['acceptable_count']}, "
              f"usable={r['grades']['fvc']['usable_count']}, "
              f"diff={r['grades']['fvc']['best_diff']})")
        print(f"  Báo cáo: FEV1={r['report_values']['fev1']} L, FVC={r['report_values']['fvc']} L")
        print(f"  Khuyến nghị: {r['recommendation']}")
        for t in r["trials"]:
            errs = "; ".join(e["label"] for e in t["errors"]) or "không lỗi nặng"
            print(f"    - Trial {t['trial_index'] + 1}: "
                  f"FEV1[{'A' if t['fev1']['acceptable'] else 'U' if t['fev1']['usable'] else '-'}] "
                  f"FVC[{'A' if t['fvc']['acceptable'] else 'U' if t['fvc']['usable'] else '-'}] | {errs}")

    # Xuất JSON đầy đủ ra stdout cuối cùng (có thể chuyển hướng vào file)
    # print(json.dumps(reports, ensure_ascii=False, indent=2))