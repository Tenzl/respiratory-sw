"""Cấu hình chuẩn ATS/ERS 2019 và dung sai lặp lại theo tuổi."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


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
