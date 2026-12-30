"""
Sinh dữ liệu mẫu (synthetic) cho Spirometry QC
==============================================

Định dạng giống dữ liệu thô của máy đo:
    tuổi, chiều cao (cm), mã BN, giới, ---
    N, x@y, x@y, ...      (x, y đã nhân 100; 6 group / block)

Mỗi block = 3 group Flow-Volume (x=volume L, y=flow L/s)
          + 3 group Volume-Time (x=time s,  y=volume L).
Block 0 = Pre (trước thuốc giãn phế quản), block 1 = Post.

Đường cong được mô phỏng bằng mô hình 2 khoang (nhanh + chậm):
    V(t) = FVC * [a(1 - e^{-k1 t}) + (1 - a)(1 - e^{-k2 t})]
nhân thêm pha tăng tốc ngắn ở đầu, rồi chèn các "lỗi" theo kịch bản
(khởi đầu chậm → BEV cao, dừng sớm, ho giây đầu, đóng thanh môn...).

Chạy:
    python sample_data/generate_samples.py
→ ghi ra sample_data/all_patients.txt và từng file BNxxx_*.txt
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

DT = 0.02          # 50 Hz
BASELINE_SEC = 0.10

# Kiểu đường cong: (a, k1, k2)
PATTERNS = {
    "normal":      (0.90, 2.0, 0.60),   # FEV1/FVC ~0.82
    "obstructive": (0.45, 2.5, 0.35),   # FEV1/FVC ~0.57, đường FV lõm
    "mild_obs":    (0.62, 2.3, 0.45),   # FEV1/FVC ~0.68
    "restrictive": (0.95, 2.6, 0.90),   # FEV1/FVC ~0.90, FVC thấp
    "child":       (0.95, 3.2, 1.20),   # trẻ em: thở ra nhanh, ngắn
}


def simulate_trial(fvc, pattern, duration, *, rng, hesitation=None, stop_at=None,
                   cough_at=None, closure_at=None, noise=0.02):
    """Trả về (fv_points, vt_points) dạng list[(x, y)] theo đơn vị thật.

    hesitation: (thể tích L, thời gian s) rò rỉ chậm trước cú thổi mạnh → BEV cao
    stop_at:    dừng ghi tại thời điểm (s) tính từ lúc thổi → không plateau
    cough_at:   chèn ho (dao động flow) tại thời điểm (s) sau lúc thổi
    closure_at: flow sụp về ~0 tại thời điểm (s) → đóng thanh môn
    """
    a, k1, k2 = PATTERNS[pattern]
    rise = 0.04

    def shape(t):
        if t <= 0:
            return 0.0
        dv = a * k1 * math.exp(-k1 * t) + (1 - a) * k2 * math.exp(-k2 * t)
        return dv * (1 - math.exp(-t / rise))

    # chuẩn hoá để thể tích thở ra hết `duration` đúng bằng fvc
    n_full = round(duration / DT)
    area = sum(0.5 * (shape(i * DT) + shape((i + 1) * DT)) * DT for i in range(n_full))

    def model_flow(t):
        return fvc * shape(t) / area

    times, flows = [], []
    t = 0.0
    # baseline phẳng
    while t < BASELINE_SEC - 1e-9:
        times.append(t); flows.append(0.0); t += DT

    # khởi đầu do dự (BEV)
    if hesitation:
        h_vol, h_sec = hesitation
        n = max(1, round(h_sec / DT))
        for _ in range(n):
            times.append(t); flows.append(h_vol / h_sec); t += DT

    start = t
    end = start + (stop_at if stop_at is not None else duration)
    closed = False
    while t <= end + 1e-9:
        tau = t - start
        f = model_flow(tau)
        if closure_at is not None and tau >= closure_at:
            # sau khi đóng thanh môn chỉ còn rò rỉ rất nhỏ
            f = 0.12 if tau < closure_at + 0.6 else 0.03
            closed = True
        elif cough_at is not None and 0 <= tau - cough_at < 3 * DT - 1e-9:
            step = min(2, int((tau - cough_at) / DT + 1e-6))
            f = f + (-1.6, 2.2, -1.4)[step]
        if not closed and f > 0.3:
            f += rng.gauss(0, noise)
        times.append(t); flows.append(max(f, 0.0)); t += DT

    # tích phân flow → volume
    vols, v = [], 0.0
    for i, f in enumerate(flows):
        if i > 0:
            v += 0.5 * (f + flows[i - 1]) * DT
        vols.append(v)

    fv = list(zip(vols, flows))
    vt = list(zip(times, vols))
    return fv, vt


def encode_group(points):
    toks = [f"{round(x * 100)}@{round(y * 100)}" for x, y in points]
    return f"{len(toks)}," + ",".join(toks)


def encode_patient(header, trials):
    """trials: list 3 (pre) hoặc 6 (pre + post) cặp (fv, vt)."""
    age, height, pid, sex = header
    lines = [f"{age},{height},{pid},{sex},---"]
    for b in range(0, len(trials), 3):
        block = trials[b:b + 3]
        lines += [encode_group(fv) for fv, _ in block]
        lines += [encode_group(vt) for _, vt in block]
    return "\n".join(lines)


# =============================================================================
# KỊCH BẢN BỆNH NHÂN
# =============================================================================

def build_patients(rng):
    def T(fvc, pattern="normal", duration=8.0, **kw):
        return simulate_trial(fvc, pattern, duration, rng=rng, **kw)

    return [
        # 1. Người bình thường, 3 lần tốt, lặp lại tốt → grade A
        ("BN001_normal", (45, 172, "BN001", "Male"), [
            T(4.52), T(4.48), T(4.41),
            T(4.55), T(4.50), T(4.46),
        ]),
        # 2. COPD: tắc nghẽn, thở ra kéo dài, đáp ứng thuốc ít
        ("BN002_copd", (64, 158, "BN002", "Female"), [
            T(2.35, "obstructive", 12.0), T(2.31, "obstructive", 12.5),
            T(2.28, "obstructive", 11.5),
            T(2.42, "obstructive", 12.0), T(2.38, "obstructive", 12.0),
            T(2.36, "obstructive", 11.0),
        ]),
        # 3. Hen: tắc nghẽn trước thuốc, cải thiện rõ sau thuốc
        ("BN003_asthma_reversible", (32, 176, "BN003", "Male"), [
            T(4.10, "mild_obs", 10.0), T(4.05, "mild_obs", 10.0),
            T(4.02, "mild_obs", 9.5),
            T(4.38, "normal", 8.0), T(4.33, "normal", 8.0), T(4.30, "normal", 8.0),
        ]),
        # 4. Khởi đầu chậm (do dự) ở lần 2 → BEV vượt ngưỡng
        ("BN004_high_bev", (28, 160, "BN004", "Nữ"), [
            T(3.45), T(3.40, hesitation=(0.35, 0.40)), T(3.38),
        ]),
        # 5. Dừng thở ra sớm ở lần 1 và 3 → không đạt EOFE (plateau)
        ("BN005_early_termination", (55, 168, "BN005", "Nam"), [
            T(3.90, stop_at=2.2), T(3.95), T(3.88, stop_at=2.6),
        ]),
        # 6. Ho trong giây đầu (lần 1), đóng thanh môn (lần 3)
        ("BN006_cough_glottic", (50, 170, "BN006", "Male"), [
            T(4.05, cough_at=0.45), T(4.00), T(3.98, closure_at=0.80),
            T(4.10), T(4.06), T(4.02),
        ]),
        # 7. Gắng sức không đều → độ lặp lại kém (chênh FVC/FEV1 > 0.15 L)
        ("BN007_poor_repeatability", (36, 163, "BN007", "Female"), [
            T(3.60), T(3.25), T(2.95),
        ]),
        # 8. Trẻ 5 tuổi: thể tích nhỏ, dung sai lặp lại theo tuổi
        ("BN008_child", (5, 110, "BN008", "M"), [
            T(1.05, "child", 3.5), T(1.00, "child", 3.5), T(0.98, "child", 3.2),
        ]),
        # 9. Hạn chế: FVC thấp, FEV1/FVC cao
        ("BN009_restrictive", (71, 152, "BN009", "F"), [
            T(1.72, "restrictive", 6.0), T(1.69, "restrictive", 6.0),
            T(1.66, "restrictive", 6.0),
        ]),
        # 10. Phiên thất bại: không lần nào dùng được → NEED_REPEAT
        ("BN010_need_repeat", (42, 165, "BN010", "Nam"), [
            T(3.20, hesitation=(0.40, 0.45), stop_at=2.0),
            T(3.10, closure_at=0.70),
            T(2.90, hesitation=(0.30, 0.35), cough_at=0.45),
        ]),
    ]


def _simulated_loop(fv, peak):
    end = fv[-1][0]
    return fv + [
        (end * (1 - i / 40), -peak * math.sin(math.pi * i / 40))
        for i in range(41)
    ]


def _simulated_svc(value):
    return [(i / 20, value * (1 - math.cos(math.pi * min(i / 100, 1))) / 2)
            for i in range(121)]


def write_simulated_samples(out_dir):
    rng = random.Random(2021)
    for name, header, pattern, fvc, svc, inspiratory_peak, post_gain in (
        ("normal", (45, 172, "SIM001", "Male"), "normal", 4.75, 4.82, 6.0, 0.04),
        ("obstruction", (64, 158, "SIM002", "Female"), "obstructive", 2.45, 2.95, 4.0, 0.07),
        ("low_inspiratory_flow", (41, 169, "SIM003", "Male"), "normal", 4.60, 4.69, 0.50, 0.03),
    ):
        trials = []
        for gain in (0, post_gain):
            for offset in (0.0, 0.04, 0.08):
                fv, vt = simulate_trial(fvc + gain - offset, pattern, 12, rng=rng, noise=0.0)
                trials.append((_simulated_loop(fv, inspiratory_peak), vt))
        lines = [encode_patient(header, trials)]
        for phase, gain in (("Pre", 0), ("Post", post_gain)):
            for offset in (0.0, 0.05, 0.10):
                lines.append(f"SVC,{phase},{encode_group(_simulated_svc(svc + gain - offset))}")
        (out_dir / f"simulated_{name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rng = random.Random(2019)
    out_dir = Path(__file__).resolve().parent
    if sys.argv[1:] == ["--simulated"]:
        write_simulated_samples(out_dir)
        return
    blocks = []
    for name, header, trials in build_patients(rng):
        text = encode_patient(header, trials)
        (out_dir / f"{name}.txt").write_text(text + "\n", encoding="utf-8")
        blocks.append(text)
    (out_dir / "all_patients.txt").write_text("\n".join(blocks) + "\n", encoding="utf-8")
    print(f"Đã ghi {len(blocks)} bệnh nhân vào {out_dir}")


if __name__ == "__main__":
    main()
