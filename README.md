# Spirometry QC — ATS/ERS 2019

Dash web app kiểm tra chất lượng phép đo hô hấp ký theo tiêu chuẩn ATS/ERS 2019.

## Cài đặt & chạy

```bash
cd "d:\University\01 - Thesis\spirometry\now"
python -m pip install dash plotly pandas numpy
python app_dash.py
```

App chạy tại **http://127.0.0.1:8050/**

Mở trình duyệt và truy cập địa chỉ trên.

## Cách sử dụng

1. **Dán raw data** — Copy dữ liệu thô (CSV/text) từ máy đo spirometry và paste vào ô textarea.
2. **Bấm "Run QC"** — Hệ thống tự động phân tích từng patient, session và trial.
3. **Xem kết quả**:
   - **Biểu đồ**: Flow-Volume (FV) và Volume-Time (VT) với offset để so sánh các lần đo.
   - **Summary**: Thông tin bệnh nhân, grade, trạng thái session.
   - **Detected issues**: Danh sách lỗi/warning (bấm để zoom đến vùng lỗi trên biểu đồ).
   - **Metrics bảng**: Bảng các chỉ số FEV1, FVC, FEV1/FVC, PEF, v.v. theo từng trial.
4. **Tùy chỉnh hiển thị**:
   - Chọn **Patient** để đổi bệnh nhân.
   - Chọn **Trial** để xem 1 lần đo cụ thể hoặc tất cả.
   - Điều chỉnh **Offset** để dịch chuyển đường cong cho dễ so sánh.

## Cấu trúc thư mục

```
spirometry/
├── now/
│   ├── app_dash.py          # Ứng dụng Dash (UI + callbacks)
│   └── spirometry_qc.py     # Logic QC, tính toán metrics, phân loại trial
├── QUY_TAC_QC_ATS_ERS_2019.md  # Tài liệu quy tắc QC
└── README.md                # File này
```

## Ghi chú kỹ thuật

- **Framework**: [Dash](https://dash.plotly.com/) (Plotly + Flask)
- **Palette**: Slate/Teal medical palette, font Inter + JetBrains Mono.
- **Tương tác**: Click vào lỗi trong danh sách để highlight vùng lỗi trên biểu đồ.

## License

Dự án phục vụ mục đích luận văn.
