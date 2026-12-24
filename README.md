# TikTok Research cho DHC

Tool chạy trên một PC Windows: quét kênh TikTok công khai, tìm video vượt trội, phân tích bằng AI và xuất báo cáo tuần.

## Dùng hằng ngày

1. Bấm đúp `Mo TikTok Research.cmd`. Trình duyệt mở `http://127.0.0.1:8000`.
2. Giữ cửa sổ lệnh mở khi đang dùng. Đóng cửa sổ sẽ ngắt lượt quét.

Muốn có biểu tượng trên màn hình: bấm chuột phải vào file `.cmd`, chọn **Send to > Desktop (create shortcut)**.

## Cài lần đầu

1. Cài [uv](https://docs.astral.sh/uv/).
2. Chép `.env.example` thành `.env`, rồi IT điền `APIFY_TOKEN` và `GEMINI_API_KEY`.
3. Trước khi quét thật, chạy thử với 2 kênh:

```powershell
uv run python -m tiktok_research.probe ten_kenh_1 ten_kenh_2
```

## Dữ liệu

- `data/research.db`: kênh, chỉ số, phân tích, báo cáo và thử nghiệm. Đây là file cần sao lưu.
- `data/backups/`: bản sao tự tạo trước mỗi lần nâng cấp cấu trúc dữ liệu.
- `data/videos/`: video tải về, tự xóa sau 30 ngày ở lượt quét kế tiếp.
- `reports/`: file HTML và Excel. Chỉ sheet **Xu hướng** được nhập tay trong Excel.

`config/channels.csv` và sheet Thử nghiệm cũ chỉ được nhập một lần. Sau đó hãy sửa trên web.

## Kiểm thử

```powershell
uv run pytest -q
```

Kiểm thử dùng dịch vụ giả lập và không phát sinh phí.

## Tình trạng và việc tiếp theo

Phần lõi và web app đã xong trên nhánh `webapp`, mới kiểm thử với dịch vụ giả lập. Việc còn lại:

1. Điền khóa vào `.env`, rồi chạy thử Apify và Gemini thật với 2 kênh. Xem cách đọc kết quả ở Task 3 trong `docs/superpowers/plans/2026-12-24-tiktok-research-lean.md`.
2. Trong lần thử đó, kiểm tra thêm: bao nhiêu video có sẵn phụ đề, và độ phân giải thấp có làm AI đọc sai chữ không. Kết quả quyết định có thêm tầng đọc phụ đề trước khi tải video hay không.
3. Marketing chốt 15 kênh. Pháp chế xác nhận trước khi bật lịch tự động.

Thiết kế và kế hoạch nằm trong `docs/superpowers/`.

## Dùng trên nhiều máy

- Chỉ quét thật trên một máy. Mỗi máy ghi chi phí riêng, nên quét ở hai nơi có thể vượt trần tháng.
- `.env` và `data/` không đi theo git. Muốn chuyển dữ liệu, tắt app rồi chép `data/research.db`.
