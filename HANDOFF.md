# Bàn giao: công cụ thao tác báo cáo cho AI

Việc đang dở, viết ngày 29/12/2026. Xong thì xoá file này.

## Yêu cầu của người dùng

Sau khi rà soát các repo Power BI bên ngoài, người dùng chọn 7 mục dưới đây để thêm vào `harness/`: "gom nhặt những phần tương tác để AI có phải thao tác mượt mà, còn những phần về thiết kế tôi sẽ kiểm tra và bổ sung sau". Trả lời bằng tiếng Việt, ngắn gọn, dễ hiểu.

- **Không thêm hay sửa quy tắc thiết kế** (`harness/design/DESIGN_RULES.md`): người dùng tự làm.
- Không thêm chỉ số, kỳ so sánh hay phong cách. `harness/` phải trung lập (`harness/tests/test_neutral.py`).
- Không chép code từ `power-bi-agentic-development` (GPL-3.0), chỉ lấy ý tưởng.

## Trạng thái

**Chưa có dòng code nào cho 7 mục này.** Mới đọc code và chốt hướng làm. Phần đã merge cùng file này là việc khác: card chia 2 hàng (quy tắc L18, `--lines`), 140 test đều qua.

## Việc cần làm (file mới trong `harness/scripts/`, tên là dự kiến)

1. `backup.py`: sao lưu và khôi phục (save, list, diff, restore).
   - Lưu vào `outputDir`, kèm mã sha256 của từng file. Khôi phục phải báo, không tự ghi đè, khi file đã bị sửa sau lần ghi đó; file mà script tạo mới thì khôi phục là xoá.
   - Tự chạy trước khi ghi trong 8 script: `build_card`, `sync_layout`, `header_rows`, `fit_tables`, `update_line`, `pair_columns`, `header_gap`, `apply_theme_overrides`.
2. `check_links.py`: liên kết hỏng và phần thừa, đọc cả `.pbix` lẫn PBIR.
   - Hỏng: bookmark, nút, điều hướng trang, tương tác, nhóm cha, cột và measure không còn. So cả bảng lẫn tên: measure đã chuyển sang bảng khác thì M1 không thấy.
   - Thừa: custom visual không dùng, định dạng cũ còn sót, visual ẩn mà không bookmark nào bật lại.
   - **Phải tách `LỖI` với `NHẮC`.** `LỖI` chỉ khi đang dùng thật: trường trong query, bộ lọc có giá trị, thuộc tính đang áp dụng. Selector `dataPoint`/`columnWidth` cũ và bộ lọc không có `filter` là phần sót, chỉ `NHẮC`. Khi dò thử, đa số "cột mất" thuộc loại này.
3. `tab_order.py`: ghi và kiểm tra `tabOrder` theo thứ tự đọc, xem trước rồi `--apply`. Hiện chỉ `header_rows.py` ghi `tabOrder`; card và dòng cập nhật mới tạo không có (10 visual trong `design-mau`).
4. `rename_field.py`: đổi tên measure, cột, bảng ở cả model và báo cáo; xem trước, sao lưu, rồi `--apply`.
   - Khớp nguyên tên, không thay chuỗi thô: `Measure A` là phần đầu của nhiều tên khác.
   - Model: khai báo TMDL, DAX, relationship, `sortByColumn`, hierarchy, `ref table`, cultures. Cột tính từ bảng DAX có `isNameInferred` và `sourceColumn: [Tên]`: cần khai tên riêng, giữ nguyên `sourceColumn`.
   - Báo cáo: `Entity`/`Property` (alias trong `From`), `queryRef`, `nativeQueryRef`, `selector.metadata`, bộ lọc, bookmark, `reportExtensions.json`. `syncGroup.groupName` trùng tên thì không cần đổi. Nhắc các chỗ trong `harness.json`.
   - Giữ nguyên kiểu xuống dòng của file (TMDL dùng CRLF).
5. `time_visuals.py`: đo thời gian truy vấn từng visual qua MCP chỉ đọc. Mỗi visual một `SUMMARIZECOLUMNS`, lấy lần nhỏ nhất trong vài lần; ghi rõ là chưa tính bộ lọc và thời gian vẽ. `dax_query_operations` có `ClearCache` và `getExecutionMetrics`.
6. `check_contrast.py`: tỷ lệ tương phản WCAG giữa chữ và nền, tính cả màu theme và `Percent`. Chỉ báo, không đổi màu; nói rõ chỗ không kiểm được, như nền là ảnh.
7. Test trung lập trong `harness/tests/`, tài liệu trong `harness/README.md`, `CLAUDE.md`, `harness/templates/CLAUDE.md`.

## Trên cloud không làm được

Cloud không có Power BI Desktop, nên các bước sau phải chạy trên máy Windows trước khi coi là xong:

- `desktop_bridge.py reload` và `screenshot` trên `examples/design-mau` sau khi thử `tab_order.py` và `rename_field.py`.
- Chạy thật `time_visuals.py`. Trên cloud chỉ test được phần tạo câu DAX.

Mọi thử nghiệm chỉ làm trên `examples/design-mau`, rồi trả file mẫu về như cũ.
