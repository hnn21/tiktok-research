# Bàn giao: TikTok Research cho DHC

> **Dành cho Claude trên máy mới.** Đọc hết file này rồi làm tiếp từ mục "Việc cần làm". Người dùng không nhớ hết các bước, nên hãy dẫn từng bước một, bằng tiếng Việt, và tự kiểm tra trạng thái máy thay vì hỏi lại.

Cập nhật: 25/12/2026. Nhánh đang làm: `webapp`.

## Dự án là gì

Web app chạy trên một PC Windows để nghiên cứu kịch bản video TikTok của thị trường (TOP ngành, đối thủ trực tiếp) cho dòng DHC. App trả lời ba câu hỏi: đối thủ đang đăng gì, TOP ngành ra sao, video nào đang trending và được dựng thế nào. Từ đó AI đề xuất kịch bản quay.

Thiết kế đang dùng: mục 16 đến 18 của `docs/superpowers/specs/2026-12-25-market-trends-design.md`. Kế hoạch: `docs/superpowers/plans/2026-12-25-market-scripts-tiktok.md`.

## Đã xong (phần TikTok, code ngày 25/12/2026)

- Năm tab, mỗi tab một việc: Báo cáo, Kho dữ liệu, Kịch bản DHC, Lấy dữ liệu, Thiết lập. Báo cáo mở ra ở phần tổng quan, bấm vào để xem chi tiết.
- Chọn được nguồn dữ liệu: Apify hoặc TikHub (Thiết lập > Nguồn dữ liệu).
- Lấy dữ liệu có ba phần: Kênh đối thủ (5 video/tuần, kèm 2 video DHC), TOP video trong ngành (TOP 20, bóc 10 video/tuần), Link bạn cung cấp. Mỗi phần có 4 bước kèm trạng thái: quét, video, bóc kịch bản, ghi vào kho. Khi chưa chạy được, nút vẫn hiện và có ghi lý do.
- Phần TOP lấy bảng TOP tuần, Beauty & Care, Việt Nam qua TikHub. Code viết theo tài liệu công khai của TikHub, **chưa thử với khóa thật**.
- Kho dữ liệu mở đầu bằng cây content pillar, nhóm angle, kiểu hook với view thêm, trung vị và tương tác; bấm một dòng thì hai bảng bên dưới chỉ còn video của nhóm đó. Có hai bảng: Video (ngày quét, ID kênh, tên kênh, link, giờ đăng, sản phẩm) và Kịch bản (content pillar, content angle, kịch bản từng cảnh). Kịch bản bóc trước bản prompt v4 chưa có nhóm angle, trước v3 chưa có cả pillar; muốn có thì bấm Phân tích lại ở từng video, có tính phí.
- Video đối thủ và DHC được chọn để bóc theo mức vượt trội so với chính kênh đó (view chia cho trung vị các video khác của kênh trong 90 ngày, cần ít nhất 5 video). Kênh chưa đủ video đứng sau; video có cờ quảng cáo đứng cuối, ở cả phần đối thủ và TOP.
- Kịch bản mẫu: người dùng đánh dấu ở trang video, kèm lý do. AI học từ mẫu trước, nhưng không nhận lý do và không biết video nào là mẫu. Mẫu có nội dung bị cấm hoặc của DHC vẫn lưu, nhưng không đưa cho AI.
- Đối thủ và kênh DHC là hai danh sách cùng kiểu, bật tắt quét từng kênh bằng công tắc. Xóa dòng là bỏ kênh khỏi danh sách; video chưa bóc của kênh đó bị xóa sau 90 ngày.
- Video chờ được tự bóc kịch bản khi app đang mở (chuyển sang thủ công được); video đã có kết quả không bị phân tích lại.
- 160 kiểm thử qua với dịch vụ giả lập. Đã xem giao diện ở 1280 và 375 px bằng dữ liệu mẫu.
- Bản này thay báo cáo tuần HTML, chấm điểm vượt trội và so sánh cặp đối chứng cũ. Code cũ còn trong lịch sử git.

## Chưa xong

- **TikHub chưa thử thật.** Code dựa trên tài liệu và bản demo công khai của họ. Cần khóa, rồi thử 1 kênh và 1 video có giỏ hàng. Cờ quảng cáo từ TikHub mới đối chiếu trên 3 video mẫu.
- **Khóa Gemini đang ở gói miễn phí** (thấy ngày 25/12/2026): khoảng 20 lượt gọi mỗi ngày, và Google được dùng nội dung gửi lên để cải thiện sản phẩm. Cần IT bật thanh toán trước khi dùng chính thức. `gemini-3.8-flash` quá tải ở cả hai ngày thử.
- **Pháp chế cần xem việc lấy file video gắn giỏ hàng.** Hai video Garnier đã thử có ghi "Nhà quảng cáo đã tắt tính năng tải về video". Nếu không được phép: với Apify, đặt `shop_actor = ""` trong `config/settings.toml`; với TikHub thì chưa có công tắc riêng, nên không dùng TikHub để tải các video này.
- Mới thử thật 1 video giỏ hàng, 18 giây, không lời thoại, bằng `gemini-3.6-flash`. Chưa thử video có lời thoại theo mẫu mới, và chưa thử link rút gọn `vt.tiktok.com`.
- Douyin chưa làm. Nút đã có nhưng khóa, chờ thử thật 1 kênh (dưới 0,15 USD, xin duyệt trước).
- Lịch tự quét đối thủ và tự đo view chưa làm, chờ Pháp chế duyệt thu thập tự động. Hiện bấm tay.
- Chưa có danh sách kênh đối thủ thật. Pháp chế chưa duyệt `config/compliance_terms.csv`.
- Nhánh `webapp` đã gộp vào `main` ngày 25/12/2026 (commit `0951a00`).

## Việc cần làm

### Bước 1: Cài trên máy này

1. Kiểm tra `git --version` và `uv --version`. Nếu thiếu, hướng dẫn người dùng chạy `winget install Git.Git` và `winget install astral-sh.uv`, rồi mở lại terminal.
2. Xác nhận đang ở nhánh `webapp` và đã `git pull`.
3. Chạy `uv sync`, rồi `uv run pytest -q`. Kết quả đúng: `160 passed`.

### Bước 2: Khóa API

1. Nếu chưa có `.env`, chép từ `.env.example`.
2. Người dùng hoặc IT **tự điền** `GEMINI_API_KEY` và khóa của nguồn dữ liệu muốn dùng (`APIFY_TOKEN` hoặc `TIKHUB_API_KEY`). Không yêu cầu gửi khóa vào chat, không in giá trị khóa.
   - Apify: **Settings > API & Integrations**. Gói miễn phí có 5 USD credit/tháng.
   - TikHub: đăng ký ở https://tikhub.io, tạo API key trong trang tài khoản. Nạp tối thiểu 5 USD; lệnh quét kênh không nhận credit tặng.
   - Gemini: https://aistudio.google.com/apikey. Khuyên dùng gói trả phí, vì Google dùng nội dung của gói miễn phí để cải thiện sản phẩm.
3. Chỉ kiểm tra khóa có hay trống, không hiện nội dung.

### Bước 3: Chạy thử thật với một video có lời thoại

1. Hỏi người dùng trước, vì có tính phí: khoảng 0,06 đến 0,08 USD.
2. Mở app, vào **Lấy dữ liệu**, phần **Link bạn cung cấp**, dán 1 link video TikTok, bấm Chạy, xem số video và chi phí rồi bấm Bóc video.
3. Xem kịch bản ở trang chi tiết video và so với video gốc: lời nói, chữ trên hình, thời gian từng cảnh.
4. So chi phí trên app với trang Apify và Google (người dùng xem giúp), rồi sửa giá trong `config/settings.toml` nếu lệch.

`gemini-3.8-flash` từng quá tải khi thử. App tự thử lại mỗi 30 phút, tối đa 5 lần. Kết quả thử trước đó nằm ở mục 11 của thiết kế.

### Bước 4: Dùng chính thức

1. Marketing nhập đối thủ ở **Thiết lập > Đối thủ** và kênh DHC ở **Thiết lập > Kênh DHC**.
2. Mỗi tuần: bấm Chạy ở phần Kênh đối thủ và phần TOP ngành, rồi đo lại view 1 lần, vào một ngày cố định. Mỗi kênh quét 40 video ở lần đầu, sau đó 20.
3. Khi có ít nhất 10 video đã bóc, đo độ khớp với người chấm bằng `ttr review-export` và `ttr review-score`. Cần từ 80% trở lên.
4. Chỉ bật lịch tự động sau khi Pháp chế xác nhận.

## Quyết định đã chốt, không cần hỏi lại

- App chỉ mở trên PC này tại `http://127.0.0.1:8000`. Truy cập từ xa cần thiết kế riêng và IT duyệt.
- Trần mỗi tháng: Apify 5 USD, TikHub 1 USD (mức tạm đặt ngày 25/12/2026), Gemini 5 USD, 80 video được phân tích.
- AI không được biết view, điểm, tên kênh hoặc video thuộc nhóm nào.
- Số liệu ở màn hình Quay thử (trước đây là Thử nghiệm) không bao giờ gửi cho Gemini, Apify hoặc TikHub.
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
| `specs/2026-12-25-market-trends-design.md` | Thiết kế đang dùng, mục 16 đến 18 |
| `plans/2026-12-25-market-scripts-tiktok.md` | Kế hoạch phần TikTok |
| `specs/2026-12-24-tiktok-research-lean-design.md` | Thiết kế phần lõi cũ, đã được thay một phần |
| `specs/2026-12-24-tiktok-research-webapp-design.md` | Thiết kế web app |
| `plans/2026-12-24-tiktok-research-lean.md` | Kế hoạch phần lõi cũ |
| `plans/2026-12-24-tiktok-research-webapp.md` | Kế hoạch web app |

Code mẫu trong kế hoạch phần lõi đã cũ ở vài chỗ sau khi làm web app. Khi khác nhau, tin code trong `src/`.
