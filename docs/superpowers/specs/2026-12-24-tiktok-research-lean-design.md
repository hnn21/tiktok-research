# Thiết kế: Tool nghiên cứu video TikTok, bản tinh gọn

- **Ngày:** 24/12/2026
- **Trạng thái:** Đã duyệt ngày 24/12/2026
- **Phạm vi:** DHC, ngành hàng Beauty & Personal Care, thị trường Việt Nam

## 1. Mục tiêu

Mỗi tuần, tool trả lời ba câu hỏi cho đội nội dung DHC:

1. Video nào của đối thủ vượt trội so với mức bình thường của chính kênh đó?
2. Video đó khác video thường của cùng kênh ở điểm nào?
3. Tuần này DHC nên quay thử 3–5 ý tưởng nào?

**Pilot thành công khi** sau 4 tuần:

- Marketing chọn được ít nhất 5 ý tưởng đáng quay.
- Kết quả AI khớp với người chấm ít nhất 80% trên 10 video kiểm tra.
- Chi phí không vượt 10 USD/tháng.

**Tool không chứng minh được** đối thủ bán được bao nhiêu, hoặc yếu tố nào gây ra viral. Kết quả là giả thuyết để quay thử.

## 2. Phạm vi

**Có trong bản này**

- 15 kênh, quét mỗi tuần một lần.
- Tối đa 80 video được AI phân tích mỗi tháng.
- Báo cáo Excel và HTML hằng tuần, chạy trên một máy Windows.

**Chưa làm:** dashboard web, quét từ khóa tự động, thu thập bình luận, doanh số đối thủ, tự viết kịch bản hoàn chỉnh, nhiều người dùng.

**Nhóm sản phẩm:** đề xuất bắt đầu với tẩy trang và dưỡng môi. Viên uống DHC nằm ngoài phạm vi vì thuộc nhóm thực phẩm bảo vệ sức khỏe, có đối thủ và quy định quảng cáo khác.

### Cơ cấu 15 kênh

| Nhóm | Số kênh | Lý do |
|---|---|---|
| Kênh thương hiệu đối thủ | 6 | Biết thông điệp và ưu đãi của đối thủ |
| Creator/affiliate làm nội dung cùng nhóm sản phẩm | 7 | Thường gần với nội dung bán hàng thực tế hơn |
| Kênh DHC của công ty | 2 | Làm mốc so sánh |

Tiêu chí chọn: nội dung tiếng Việt, đăng ít nhất 2 video/tuần, có ít nhất 20 video công khai.

Thương hiệu gợi ý để Marketing xem xét, chưa kiểm tra kênh:

- Tẩy trang: Bioderma, L'Oréal, Garnier, Senka, Softymo, Hada Labo.
- Dưỡng môi: Vaseline, Nivea, LipIce.

## 3. Luồng xử lý

```text
channels.csv
  → collect   Quét chỉ số qua Apify
  → score     Tính độ vượt trội, chọn video nổi bật + đối chứng
  → download  Chỉ tải video được chọn
  → analyze   AI bóc tách nội dung theo mẫu cố định
  → compare   So sánh hai nhóm
  → report    Xuất Excel + HTML
```

Mỗi bước là một lệnh riêng, đọc và ghi qua SQLite. Nếu một bước lỗi, chỉ chạy lại bước đó. Lệnh `weekly` chạy toàn bộ.

### Công nghệ

| Phần | Lựa chọn |
|---|---|
| Ngôn ngữ | Python 3.13, quản lý bằng `uv` (đã có trên máy) |
| Thu thập | Apify `clockworks/tiktok-profile-scraper` để quét kênh, `clockworks/tiktok-video-scraper` để tải từng video |
| AI | Gemini `gemini-3.8-flash`; tên model đặt trong cấu hình |
| Lưu trữ | SQLite |
| Báo cáo | Excel và HTML tĩnh |
| Lịch chạy | Chạy tay 2 tuần đầu, sau đó dùng Windows Task Scheduler |

Gemini nhận trực tiếp file video nên không cần cài Whisper hoặc FFmpeg.

### Cấu trúc thư mục

```text
config/     channels.csv, settings.toml, compliance_terms.csv
src/        collect, score, download, analyze, compare, report, db, cli
tests/      kiểm thử và dữ liệu mẫu
data/       research.db, videos/
reports/    báo cáo theo tuần
.env        khóa API, không đưa vào git
```

## 4. Dữ liệu lưu trữ

| Bảng | Nội dung chính |
|---|---|
| `channels` | username, nhóm kênh, nhóm sản phẩm, trạng thái |
| `videos` | id, kênh, link, caption, hashtag, ngày đăng, thời lượng, nhạc, `is_ad`, `is_pinned`, `is_slideshow` |
| `snapshots` | id video, thời điểm quét, view, like, bình luận, share, lưu |
| `selections` | tuần, id video, nhóm nổi bật/đối chứng, điểm, video ghép cặp |
| `analyses` | id video, kết quả JSON, model, phiên bản prompt |
| `runs` | bước chạy, thời gian, số kết quả, chi phí, lỗi |

Nếu cả 10 video quét được của một kênh đều mới hơn lần quét trước, báo cáo cảnh báo có thể đã sót video và gợi ý tăng giới hạn riêng cho kênh đó.

`snapshots` chỉ thêm mới, không ghi đè, để giữ lịch sử tăng trưởng.

## 5. Quy tắc chấm điểm

### Video hợp lệ

Loại video ghim, slideshow, video dưới 3 ngày tuổi và video có `is_ad = true`. Quảng cáo không được gắn cờ vẫn có thể lọt vào, nên báo cáo luôn ghi rõ giới hạn này.

### Điểm vượt trội

```text
điểm = view hiện tại ÷ trung vị view của các video khác cùng kênh, cùng nhóm tuổi
```

- Tuổi video tính tại lần quét gần nhất có video đó, và dùng view của chính lần quét ấy.
- Nhóm tuổi: 3–7 ngày, 8–30 ngày, 31–90 ngày.
- Cần ít nhất 5 video khác trong nhóm tuổi. Nếu thiếu, dùng toàn bộ video 3–90 ngày của kênh và gắn nhãn "độ tin cậy thấp".
- Nếu vẫn dưới 5 video, không chấm điểm.

### Chọn video mỗi tuần

Chỉ chọn từ 13 kênh ngoài công ty. Hai kênh DHC vẫn được chấm điểm và hiển thị riêng làm mốc, nhưng không trộn vào phần so sánh.

1. **Nổi bật:** điểm từ 2,0 trở lên, lấy tối đa 10 video, không quá 2 video/kênh.
2. **Đối chứng:** mỗi video nổi bật ghép một video cùng kênh có điểm 0,5–1,2; ưu tiên ngày đăng rồi thời lượng gần nhất.
3. Không ghép được thì vẫn phân tích video nổi bật, nhưng không đưa vào phần so sánh.
4. Video đã phân tích không phân tích lại.

Báo cáo hiển thị thêm tỷ lệ share, lưu, bình luận trên view và số view tăng mỗi ngày. Các chỉ số này không cộng vào điểm, để điểm luôn dễ hiểu.

## 6. Phân tích bằng AI

AI **không được biết** video thuộc nhóm nổi bật hay đối chứng, cũng không nhận chỉ số view. Nếu biết trước, AI dễ tìm lý do để khen video thắng.

### Mẫu kết quả cho mỗi video

| Nhóm | Trường |
|---|---|
| Hook 0–3 giây | Lời nói, chữ trên màn hình, hình ảnh, loại hook |
| Cấu trúc | Các đoạn theo mốc giây: vấn đề, giải pháp, demo, bằng chứng, ưu đãi, CTA |
| Hình thức | Định dạng, có người nói trước máy quay, số cảnh ước tính, loại âm thanh |
| Bán hàng | Sản phẩm, lợi ích chính, giá/ưu đãi, phản đối được xử lý, loại CTA |
| Tuân thủ | Câu hoặc hình ảnh có rủi ro, lý do, mốc giây |
| Chất lượng | Mức chắc chắn, phần không nghe hoặc nhìn rõ |

Các trường phân loại dùng danh sách cố định để đếm được:

- **Loại hook:** nêu vấn đề, câu hỏi, kết quả trước, gây tò mò, tranh luận, ưu đãi, kể chuyện, demo ngay, khác.
- **Định dạng:** review, hướng dẫn, trước/sau, so sánh, kể chuyện, hỏi đáp, unbox, hài/tình huống, cắt từ livestream, khác.
- **CTA:** giỏ hàng, bình luận, theo dõi, xem livestream, tới cửa hàng, không có, khác.

Kết quả sai mẫu được thử lại một lần. Nếu vẫn sai, đánh dấu lỗi và bỏ khỏi phần so sánh.

### So sánh

Với mỗi đặc điểm, báo cáo ghi số lượng thật ở hai nhóm, ví dụ "12/20 video nổi bật, 5/20 đối chứng".

Một đặc điểm chỉ được gọi là **"đáng thử"** khi đạt đủ:

- Có ít nhất 20 cặp video đã tích lũy.
- Xuất hiện trong ít nhất 8 video nổi bật, từ ít nhất 3 kênh.
- Tỷ lệ cao hơn nhóm đối chứng ít nhất 20 điểm phần trăm.

Khi chưa đủ, báo cáo ghi "quan sát ban đầu". Đây là ngưỡng sàng lọc, không phải kiểm định thống kê.

## 7. Báo cáo hằng tuần

**HTML, đọc trong khoảng 5 phút**

1. Ba điểm đáng chú ý nhất.
2. Danh sách video nổi bật: link, điểm, hook, lý do nên xem.
3. Đặc điểm nổi bật so với đối chứng.
4. 3–5 ý tưởng cho DHC: hook, khung cảnh quay, thông điệp, CTA và video tham chiếu.
5. Cảnh báo tuân thủ, chất lượng dữ liệu và chi phí tháng.

Mục 1 và 4 được viết bằng một lượt gọi AI riêng sau khi so sánh xong. Lượt này nhận kết quả đã tổng hợp và nhãn nhóm, không nhận dữ liệu của hai kênh DHC hoặc sheet Thử nghiệm.

**Excel:** danh sách video, kết quả phân tích, bảng so sánh và sheet **Thử nghiệm**. Marketing nhập ý tưởng đã quay, link, view, click và đơn hàng vào sheet này. Dữ liệu này nằm trên máy và không được gửi cho AI. Tool xuất file mới mỗi tuần nhưng luôn chép lại sheet Thử nghiệm từ file trước.

**Xu hướng ngành:** mỗi tuần một người xem TikTok Creative Center khoảng 15 phút và ghi vào Excel. Bước này thủ công.

## 8. Tuân thủ và bảo mật

### Quy định quảng cáo mỹ phẩm

Theo báo chí tóm tắt Nghị định 342/2025/NĐ-CP, hiệu lực từ 15/02/2026, tool gắn cờ:

- Nội dung gây hiểu nhầm mỹ phẩm là thuốc.
- Hình ảnh, trang phục, tên hoặc bài viết của cơ sở y tế, bác sĩ, dược sĩ, nhân viên y tế.
- Công dụng cần đối chiếu với hồ sơ công bố sản phẩm.

Ý tưởng dựa trên phần bị gắn cờ không được đưa vào mục đề xuất. Tool chỉ lọc sơ bộ; người phụ trách pháp lý duyệt kịch bản trước khi đăng.

Hai bài báo đã đọc không nêu cách áp dụng cho video ngắn trên TikTok hoặc danh mục từ ngữ cấm. Pháp chế cần đối chiếu văn bản gốc và duyệt `compliance_terms.csv`.

### Dữ liệu và bản quyền

- Chỉ lấy nội dung công khai; không đăng nhập, không vượt CAPTCHA, không thu thập bình luận.
- Video tải về chỉ dùng nội bộ, tự xóa sau 30 ngày. Giữ lại link và kết quả phân tích.
- Chỉ học cấu trúc, không dùng lại hình ảnh, âm thanh hoặc lời thoại.
- Khóa API nằm trong `.env`. Không gửi số liệu nội bộ cho Apify hoặc Gemini.
- Thu thập qua bên thứ ba vẫn có rủi ro về điều khoản TikTok và dữ liệu cá nhân. **Pháp chế cần xác nhận trước khi bật lịch tự động.**

## 9. Chi phí

| Khoản | Cách tính | USD/tháng |
|---|---|---|
| Quét thường kỳ | 15 kênh × 10 video × 4,3 tuần = 645 kết quả × 0,005 | ~3,2 |
| Tải video | 80 video × (3,00 + 1,30) USD/1.000, giá gói miễn phí | ~0,3 |
| Credit Apify miễn phí | Không cần thẻ, không cộng dồn | −5 |
| Gemini đầu vào | 80 video × 45 giây × ~300 token = 1,08 triệu token × 1,50 | ~1,6 |
| Gemini đầu ra | 80 video × ~3.000 token = 0,24 triệu token × 7,50 | ~1,8 |
| Gemini viết báo cáo tuần | 4–5 lượt, chỉ có văn bản | <0,2 |
| **Dự kiến phải trả** | Apify nằm trong credit miễn phí, chỉ trả Gemini | **~3–5** |

- **Tháng đầu:** lần quét nền lấy 20 video/kênh, nên tổng khoảng 795 kết quả, tương đương 4 USD. Cộng phí tải video vẫn dưới 5 USD.
- **Giá quét chưa chắc chắn:** trang của Apify ghi cả "từ 1 USD" và "5 USD" cho 1.000 kết quả. Thiết kế dùng mức cao hơn.
- **Giá Gemini** là mức áp dụng từ 01/01/2027. Số token/giây là ước tính, cần đo lại.
- **Gói Gemini miễn phí** có thể đưa phí AI về 0, nhưng Google dùng nội dung gửi lên để cải thiện sản phẩm. Mặc định dùng gói trả phí vì video có hình ảnh người thật.

### Chặn vượt chi phí

- Trần mặc định mỗi tháng: Apify 5 USD, Gemini 5 USD.
- Tool ước tính chi phí trước mỗi bước và dừng nếu vượt trần.
- Đặt thêm giới hạn chi tiêu ngay trên tài khoản dịch vụ nếu có hỗ trợ.
- Khi gần hết credit, giảm số video tải trước, giữ việc quét chỉ số để không đứt lịch sử.

## 10. Xử lý lỗi

| Tình huống | Cách xử lý |
|---|---|
| Kênh đổi tên, bị khóa hoặc trả về rỗng | Ghi lỗi, tiếp tục kênh khác, nêu trong báo cáo |
| Apify đổi tên trường dữ liệu | Dừng nếu thiếu trường bắt buộc, không ghi dữ liệu sai |
| Thiếu một chỉ số | Lưu trống, không thay bằng 0 |
| Dưới 80% kênh quét thành công | Vẫn xuất báo cáo, kèm cảnh báo ở đầu |
| Tải video thất bại | Thử lại một lần, rồi chọn video kế tiếp |
| Gemini quá tải | Chờ và thử lại tối đa 3 lần, rồi để lần chạy sau |
| Chạy trùng | Không trả tiền phân tích lại video đã có kết quả |

## 11. Kiểm thử

- **Tự động:** công thức điểm, nhóm tuổi, ghép đối chứng, trần chi phí, kiểm tra mẫu JSON, chạy lại không trùng. Dùng dữ liệu mẫu, không gọi API thật.
- **Chạy thật quy mô nhỏ:** 2 kênh, 5 video/kênh, tải và phân tích 2 video.
- **Kiểm tra AI:** một người Marketing chấm 10 video trước khi xem kết quả AI, so ba trường: loại hook, định dạng, CTA. Dưới 80% thì sửa prompt và kiểm tra bằng 10 video khác.

## 12. Các bước triển khai

| Bước | Kết quả | Điều kiện đi tiếp |
|---|---|---|
| 0. Thử dịch vụ | Biết giá quét, giá tải và các trường dữ liệu thật | Dự báo dưới 10 USD/tháng |
| 1. Thu thập và chấm điểm | Danh sách video nổi bật của 15 kênh | Marketing thấy danh sách hợp lý |
| 2. Phân tích AI | Kết quả của 10 video kiểm tra | Khớp người chấm ít nhất 80% |
| 3. Báo cáo | HTML và Excel tuần đầu | Marketing đọc và góp ý |
| 4. Chạy pilot | 4 báo cáo tuần | Đạt tiêu chí ở mục 1 |

Tài liệu của `clockworks/tiktok-video-scraper` cho phép tải theo link từng video. Bước 0 xác nhận bằng lần chạy thật. Nếu không tải được, người dùng tự lưu video đã chọn vào `data/videos/` và các bước sau giữ nguyên.

Sau pilot, chỉ nâng cấp khi có nhu cầu rõ: quét dày hơn nếu bỏ lỡ xu hướng, mua Kalodata/FastMoss nếu cần doanh số ước tính, thêm BigQuery và Power BI nếu nhiều người dùng.

## 13. Cần từ phía công ty

| Việc | Người phụ trách | Cần trước |
|---|---|---|
| Xác nhận nhóm tẩy trang và dưỡng môi | Marketing | Bước 1 |
| Danh sách 15 kênh | Marketing | Bước 1 |
| Tạo tài khoản, tự nhập khóa Apify và Gemini vào `.env` | IT | Bước 0 |
| Duyệt điều khoản thu thập và danh sách từ rủi ro | Pháp chế | Bước 4 |
| Cử một người chấm 10 video | Marketing | Bước 2 |

## 14. Nguồn đã kiểm tra ngày 24/12/2026

- Apify: https://apify.com/clockworks/tiktok-profile-scraper, https://apify.com/clockworks/tiktok-video-scraper và https://apify.com/pricing
- Gemini: https://aistudio.google.com/docs/pricing và https://aistudio.google.com/docs/video-understanding
- Quảng cáo mỹ phẩm: https://baophapluat.vn/quy-dinh-moi-ve-quang-cao-my-pham-tu-15-2.html và https://lsvn.vn/quang-cao-my-pham-khong-duoc-gay-hieu-nham-nhu-thuoc-chua-benh-a167931.html
