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

Cấu trúc package:
    config             Config + dung sai lặp lại
    parser             đọc dữ liệu thô -> phiên đo theo bệnh nhân
    signal_processing  làm sạch, Savitzky-Golay, nội suy
    metrics            FEV1, FVC, PEF, FET, BEV, plateau...
    checks             các tiêu chí chấp nhận (Bảng 7)
    grading            acceptable/usable + sphân độ (Bảng 10)
    pipeline           run_quality_control / run_all_patients
"""

from .config import Config, repeatability_tolerance
from .parser import parse_multiple_patient_sessions
from .pipeline import run_all_patients, run_quality_control

__all__ = [
    "Config",
    "parse_multiple_patient_sessions",
    "repeatability_tolerance",
    "run_all_patients",
    "run_quality_control",
]
