# Design mẫu

File Power BI lưu design mẫu của harness, và là nơi thử mọi thay đổi của harness trước khi dùng cho báo cáo thật. Dữ liệu là giả, tính bằng công thức cố định nên lần nào cũng ra cùng một số; tên bảng và measure trung tính (`Measure A`, `Nhóm A`).

Dữ liệu cố ý nhỏ để file mở nhanh, nhẹ máy: 13 tháng, 4 nhóm, 3 loại, 4.668 dòng. Đừng thêm dòng nếu mẫu mới không cần.

Mở `source/Design mẫu.pbip`. Lần mở đầu tiên Power BI tự tính dữ liệu; nếu hiện **Refresh now** thì bấm.

| Trang | Mẫu của |
| --- | --- |
| Tổng quan | Một trang đầy đủ: đầu trang, bộ lọc, hàng card, xu hướng, xếp hạng, bảng |
| Biểu đồ | Cột kèm đường kế hoạch, cột nhóm, vành khuyên, thanh 100%, phân tán |
| Card | 4 ô chia 2 hàng đều nhau (L18); 1–3 ô trên một hàng, chỉ số con ở bên phải; một ô hẹp hơn thì chỉ số con ở dưới (L16) |
| Bảng | Bảng có cột bổ nghĩa (L7), ma trận hai cấp; hai visual thấp xếp chồng cho bằng một visual cao (L17) |
| Thử nghiệm | Để trống. Thử ở đây, xong thì xoá |

## Khi sửa harness

Chạy từ thư mục này để script đọc đúng `harness.json`. File chưa mở thì mở bằng `python ..\..\harness\scripts\desktop_bridge.py open "source\Design mẫu.pbip"`: Power BI nằm phía sau, không chiếm màn hình.

1. Áp dụng thay đổi vào `source/Design mẫu.Report` bằng script của harness. Cái mới thì dựng trên trang **Thử nghiệm** trước.
2. `python ..\..\harness\scripts\desktop_bridge.py reload "source\Design mẫu.Report" --discard-unsaved`. Riêng file mẫu này được phép bỏ thay đổi chưa lưu; ai sửa tay trong Power BI thì nhấn Ctrl+S trước. Đổi model thì thêm `--model`.
3. `python ..\..\harness\scripts\desktop_bridge.py screenshot "source\Design mẫu.Report" .work\shots`, xem tận mắt cả năm trang.
4. `python ..\..\harness\scripts\check_report_design.py "source\Design mẫu.Report"`, `check_structure.py`, `check_card_values.py` và `check_empty_space.py` phải không còn lỗi hay nhắc.
5. Quy tắc mới có hình thức mới thì thêm mẫu vào trang phù hợp, rồi dọn trang Thử nghiệm.

`.work/semantic_model.json` không nằm trong git. Tạo lại khi file đang mở: `python ..\..\harness\scripts\extract_model.py --output .work\semantic_model.json`.
