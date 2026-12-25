# TikTok Research cho DHC

Tool chạy trên một PC Windows: theo dõi video TikTok của đối thủ và TOP ngành, cho biết video nào đang trending, bóc kịch bản từng cảnh bằng AI và đề xuất kịch bản quay cho DHC.

## Dùng hằng ngày

1. Bấm đúp `Mo TikTok Research.cmd`. Trình duyệt mở `http://127.0.0.1:8000`.
2. Giữ cửa sổ lệnh mở khi đang dùng. Đóng cửa sổ sẽ ngắt lượt quét và hàng chờ.
3. Mỗi tab làm một việc:

| Tab | Dùng để |
|---|---|
| **Báo cáo** | Xem tổng quan: điểm chính, video đang trending, kiểu hook nhiều view, đối thủ. Bấm một dòng để xem cách dựng, hoặc mở mục Đang trending, TOP ngành, Đối thủ để xem đủ số liệu |
| **Kho video** | Tìm và lọc mọi video đã lưu, xem kịch bản từng cảnh, tải Excel |
| **Kịch bản DHC** | Xem kịch bản AI đề xuất, ghi kết quả quay thử |
| **Lấy dữ liệu** | Quét kênh, dán link TOP ngành, đo lại view, xem hàng chờ. Các việc tốn phí bắt đầu từ đây |
| **Thiết lập** | Đối thủ (Name, Link), kênh DHC, category, nguồn dữ liệu |

Mỗi tuần: quét kênh 1 lần, dán link TOP, và **đo lại view 2 lần**. Cần ít nhất hai lần đo mới biết video nào đang tăng.

Muốn có biểu tượng trên màn hình: bấm chuột phải vào file `.cmd`, chọn **Send to > Desktop (create shortcut)**.

## Cài lần đầu

1. Cài [uv](https://docs.astral.sh/uv/).
2. Chép `.env.example` thành `.env`, rồi IT điền `GEMINI_API_KEY` và khóa của ít nhất một nguồn dữ liệu: `APIFY_TOKEN` hoặc `TIKHUB_API_KEY`. Chọn nguồn ở **Thiết lập > Nguồn và lưu trữ**.
3. Trước khi quét thật, chạy thử với 2 kênh và 2 từ khóa (cần khóa Apify, tối đa 0,60 USD):

```powershell
uv run python -m tiktok_research.probe ten_kenh_1 ten_kenh_2 --keywords "tu khoa 1" "tu khoa 2"
```

## Dữ liệu

- `data/research.db`: kênh, video, view từng lần đo, hạng TOP, kịch bản và thử nghiệm. Đây là file cần sao lưu.
- `data/backups/`: bản sao tự tạo mỗi tuần khi có lượt chạy và trước mỗi lần nâng cấp cấu trúc dữ liệu, giữ 8 bản gần nhất.
- `data/videos/`: video tải về, tự xóa sau 30 ngày ở lượt quét kế tiếp.
- Excel tải từ Báo cáo hoặc Kho video, đúng theo bộ lọc đang chọn.

`config/channels.csv` và sheet Thử nghiệm cũ chỉ được nhập một lần. Sau đó hãy sửa trên web.

## Kiểm thử

```powershell
uv run pytest -q
```

Kiểm thử dùng dịch vụ giả lập và không phát sinh phí.

## Tình trạng và việc tiếp theo

Xem [BAN-GIAO.md](BAN-GIAO.md). Thiết kế và kế hoạch nằm trong `docs/superpowers/`.

## Dùng trên nhiều máy

- Chỉ quét thật trên một máy. Mỗi máy ghi chi phí riêng, nên quét ở hai nơi có thể vượt trần tháng.
- `.env` và `data/` không đi theo git. Muốn chuyển dữ liệu, tắt app rồi chép `data/research.db`.
