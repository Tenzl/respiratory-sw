# Quy tắc QC hô hấp ký trong `spirometry_qc.py` — đối chiếu ATS/ERS 2019

**Nguồn chuẩn:** Graham BL, Steenbruggen I, Miller MR, et al. *Standardization of Spirometry 2019 Update. An Official American Thoracic Society and European Respiratory Society Technical Statement.* Am J Respir Crit Care Med 2019;200(8):e70–e88.

**Cách đọc trích dẫn:** mỗi quy tắc dẫn tới Bảng (Table), Hình (Figure) hoặc mục văn bản trong chuẩn, kèm số trang tạp chí (eXX). Bảng quyết định chính cho việc *chấp nhận/sử dụng được* là **Bảng 7 (tr. e79)**; phân độ chất lượng là **Bảng 10 (tr. e83)**. Tài liệu mô tả lại quy tắc bằng lời, không sao chép nguyên văn chuẩn.

**Ghi chú phạm vi:** phần đọc dữ liệu thô và một số bộ dò tín hiệu (ho, đóng thanh môn) là *cách hiện thực* để áp tiêu chí ATS lên dữ liệu của máy, không phải bản thân câu chữ trong chuẩn — những chỗ như vậy được ghi rõ là "hiện thực" hoặc "heuristic".

---

## 1. Định nghĩa các chỉ số (metrics)

| Chỉ số (hàm/biến trong code) | Định nghĩa dùng trong code | Trích dẫn ATS/ERS 2019 |
|---|---|---|
| **Time 0 / BEV** (`compute_back_extrapolation`) | Time 0 xác định bằng tiếp tuyến tại đoạn dốc nhất của đường thể tích–thời gian; BEV = thể tích đã thở ra trước Time 0. | Phương pháp back-extrapolation, **Hình 1 (tr. e77)**; mô tả BEV trong văn bản tr. e77. |
| **FVC** | Thể tích thở ra cưỡng bức lớn nhất của lần đo (đỉnh đường V–T). | Định nghĩa FVC, mục *Reported Values* (tr. e81). |
| **FEV1** (`compute_trial_metrics`) | Thể tích thở ra tính từ Time 0 đến Time 0 + 1,0 giây (nội suy), trừ baseline. | Định nghĩa FEVt = thể tích thở ra tới giây t kể từ Time 0 (tr. e81). |
| **PEF** | Lưu lượng thở ra đỉnh = flow lớn nhất. Báo cáo lấy từ lần đo đạt tiêu chí FEV1. | Định nghĩa PEF, mục *Reported Values* (tr. e81). |
| **FET** | Thời gian thở ra cưỡng bức = thời điểm cuối − Time 0. | Định nghĩa FET (tr. e81). *Lưu ý hiện thực: chuẩn nói FET không tính đoạn lưu lượng bằng 0 ở cuối; code hiện lấy tới mẫu cuối — xem mục 7.* |
| **plateau_delta_1s** | Δ thể tích trong 1 giây cuối của thì thở ra (phục vụ tiêu chí EOFE). | Tiêu chí plateau EOFE, **Bảng 7 (tr. e79)** và **Hình 2 (tr. e80)**. |
| **FIVC** | Thể tích hít vào lớn nhất ngay sau thì thở ra (ước lượng từ thể tích cực đại của vòng). | Định nghĩa FIVC, mục *Reported Values* (tr. e81). |

---

## 2. Tiêu chí chấp nhận / sử dụng được (Bảng 7)

Đây là phần lõi. Mỗi hàm `check_*` tương ứng một dòng trong **Bảng 7, tr. e79**.

### 2.1. BEV — `check_bev`
**Quy tắc trong code:** lần đo *acceptable* và *usable* chỉ khi BEV < max(5% × FVC, 0,100 L). Vượt ngưỡng → không acceptable, không usable (cho cả FEV1 và FVC).

**Trích dẫn:** Bảng 7, dòng "BEV < 5% FVC hoặc 0,100 L, lấy giá trị lớn hơn" — bắt buộc cho cả acceptability lẫn usability của FEV1 và FVC (**Bảng 7, tr. e79**). Phần văn bản và **Hình 1 (tr. e77)** mô tả cách tính BEV và nêu rõ vượt giới hạn thì lần đo không acceptable cũng không usable.

### 2.2. Kết thúc thì thở ra (EOFE) — `check_eofe`
**Quy tắc trong code (chỉ áp cho FVC):** đạt EOFE khi thỏa **một trong ba**: (1) plateau — Δ thể tích < 0,025 L trong 1 giây cuối; (2) FET ≥ 15 giây; (3) FVC nằm trong dung sai lặp lại của (hoặc lớn hơn) FVC lớn nhất quan sát trước đó. Tiêu chí (3) được xử lý ở mức phiên đo (mục 4 dưới đây). Nếu không đạt cả ba → FVC không acceptable (nhưng vẫn có thể *usable*).

**Trích dẫn:** Bảng 7, dòng "phải đạt một trong ba chỉ báo EOFE" liệt kê đúng ba tiêu chí trên (**Bảng 7, tr. e79**); sơ đồ quyết định ở **Hình 2 (tr. e80)**; phần văn bản *End of forced expiration* (tr. e78). Plateau được nêu là chỉ báo đáng tin cậy nhất.

### 2.3. Bỏ yêu cầu FET tối thiểu
**Quy tắc trong code:** không còn ngưỡng FET tối thiểu (3 s / 6 s như chuẩn cũ). FET chỉ còn dùng làm một tiêu chí EOFE (≥ 15 s).

**Trích dẫn:** phần văn bản nêu rõ yêu cầu FET tối thiểu của bản 2005 đã bị loại bỏ (tr. e79).

### 2.4. Ho trong giây đầu — `check_cough_first_second`
**Quy tắc trong code:** phát hiện ho trong giây đầu của thì thở ra → FEV1 không acceptable và không usable. Ho sau giây đầu → chỉ ghi nhận, FEV1 vẫn dùng được.

**Trích dẫn:** Bảng 7, dòng "không được ho trong giây đầu của thì thở ra" — bắt buộc cho acceptability và usability của FEV1 (không áp cho FVC) (**Bảng 7, tr. e79**); phần văn bản tr. e79. *Lưu ý: bộ dò ho là heuristic trên hình dạng đường flow–volume — xem mục 7.*

### 2.5. Đóng thanh môn — `check_glottic_closure`
**Quy tắc trong code:** flow đột ngột về ~0 (nghi đóng thanh môn). Trong giây đầu → loại cả FEV1 và FVC (reject). Sau giây đầu → ảnh hưởng FVC.

**Trích dẫn:** Bảng 7 phân biệt "không đóng thanh môn trong giây đầu" (áp cho cả FEV1 và FVC) và "không đóng thanh môn sau 1 giây" (chỉ áp FVC usability) (**Bảng 7, tr. e79**). *Bộ dò là heuristic — xem mục 7.*

### 2.6. Hít vào không trọn sau EOFE (FIVC) — `check_fivc`
**Quy tắc trong code:** nếu thể tích hít vào tối đa sau EOFE lớn hơn FVC thì hiệu FIVC − FVC phải < max(5% × FVC, 0,100 L); vượt → ảnh hưởng acceptability của FEV1 và FVC.

**Trích dẫn:** Bảng 7, dòng về FIVC: nếu hít vào tối đa sau EOFE lớn hơn FVC thì FIVC − FVC phải < 0,100 L hoặc 5% FVC, lấy giá trị lớn hơn (**Bảng 7, tr. e79**). Chú thích Bảng 7 cũng nêu việc thiếu thì hít vào tối đa không tự động làm lần đo mất acceptable trừ khi đang khảo sát tắc nghẽn ngoài lồng ngực.

### 2.7. Sanity FEV1 ≤ FVC — `check_metric_consistency`
**Quy tắc trong code:** FEV1 không thể lớn hơn FVC; nếu xảy ra → reject (nghi lỗi parse/ghép cặp đường/cảm biến).

**Trích dẫn:** đây là **kiểm tra nhất quán nội bộ (hiện thực)**, không phải một dòng riêng của Bảng 7. Nó hỗ trợ các yêu cầu của Bảng 7 về "không có lỗi đặt mức zero-flow" và tính toàn vẹn dữ liệu (**Bảng 7, tr. e79**), nhưng bản thân bất đẳng thức FEV1 ≤ FVC là hệ quả định nghĩa, không cần trích dẫn câu chữ.

### 2.8. Thiếu đường cong — `check_missing_curves`
**Quy tắc trong code:** thiếu đường Flow–Volume hoặc Volume–Time → reject.

**Trích dẫn:** **kiểm tra hiện thực** (không có dữ liệu thì không đánh giá được), không phải tiêu chí ATS.

---

## 3. Tiêu chí ATS đã **bỏ** khỏi code (và lý do)

| Đã bỏ | Lý do |
|---|---|
| Bộ "air leak" theo độ hở hai đầu vòng flow–volume | Báo nhầm trên dữ liệu thật (vòng có nhánh hít vào không khép về đúng điểm đầu); đó là FIVC < FVC, **không phải** rò khí. Rò khí trong Bảng 7 (tr. e79) là lỗi do thiết bị/thao tác, không suy ra đáng tin từ hình học vòng. |
| sputum vibration, variable flow, flow plateau, low PEF/FEV1, suspected cough/notch/burst, mouthpiece-obstruction heuristic, inspiration-during-expiration, bronchospasm | Không nằm trong danh sách tiêu chí chấp nhận/sử dụng được của **Bảng 7**; là các heuristic ngoài chuẩn của app gốc. |

Lưu ý: Bảng 7 vẫn liệt kê "không có tắc nghẽn ống ngậm/phế dung kế" và "không có rò khí" cho acceptability của FEV1/FVC; các lỗi này theo chuẩn do thiết bị/thao tác viên xác định chứ không tính tự động đáng tin từ hai đường cong, nên code không tự suy luận chúng.

---

## 4. Dung sai lặp lại — `repeatability_tolerance`

**Quy tắc trong code:** áp riêng cho FVC và FEV1, riêng cho thì trước và sau thuốc, dựa trên hiệu hai giá trị lớn nhất:
- Tuổi > 6: < 0,150 L.
- Tuổi ≤ 6: < max(0,100 L, 10% giá trị lớn nhất).

**Trích dẫn:** Bảng 7, phần *Repeatability criteria* nêu đúng các ngưỡng này theo tuổi (**Bảng 7, tr. e79**); phần văn bản *Between-Maneuver Evaluation* (tr. e80) lặp lại và nói rõ dung sai áp cho hiệu giữa hai FVC lớn nhất và hai FEV1 lớn nhất. Tiêu chí lặp lại chỉ áp lên các giá trị **acceptable**.

---

## 5. Phân độ chất lượng — `calculate_grade` (Bảng 10)

**Quy tắc trong code:** chấm điểm FEV1 và FVC **riêng biệt**, theo số lần đo acceptable và hiệu hai giá trị lớn nhất (n = số lần acceptable, d = hiệu hai giá trị acceptable lớn nhất). Với tuổi > 6:

| Grade | Điều kiện (tuổi > 6) |
|---|---|
| A | n ≥ 3 và d ≤ 0,150 L |
| B | n = 2 và d ≤ 0,150 L |
| C | n ≥ 2 và d ≤ 0,200 L |
| D | n ≥ 2 và d ≤ 0,250 L |
| E | (n ≥ 2 và d > 0,250 L) hoặc n = 1 |
| U | n = 0 nhưng ≥ 1 lần usable |
| F | n = 0 và 0 lần usable |

Với tuổi ≤ 6, các ngưỡng 0,150/0,200/0,250 đổi thành 0,100/0,150/0,200 L (hoặc 10% giá trị lớn nhất).

**Trích dẫn:** **Bảng 10. Grading System for FEV1 and FVC (tr. e83)** — bảng này quy định đúng các mức A/B/C/D/E/U/F theo số lần đo và dung sai lặp lại, theo tuổi; FEV1 và FVC chấm riêng; grade U biểu thị chỉ có lần đo usable mà không acceptable. Phần văn bản *Grading the Quality of the Test Session* (tr. e82–e83) giải thích ý nghĩa.

---

## 6. Chọn giá trị báo cáo — `run_quality_control.report_values`

**Quy tắc trong code:** báo cáo FVC = giá trị lớn nhất trong các lần acceptable; FEV1 = giá trị lớn nhất trong các lần acceptable. Hai giá trị này có thể đến từ hai lần đo khác nhau.

**Trích dẫn:** mục *Reported Values* (tr. e81): báo cáo FVC lớn nhất và FEV1 lớn nhất trong các giá trị acceptable (hoặc usable nếu không có acceptable), và nêu rõ FVC lớn nhất với FEV1 lớn nhất **không nhất thiết cùng một lần đo**. Mục tiêu mỗi thì là tối thiểu 3 lần FEV1 và 3 lần FVC acceptable (*Between-Maneuver Evaluation*, tr. e80), và acceptable FEV1 với acceptable FVC cũng không nhất thiết cùng lần đo.

---

## 7. Phân loại phiên đo — `classify_session` (quy ước của dự án)

**Quy tắc trong code:** gộp grade FEV1 và FVC thành nhãn phiên: PASS (cả hai đạt mức A–B, mặc định) / USABLE_WITH_CAUTION (đều ở mức còn dùng được) / NEED_REPEAT.

**Trích dẫn:** đây là **quy ước tổng hợp của dự án**, không phải nhãn do ATS định nghĩa. ATS không gán "pass/fail" cho cả phiên; thay vào đó dùng hệ thống grade (Bảng 10, tr. e83) để báo cho người đọc mức tin cậy. Nhãn phiên ở đây chỉ là cách trình bày thuận tiện, đặt trên nền các grade chuẩn.

---

## 8. Các sai khác hiện thực cần lưu ý (minh bạch)

1. **FET:** chuẩn (tr. e81) nói FET không bao gồm đoạn lưu lượng bằng 0 ở cuối thì thở ra; code hiện tính FET tới mẫu thời gian cuối, nên có thể nhỉnh hơn một chút nếu đuôi đường có đoạn phẳng.
2. **plateau ở đuôi thưa mẫu:** cuối đường V–T của máy lấy mẫu thưa dần; Δ thể tích 1 giây cuối được tính qua nội suy — chấp nhận được nhưng kém chính xác hơn tín hiệu lấy mẫu đều.
3. **FIVC** được ước lượng thô bằng thể tích cực đại của vòng flow–volume, không phải đo trực tiếp thì hít vào; chỉ dùng cho tiêu chí FIVC − FVC.
4. **Bộ dò ho và đóng thanh môn** là heuristic dựa trên hình dạng đường cong, không thay thế được đánh giá trực quan của kỹ thuật viên; có thể bỏ sót hoặc báo dư.

---

## 9. Bảng tổng hợp truy vết (rule → function → trích dẫn)

| Quy tắc | Hàm | Trích dẫn ATS/ERS 2019 |
|---|---|---|
| BEV < max(5% FVC, 0,1 L) | `check_bev` | Bảng 7 (tr. e79); Hình 1 (tr. e77) |
| EOFE: plateau <0,025 L/1s **hoặc** FET ≥15s **hoặc** FVC lặp lại | `check_eofe` (+ bước session) | Bảng 7 (tr. e79); Hình 2 (tr. e80); văn bản tr. e78 |
| Bỏ FET tối thiểu | (cấu hình) | Văn bản tr. e79 |
| Không ho giây đầu | `check_cough_first_second` | Bảng 7 (tr. e79) |
| Không đóng thanh môn (giây đầu / sau 1s) | `check_glottic_closure` | Bảng 7 (tr. e79) |
| FIVC − FVC < max(5% FVC, 0,1 L) | `check_fivc` | Bảng 7 (tr. e79) |
| Dung sai lặp lại theo tuổi | `repeatability_tolerance` | Bảng 7 (tr. e79); văn bản tr. e80 |
| Phân độ A–F/U | `calculate_grade` | Bảng 10 (tr. e83) |
| Báo cáo FVC/FEV1 lớn nhất (có thể khác lần đo) | `report_values` | Văn bản *Reported Values* (tr. e81); tr. e80 |
| FEV1 ≤ FVC (sanity) | `check_metric_consistency` | Kiểm tra hiện thực (hệ quả định nghĩa) |
| Thiếu đường cong | `check_missing_curves` | Kiểm tra hiện thực |
| Nhãn phiên PASS/USABLE/NEED_REPEAT | `classify_session` | Quy ước dự án trên nền Bảng 10 |
