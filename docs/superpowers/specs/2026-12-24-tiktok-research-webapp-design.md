# Thiết kế: Web app nghiên cứu TikTok trên PC

- **Ngày:** 24/12/2026
- **Trạng thái:** Đã duyệt ngày 24/12/2026
- **Nền tảng:** phần lõi đã code trong `E:\R&D\tiktok-research`
- **Thiết kế phần lõi:** [2026-12-24-tiktok-research-lean-design.md](2026-12-24-tiktok-research-lean-design.md)

## 1. Mục tiêu

Một người dùng trên PC này có thể quản lý kênh, chạy quét, đọc báo cáo và ghi kết quả thử nghiệm mà không cần dòng lệnh, file CSV hoặc nhập liệu vào Excel.

**Đạt khi**

1. Từ biểu tượng trên màn hình đến báo cáo gần nhất không quá 2 lần bấm.
2. Không thể vô tình chạy hai lượt quét cùng lúc.
3. Trước khi tốn tiền, người dùng luôn thấy chi phí dự kiến và số tiền còn lại trước khi chạm trần.
4. Đóng trình duyệt không làm mất lượt quét đang chạy.

**Chưa làm:** truy cập từ xa, đăng nhập, nhiều người dùng, màn hình chấm AI, sửa ngưỡng chấm điểm, sửa khóa API trên web, chỉnh sửa ý tưởng do AI viết.

**Giả định cần kiểm chứng:** một người vận hành, dùng vài lần mỗi tuần, chủ yếu trên màn hình PC. Marketing xem cùng máy hoặc nhận file Excel/HTML.

## 2. Hướng kỹ thuật

| Hướng | Ưu điểm | Nhược điểm |
|---|---|---|
| **FastAPI + trang HTML (chọn)** | Dùng lại code Python và mẫu báo cáo, ít thành phần | Tự viết giao diện |
| Streamlit | Dựng nhanh | Khó kiểm soát xác nhận chi phí và tác vụ chạy lâu |
| React + API | Giao diện linh hoạt nhất | Thêm một bộ công cụ, quá mức cần thiết |

- Thêm `fastapi`, `uvicorn`, `python-multipart`. Dùng tiếp Jinja2 và SQLite.
- JavaScript chỉ để cập nhật tiến độ và hộp xác nhận. Không tải font hoặc thư viện từ internet.
- Web chỉ gọi các hàm lõi hiện có; không chép lại công thức chấm điểm hoặc kiểm tra ngân sách.

```text
Trình duyệt → FastAPI (127.0.0.1:8000) → SQLite
                     └→ một luồng chạy nền → các bước quét hiện có → Apify / Gemini
```

## 3. Khung chung

- Thanh điều hướng cố định: **Báo cáo · Kênh · Chạy quét · Thử nghiệm**.
- Góc phải: chi phí đã ghi nhận trong tháng so với trần, ví dụ `Apify $3,20 / $5`.
- Khi có lượt quét đang chạy, mọi trang hiện một dòng trạng thái dẫn về trang Chạy quét.
- Trang mở đầu là báo cáo gần nhất. Nếu chưa có báo cáo, trang hướng dẫn ba bước: thêm kênh, kiểm tra khóa, chạy quét.

## 4. Bốn màn hình

### 4.1 Báo cáo

```text
Báo cáo tuần [2027-W02 ▾]                       [Tải Excel] [Tải HTML]
Cần lưu ý ...
Ba điểm đáng chú ý
Video nổi bật        [Tất cả kênh ▾]
Khác video thường ở đâu
Ý tưởng cho DHC      [Thêm vào thử nghiệm]
Mốc kênh DHC · Chi phí và giới hạn
```

- Tuần đang xem nằm trong địa chỉ trang để có thể đánh dấu trang.
- Báo cáo cũ hiển thị đúng dữ liệu lúc tạo, không tính lại bằng số liệu hôm nay.
- **Thêm vào thử nghiệm** chép hook, cảnh, thông điệp và CTA sang một dòng mới. Nếu đã thêm, nút đổi thành liên kết **Xem thử nghiệm**.
- Video có cờ tuân thủ không có nút tạo thử nghiệm.
- Link chỉ mở trang TikTok; app không phát lại video đã tải.

### 4.2 Kênh

| Cột | Nội dung |
|---|---|
| Kênh | Tên và link TikTok |
| Nhóm | Thương hiệu, Creator, DHC |
| Sản phẩm | Tẩy trang, Dưỡng môi hoặc nhập khác |
| Số video mỗi lần quét | Mặc định 10, lần đầu 20 |
| Lần quét gần nhất | Ngày, kết quả, cảnh báo sót video |
| Trạng thái | Đang theo dõi hoặc Tạm dừng |

- Thêm kênh bằng tên hoặc link. App tự chuẩn hóa `@Ten`, `ten` và link trang cá nhân thành cùng một tên, rồi báo ngay nếu trùng.
- Không có nút xóa. **Tạm dừng** giữ lịch sử và bỏ kênh khỏi các lần quét sau.
- Không đổi tên kênh đã có dữ liệu. Kênh đổi tên thì tạm dừng tên cũ và thêm tên mới, tránh trộn lịch sử.
- Cảnh báo nhưng không chặn khi có hơn 15 kênh đang theo dõi, kèm chi phí quét dự kiến mỗi tháng.

### 4.3 Chạy quét

```text
Tuần 2027-W02 · chưa quét
15 kênh cần quét · tối đa 20 video được phân tích
Chi phí dự kiến: Apify $0,84 · Gemini $0,86
Còn lại trước khi chạm trần: Apify $4,10 · Gemini $5,00
[Chạy quét]

Lịch sử chạy: thời gian · trạng thái · chi phí · lỗi
```

- Con số trong khung là ví dụ. App tính từ số kênh còn phải quét, hạn mức còn lại và giá trong `settings.toml`. Chi phí thật có thể cao hơn dự kiến khi phải thử lại; trần tháng mới là giới hạn mà app dùng để dừng.
- Bấm **Chạy quét** mở hộp xác nhận ghi rõ số kênh, chi phí dự kiến và số tiền còn lại. Nút xác nhận ghi **Chạy và tính phí**.
- Khi chạy, trang hiện năm bước: quét kênh, chọn video, tải video, phân tích, viết báo cáo. Riêng tải và phân tích có số lượng, ví dụ `Phân tích 7/20`.
- **Dừng sau video hiện tại** hoàn tất lời gọi đang chạy rồi dừng. App không hứa hủy ngay vì dịch vụ có thể đã tính phí.
- Chạy lại trong tuần chỉ làm phần còn thiếu, giống lệnh `ttr weekly`.
- Thiếu khóa API: nút chạy được thay bằng hướng dẫn điền `.env`. App chỉ cho biết có hoặc thiếu, không hiện giá trị khóa.
- Hết trần: giải thích dịch vụ nào đã chạm trần và phần nào chưa làm được.

### 4.4 Thử nghiệm

| Nhóm trường | Trường |
|---|---|
| Ý tưởng | Tên, hook, cảnh, thông điệp, CTA, tuần và video tham khảo |
| Thực hiện | Trạng thái, ngày đăng, link video của công ty |
| Kết quả | Ngày đo, view, click, đơn hàng, ghi chú |

- Trạng thái: **Ý tưởng → Đang quay → Đã đăng → Đã đo**; có thể chọn **Bỏ**.
- App tính tỷ lệ click trên view và đơn trên click. Thiếu số hoặc mẫu số bằng 0 thì để trống.
- Trước trạng thái **Đã đăng**, form nhắc xác nhận pháp lý đã duyệt kịch bản và lưu ngày xác nhận.
- Thiếu dữ liệu đơn hàng không ngăn việc lưu.
- Có thể lọc theo trạng thái. Xóa một thử nghiệm cần xác nhận và nêu tên thử nghiệm; thao tác này không hoàn tác được.
- Đây là số liệu nội bộ: chỉ lưu trong SQLite và file Excel trên máy, **không bao giờ đưa vào nội dung gửi Gemini hoặc Apify**.

## 5. Trạng thái giao diện

| Trạng thái | Báo cáo | Kênh | Chạy quét | Thử nghiệm |
|---|---|---|---|---|
| Trống | Hướng dẫn ba bước | Nút thêm kênh đầu tiên | "Chưa có lượt chạy" | Link tới ý tưởng tuần này |
| Đang xử lý | Dòng trạng thái chung | Nút lưu báo đang lưu | Bước và số lượng | Nút lưu báo đang lưu |
| Lỗi | Nêu tuần không đọc được | Lỗi cạnh trường, giữ dữ liệu đã nhập | Nguyên nhân và cách tiếp tục | Lỗi cạnh trường, giữ dữ liệu đã nhập |
| Cảnh báo | Thiếu kênh, tin cậy thấp | Sót video, quá 15 kênh | Gần hoặc chạm trần | Chưa có duyệt pháp lý |

- Dùng được bằng bàn phím; hộp xác nhận nhận và trả lại vị trí con trỏ đúng chỗ.
- Tiến độ và lỗi được thông báo cho trình đọc màn hình; không chỉ dựa vào màu.
- Dùng đầy đủ ở 1280 px, tốt ở 1024 px. Ở 375 px vẫn đọc và thao tác chính được, bảng chuyển thành danh sách.

## 6. Thay đổi dữ liệu và phần lõi

| Bảng | Thay đổi |
|---|---|
| `channels` | Thêm số video mỗi lần quét; dùng `active` cho tạm dừng |
| `jobs` | Mới: trạng thái, bước, tiến độ, thời gian, lỗi, ghi chú, tín hiệu còn sống |
| `reports` | Mới: ảnh chụp dữ liệu báo cáo của từng tuần dưới dạng JSON |
| `experiments` | Mới: các trường ở mục 4.4 |
| `runs` | Thêm trạng thái dự trù/hoàn tất và liên kết tới `jobs` |

1. **SQLite trở thành nguồn kênh duy nhất.** Lần mở đầu, app nhập `channels.csv` nếu có. Sau đó web và lệnh `ttr` đều đọc SQLite; sửa CSV không còn tác dụng. Code hiện tại đang tắt mọi kênh không có trong CSV, nên phải bỏ hành vi này.
2. **Một khóa chạy chung.** Web và lệnh `ttr` đều đăng ký trong `jobs`, và SQLite chỉ cho một lượt ở trạng thái đang chạy. Nhờ vậy lịch tự động không chạy trùng với web.
3. **Dự trù chi phí trước khi gọi dịch vụ.** Code hiện tại ghi chi phí sau lời gọi, nên tắt máy giữa chừng có thể làm sót chi phí. Bản mới ghi mức ước tính trước, rồi thay bằng chi phí thật; nếu bị ngắt, mức ước tính được giữ lại.
4. **Báo cáo được lưu nguyên trạng.** Web, HTML và Excel cùng đọc từ một ảnh chụp dữ liệu. Chạy lại báo cáo tuần sẽ thay ảnh chụp của chính tuần đó.
5. **Thử nghiệm chuyển sang SQLite.** Lần đầu, app nhập sheet Thử nghiệm mới nhất nếu có và báo số dòng đã nhập. Sau đó sheet này trong Excel là bản xuất, có ghi chú rằng sửa ở đây không cập nhật app. Sheet Xu hướng vẫn nhập tay và được giữ như hiện nay.
6. **Sao lưu trước khi nâng cấp dữ liệu.** App chép `research.db` sang file có ngày giờ trước khi thay cấu trúc.

Mỗi lượt chạy dùng kết nối SQLite riêng. Bật chế độ WAL để đọc báo cáo khi đang quét.

## 7. Mở và tắt app

- Người dùng bấm đúp `Mo TikTok Research.cmd`. File này chạy `uv run ttr web`, chờ app sẵn sàng rồi mở trình duyệt.
- Nếu app đã chạy, biểu tượng chỉ mở trang. Nếu cổng 8000 bị phần mềm khác dùng, app báo rõ và không tự tắt phần mềm đó.
- Cửa sổ lệnh phải mở trong lúc dùng. Đóng tab trình duyệt không ảnh hưởng lượt quét; đóng cửa sổ lệnh sẽ ngắt.
- Lượt không còn tín hiệu sống trong 2 phút được đánh dấu **Bị ngắt**. App không tự chạy lại để tránh phát sinh phí; người dùng bấm **Chạy tiếp**.

## 8. Bảo mật

- Chỉ lắng nghe `127.0.0.1`, không có tùy chọn mở ra mạng trong bản này.
- Chỉ nhận tên máy `localhost` và `127.0.0.1`. Mọi thao tác ghi kiểm tra nguồn trang và mã chống giả mạo, để website khác không thể ra lệnh cho app.
- Caption, kết quả AI và ghi chú luôn được hiển thị dưới dạng chữ, không chạy như mã.
- Link video phải là `https` và thuộc `tiktok.com`.
- Khóa API không xuất hiện trong trang, nhật ký hoặc thông báo lỗi.
- App không có đăng nhập, nên ai dùng được tài khoản Windows này đều xem được dữ liệu. Nên khóa màn hình khi rời máy.
- Muốn mở từ xa phải có thiết kế riêng về đăng nhập, mã hóa đường truyền và phê duyệt của IT.

## 9. Cấu trúc code

```text
src/tiktok_research/
  pipeline.py      Chạy các bước, báo tiến độ; web và CLI cùng dùng
  jobs.py          Khóa chạy, tín hiệu còn sống, dừng, lượt bị ngắt
  channels.py      Thêm, sửa, tạm dừng, nhập từ CSV
  experiments.py   Lưu, kiểm tra, nhập từ Excel
  web/
    app.py         Khởi tạo và bảo vệ yêu cầu
    routes/        reports, channels, runs, experiments
    templates/     Khung chung và bốn màn hình
    static/        CSS và JavaScript nội bộ
```

`cli.py` chỉ còn đọc tham số và gọi `pipeline.py`. Các module quét, chấm điểm và phân tích giữ nguyên trách nhiệm.

## 10. Kiểm thử và tiêu chí nghiệm thu

Kiểm thử tự động dùng dịch vụ giả lập. Bộ 38 kiểm thử hiện có phải tiếp tục qua; chỉ sửa kiểm thử khi hành vi được chủ ý thay đổi ở mục 6.

1. Khi hai yêu cầu chạy đến cùng lúc, chỉ một lượt được tạo và chỉ một lượt gọi dịch vụ.
2. Khi lịch `ttr weekly` chạy trong lúc web đang quét, lệnh dừng với thông báo rõ ràng và không tốn phí.
3. Khi app bị tắt giữa lời gọi Apify hoặc Gemini, chi phí dự trù vẫn được tính vào trần tháng.
4. Khi đóng tab lúc đang quét rồi mở lại, trang hiện đúng tiến độ hiện tại.
5. Khi tạm dừng kênh, lần quét sau bỏ qua kênh đó và báo cáo cũ không đổi.
6. Khi nhập cùng kênh bằng tên và link, app chỉ lưu một kênh.
7. Khi lưu form lỗi, dữ liệu đã nhập vẫn còn và lỗi nằm cạnh trường liên quan.
8. Số view, click và đơn trong Thử nghiệm không xuất hiện trong bất kỳ nội dung nào gửi ra ngoài.
9. Yêu cầu ghi từ website khác hoặc thiếu mã chống giả mạo bị từ chối.
10. Dữ liệu cũ được sao lưu và chuyển đủ số kênh, video, phân tích và dòng thử nghiệm.
11. Chỉ dùng bàn phím vẫn thêm được kênh, chạy quét, dừng và lưu thử nghiệm.
12. Bốn màn hình không bị cuộn ngang ở 1280, 1024 và 375 px.

## 11. Thứ tự triển khai

| Bước | Kết quả | Điều kiện |
|---|---|---|
| 0 | Chạy thử Apify và Gemini thật với 2 kênh | Cần khóa API |
| 1 | Nâng cấp dữ liệu, dự trù chi phí, khóa chạy, `pipeline.py` | Kiểm thử phần lõi qua |
| 2 | Khung web, Báo cáo và Kênh | Dùng được với dữ liệu giả lập |
| 3 | Chạy quét | Đạt tiêu chí 1–4 |
| 4 | Thử nghiệm và biểu tượng mở app | Đạt toàn bộ tiêu chí |
| 5 | Chạy thật một tuần với Marketing | Bước 0 đạt |

Bước 1–4 có thể làm khi chờ khóa API. Nếu Bước 0 cho thấy trường dữ liệu khác tài liệu, phần cần sửa nằm chủ yếu ở `collect.py`. Pháp chế vẫn cần xác nhận trước khi bật lịch tự động.
