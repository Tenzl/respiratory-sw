"""Đọc / parse dữ liệu thô từ máy đo (giữ nguyên logic từ app.js).

Định dạng: header bệnh nhân `tuổi, chiều cao, id, giới, ---` rồi các group
`N, x@y, ...` (giá trị đã nhân 100). Mỗi block 6 group = 3 Flow-Volume + 3 Volume-Time.
"""

from __future__ import annotations

from typing import Optional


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
