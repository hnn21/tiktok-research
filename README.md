# TikTok Research cho DHC

Tool chạy trên một PC Windows: theo dõi video TikTok của đối thủ và TOP ngành, cho biết video nào đang trending, bóc kịch bản từng cảnh bằng AI và đề xuất kịch bản quay cho DHC.

## Dùng hằng ngày

1. Bấm đúp `Mo TikTok Research.cmd`. Trình duyệt mở `http://127.0.0.1:8000`.
2. Giữ cửa sổ lệnh mở khi đang dùng. Đóng cửa sổ sẽ ngắt lượt quét và hàng chờ.
3. Mỗi tab làm một việc:

| Tab | Dùng để |
|---|---|
| **Báo cáo** | Xem tổng quan: điểm chính, video đang trending, kiểu hook nhiều view, đối thủ. Bấm một dòng để xem cách dựng, hoặc mở mục Đang trending, TOP ngành, Đối thủ để xem đủ số liệu |
| **Kho dữ liệu** | Hiệu quả 7 hoặc 30 ngày theo content pillar, angle, kiểu hook; bấm từng tầng để xem video của nhóm đó. Bảng Video: ngày quét, ID và tên kênh, link, giờ đăng, sản phẩm. Bảng Kịch bản: content pillar, content angle, kịch bản từng cảnh. Lọc theo kênh, sản phẩm, category, ngày đăng và tải Excel |
| **Kịch bản DHC** | Xem kịch bản AI đề xuất, danh sách Kịch bản mẫu bạn đánh dấu, ghi kết quả quay thử |
| **Lấy dữ liệu** | Ba phần, mỗi phần có nút Chạy và 4 bước kèm trạng thái: Kênh đối thủ, TOP video trong ngành, Link bạn cung cấp. Nút Dừng và công tắc tự động ở trên cùng. Bên dưới, bấm để mở: video đang chờ, đo lại view, lịch sử chạy |
| **Thiết lập** | Danh sách đối thủ và kênh DHC, mỗi kênh có công tắc bật tắt quét; category; nguồn dữ liệu |

Mỗi tuần: vào **Lấy dữ liệu**, bấm **Chạy** ở phần Kênh đối thủ và phần TOP video trong ngành, mỗi phần 1 lần, rồi **Đo lại view** 1 lần. Nên làm vào một ngày cố định để số 7 và 30 ngày sát thực tế. Phần TOP cần khóa TikHub (`TIKHUB_API_KEY`), dù nguồn đang chọn là Apify. Kịch bản đề xuất cho DHC viết riêng ở **Kịch bản DHC**, nút Viết kịch bản mới. Cần ít nhất hai lần đo mới biết video nào đang tăng.

App chọn video đối thủ để bóc theo mức vượt trội: view của video chia cho view trung vị của các video khác cùng kênh, đăng trong 90 ngày. Video có cờ quảng cáo xếp sau cùng. Đọc kịch bản xong, nếu thấy đáng học thì bấm **Lưu làm kịch bản mẫu** ở trang video và ghi lý do; AI học từ các mẫu này trước khi viết kịch bản cho DHC.

Muốn có biểu tượng trên màn hình: bấm chuột phải vào file `.cmd`, chọn **Send to > Desktop (create shortcut)**.

## Cài lần đầu

1. Cài [uv](https://docs.astral.sh/uv/).
2. Chép `.env.example` thành `.env`, rồi IT điền `GEMINI_API_KEY` và khóa của ít nhất một nguồn dữ liệu: `APIFY_TOKEN` hoặc `TIKHUB_API_KEY`. Chọn nguồn ở **Thiết lập > Nguồn dữ liệu**.
3. Trước khi quét thật, chạy thử với 2 kênh và 2 từ khóa (cần khóa Apify, tối đa 0,60 USD):

```powershell
uv run python -m tiktok_research.probe ten_kenh_1 ten_kenh_2 --keywords "tu khoa 1" "tu khoa 2"
```

## Dữ liệu

- `data/research.db`: kênh, video, view từng lần đo, hạng TOP, kịch bản và thử nghiệm. Đây là file cần sao lưu.
- `data/backups/`: bản sao tự tạo mỗi tuần khi có lượt chạy và trước mỗi lần nâng cấp cấu trúc dữ liệu, giữ 8 bản gần nhất.
- `data/videos/`: video tải về, tự xóa sau 30 ngày ở lượt quét kế tiếp.
- Excel tải từ Báo cáo hoặc Kho dữ liệu, gồm ba sheet Video, Kịch bản, Từng cảnh, đúng theo bộ lọc đang chọn.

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
