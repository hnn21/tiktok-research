# Bàn giao: TikTok Research cho DHC

> **Dành cho Claude trên máy mới.** Đọc hết file này rồi làm tiếp từ mục "Việc cần làm". Người dùng không nhớ hết các bước, nên hãy dẫn từng bước một, bằng tiếng Việt, và tự kiểm tra trạng thái máy thay vì hỏi lại.

Cập nhật: 25/12/2026. Nhánh đang làm: `webapp`.

## Dự án là gì

Web app chạy trên một PC Windows để nghiên cứu video TikTok của đối thủ cho dòng DHC, ngành làm đẹp và chăm sóc cá nhân. Mỗi tuần app quét số liệu các kênh, tìm video vượt trội so với mức thường của chính kênh đó, cho AI phân tích, so với video đối chứng và đề xuất ý tưởng quay.

## Đã xong

- Phần lõi: quét, chấm điểm, tải, phân tích, so sánh, báo cáo HTML/Excel.
- Web app 4 màn hình: Báo cáo, Kênh, Chạy quét, Thử nghiệm.
- 77 kiểm thử qua với dịch vụ giả lập. Đã xem giao diện ở cỡ 1280, 1024 và 375 px.

## Chưa xong

- **Chưa từng gọi Apify hoặc Gemini thật**, vì chưa có khóa API. Giá, tên trường dữ liệu và việc tải video theo link mới chỉ lấy từ tài liệu.
- Chưa có danh sách 15 kênh thật. Nhóm sản phẩm đề xuất là tẩy trang và dưỡng môi, Marketing chưa xác nhận.
- Pháp chế chưa duyệt việc thu thập dữ liệu và `config/compliance_terms.csv`.
- Nhánh `webapp` chưa gộp vào `main`.

## Việc cần làm

### Bước 1: Cài trên máy này

1. Kiểm tra `git --version` và `uv --version`. Nếu thiếu, hướng dẫn người dùng chạy `winget install Git.Git` và `winget install astral-sh.uv`, rồi mở lại terminal.
2. Xác nhận đang ở nhánh `webapp` và đã `git pull`.
3. Chạy `uv sync`, rồi `uv run pytest -q`. Kết quả đúng: `77 passed`.

### Bước 2: Khóa API

1. Nếu chưa có `.env`, chép từ `.env.example`.
2. Người dùng hoặc IT **tự điền** `APIFY_TOKEN` và `GEMINI_API_KEY`. Không yêu cầu gửi khóa vào chat, không in giá trị khóa.
   - Apify: **Settings > API & Integrations**. Gói miễn phí có 5 USD credit/tháng.
   - Gemini: https://aistudio.google.com/apikey. Khuyên dùng gói trả phí, vì Google dùng nội dung của gói miễn phí để cải thiện sản phẩm.
3. Chỉ kiểm tra khóa có hay trống, không hiện nội dung.

### Bước 3: Chạy thử thật với 2 kênh

Hỏi người dùng tên 2 kênh công khai: một thương hiệu, một creator. Sau đó chạy:

```powershell
uv run python -m tiktok_research.probe ten_kenh_1 ten_kenh_2
```

Apify bị chặn tối đa 0,35 USD; Gemini dự kiến dưới 0,10 USD. Kết quả nằm trong `data/probe/`.

Đọc `data/probe/summary.json` và quyết định theo bảng ở **Task 3** của `docs/superpowers/plans/2026-12-24-tiktok-research-lean.md`. Đối chiếu chi phí với trang Apify và Google (người dùng xem giúp), rồi ghi giá thật vào `config/settings.toml`.

### Bước 4: Trả lời câu hỏi về chi phí

Người dùng lo số video nhiều sẽ tốn tiền tải. Hiện app chỉ tải tối đa 20 video/tuần và 80 video/tháng, không tải hết. Phần đắt là AI xem video, không phải phí tải.

Đề xuất đang chờ người dùng quyết định là lọc 3 tầng: xem số liệu của tất cả video → AI đọc caption và phụ đề của khoảng 300 video/tháng → chỉ tải và xem 40–80 video. **Chưa làm**, vì cần thử hai điều trước:

- Bao nhiêu video có sẵn phụ đề trong `videoMeta.subtitleLinks`. Actor tải video nhận `downloadSubtitlesOptions: "DOWNLOAD_SUBTITLES"`. Không dùng các lựa chọn có chữ `TRANSCRIBE`, vì tốn khoảng 0,048 USD/phút.
- Độ phân giải thấp của Gemini (`media_resolution`) có làm AI đọc sai chữ trên màn hình không.

`probe.py` và `GeminiGateway.generate` chưa hỗ trợ hai phép thử này. Hỏi người dùng trước khi thêm.

### Bước 5: Dùng chính thức

1. Marketing chốt 15 kênh: 6 thương hiệu, 7 creator, 2 kênh DHC. Nhập ở màn hình **Kênh**.
2. Mở app bằng `Mo TikTok Research.cmd`, quét tuần đầu ở màn hình **Chạy quét**.
3. Khi có ít nhất 10 video đã phân tích, đo độ khớp với người chấm bằng `ttr review-export` và `ttr review-score`. Cần từ 80% trở lên.
4. Chạy pilot 4 tuần. Chỉ bật lịch tự động sau khi Pháp chế xác nhận.

## Quyết định đã chốt, không cần hỏi lại

- App chỉ mở trên PC này tại `http://127.0.0.1:8000`. Truy cập từ xa cần thiết kế riêng và IT duyệt.
- Trần mỗi tháng: Apify 5 USD, Gemini 5 USD, 80 video được phân tích.
- AI không được biết view, điểm, tên kênh hoặc video thuộc nhóm nào.
- Số liệu ở màn hình Thử nghiệm không bao giờ gửi cho Gemini hoặc Apify.
- Không tự viết crawler, không đăng nhập TikTok, không vượt CAPTCHA, không thu thập bình luận.
- Viên uống DHC nằm ngoài phạm vi, vì quy định quảng cáo khác mỹ phẩm.
- SQLite là nguồn dữ liệu duy nhất. `channels.csv` và sheet Thử nghiệm cũ chỉ được nhập một lần.

## Lưu ý

- Chỉ quét thật trên **một máy**. Mỗi máy ghi chi phí riêng, nên quét ở hai nơi có thể vượt trần.
- `.env` và `data/` không đi theo git. Máy ở nhà chưa có dữ liệu thật, nên không cần chuyển gì.
- Kiểm thử không được gọi dịch vụ thật. Chạy toàn bộ kiểm thử trước mỗi commit.
- Hỏi người dùng trước khi gộp vào `main`.

## Tài liệu chi tiết

| File trong `docs/superpowers/` | Nội dung |
|---|---|
| `specs/2026-12-24-tiktok-research-lean-design.md` | Thiết kế phần lõi, công thức chấm điểm, chi phí |
| `specs/2026-12-24-tiktok-research-webapp-design.md` | Thiết kế web app |
| `plans/2026-12-24-tiktok-research-lean.md` | Kế hoạch phần lõi; đọc Task 3, 13 và 14 |
| `plans/2026-12-24-tiktok-research-webapp.md` | Kế hoạch web app |

Code mẫu trong kế hoạch phần lõi đã cũ ở vài chỗ sau khi làm web app. Khi khác nhau, tin code trong `src/`.
