"""Hàm xử lý tín hiệu phụ trợ cho việc tính metrics."""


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
