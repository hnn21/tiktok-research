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
