# Thiết kế: Theo dõi đối thủ và xu hướng ngành, 7 ngày và 30 ngày

- **Ngày:** 25/12/2026
- **Trạng thái:** Đã duyệt ngày 25/12/2026. **Quét từ khóa không đạt Bước 0. Mục 16 đến 18 là hướng thay thế; chỗ nào khác các mục trước thì theo các mục này.** Mục 17, 18 và mockup chờ duyệt, chưa code
- **Nền tảng:** nhánh `webapp`
- **Thiết kế trước:** [phần lõi](2026-12-24-tiktok-research-lean-design.md), [web app](2026-12-24-tiktok-research-webapp-design.md). Khi khác nhau, bản này thay thế.

## 1. Mục tiêu

Mỗi tuần, báo cáo trả lời được ba câu hỏi:

1. Đối thủ trực tiếp đang làm gì trong 7 ngày và 30 ngày gần đây?
2. Video nào đang đứng đầu trong ngành tẩy trang và dưỡng môi, cũng theo hai mốc đó?
3. Góc nội dung nào đang tăng?

**Đạt khi**

- Chi phí niêm yết không quá 8 USD/tháng, trong đó Apify không quá 5 USD, kể cả tháng có 5 lần quét.
- Hướng ngành bị lỗi thì báo cáo đối thủ vẫn ra bình thường.
- Marketing thấy ít nhất 6 trong 10 video TOP ngành là liên quan.

**Chưa làm:** TOP toàn nền tảng, hashtag và nhạc thịnh hành, đọc phụ đề, quét bình luận, bảng lấy từ Creative Center. Creative Center có bảng video Việt Nam 7/30 ngày, nhưng công cụ quét bảng đó cần cookie đăng nhập, trái với quyết định "không đăng nhập TikTok".

## 2. Hai hướng

| | Đối thủ | Ngành |
|---|---|---|
| Nguồn | 15 kênh đã chọn | Tối đa 5 từ khóa tìm kiếm |
| Công cụ Apify | `clockworks/tiktok-profile-scraper` | `clockworks/tiktok-scraper` |
| Quét mỗi tuần | 10 video mới nhất/kênh | 8 video nhiều lượt thích nhất trong tuần/từ khóa |
| Lần quét đầu mỗi tháng | 20 video/kênh, thay cho 10 | Thêm 20 video nhiều lượt thích nhất trong tháng/từ khóa |
| Video được AI xem | 3 cặp nổi bật và đối chứng | 4 video |

- **7 ngày và 30 ngày tính theo ngày đăng** tại thời điểm làm báo cáo, không theo tên lần quét. Hai mốc dùng chung dữ liệu nên không phải quét hai lần. Theo cách chia nhóm tuổi sẵn có, "7 ngày" là video dưới 8 ngày tuổi, "30 ngày" là dưới 31 ngày tuổi, nên không video nào rơi vào khoảng trống.
- Số liệu của video không xuất hiện trong lần quét mới nhất có thể đã cũ. Báo cáo ghi ngày lấy số liệu bên cạnh.
- Từ khóa gợi ý, Marketing chốt: `nước tẩy trang`, `dầu tẩy trang`, `sáp tẩy trang`, `son dưỡng môi`, `mặt nạ ngủ môi`.

## 3. Luồng xử lý

```text
collect   Quét kênh                       (có sẵn, thêm lần quét sâu đầu tháng)
market    Quét từ khóa                    (mới)
label     AI đọc caption, gắn góc nội dung (mới)
score     Chọn video đối thủ, rồi video ngành
download  Tải tối đa 10 video/tuần
analyze   AI xem video
report    Báo cáo hai hướng
```

Lọc ba tầng để giữ chi phí thấp: xem số liệu của tất cả → AI đọc tối đa 400 caption/tháng → tải và xem 10 video/tuần, khoảng 43 video/tháng.

## 4. Quy tắc chọn video

### Đối thủ

Giữ cách chấm điểm hiện có: view chia cho trung vị view của các video khác cùng kênh, cùng nhóm tuổi. Thay đổi:

| Quy tắc | Hiện tại | Mới | Lý do |
|---|---|---|---|
| Tuổi video nổi bật | Tới 90 ngày | Tới 30 ngày | Đúng mục đích xem 7 và 30 ngày. Mức thường của kênh vẫn tính trên 90 ngày |
| View tối thiểu của video nổi bật | Không có | 5.000 | Kênh ít view dễ có video "nổi bật" giả |
| Số video nổi bật mỗi tuần | 10 | 3 | Giảm chi phí |
| Tối đa mỗi kênh | 2 | 1 | Ba video đến từ ba kênh |

Video dưới 3 ngày tuổi vẫn hiện trong bảng 7 ngày nhưng chưa được chấm điểm, như hiện nay.

Mức 5.000 view là điểm khởi đầu, chưa có dữ liệu để chứng minh. Xem lại sau 4 tuần.

### Ngành

Video được đưa vào bảng TOP khi: ngôn ngữ caption là tiếng Việt, không phải quảng cáo hoặc tài trợ được gắn cờ, không phải ảnh ghép, đăng trong 30 ngày và AI đánh giá là đúng ngành. Bảng xếp theo view/ngày, tính bằng tổng view chia cho tuổi video, tối thiểu 1 ngày.

Mỗi tuần chọn 4 video để AI xem, từ 10.000 view trở lên:

| | Lan nhanh nhất | Kênh nhỏ bật lên |
|---|---|---|
| Đăng trong 7 ngày | 1 video | 1 video |
| Đăng từ 8 đến 30 ngày | 1 video | 1 video |

- **Lan nhanh nhất:** view/ngày cao nhất.
- **Kênh nhỏ bật lên:** view chia số người theo dõi cao nhất, chỉ tính kênh từ 1.000 người theo dõi. Cột này tìm nội dung hay, thay vì chỉ tìm kênh lớn.
- Ô nào trống thì lấy video có view/ngày cao nhất còn lại. Mỗi creator tối đa 1 video.
- Video của 15 kênh đang theo dõi vẫn hiện trong bảng TOP, nhưng không chiếm 4 suất này.
- Video đã chọn ở tuần trước không chọn lại.

Video ngành **không có đối chứng**, nên không đưa vào phần so sánh và không bao giờ được gọi là "đáng thử".

## 5. AI đọc caption

Mỗi lần gọi gồm 25 video, chỉ gửi caption và hashtag. **Không gửi view, tên kênh hoặc nguồn video**, giống nguyên tắc hiện có. AI trả về:

| Trường | Giá trị |
|---|---|
| Đúng ngành | Có, không |
| Sản phẩm | Tẩy trang, dưỡng môi, khác |
| Góc nội dung | Review, so sánh/xếp hạng, hướng dẫn, trước/sau, ưu đãi, cảnh báo, kiến thức/thành phần, kể chuyện/hài, khác |

- Mỗi video chỉ đọc một lần. Video ngành được đọc trước, rồi đến video đối thủ đăng trong 30 ngày.
- Nếu AI trả sai mẫu, thử lại một lần. Nếu vẫn sai, video để trống và được đọc ở lần sau.
- Video ngành chưa được đọc thì không được chọn tải, để không tốn tiền cho video lạc đề.

### Khi nào gọi là "đang tăng"

So tỷ lệ của từng góc nội dung ở video đăng trong **7 ngày** với video đăng từ **8 đến 30 ngày**. Hai nhóm không chồng nhau. Phải đạt đủ:

- Mỗi nhóm có ít nhất 20 video đúng ngành.
- Góc đó có trong ít nhất 6 video của 7 ngày gần đây, từ ít nhất 4 kênh.
- Tỷ lệ cao hơn ít nhất 15 điểm phần trăm.

Chưa đủ thì ghi "quan sát ban đầu". Đây là ngưỡng sàng lọc, không phải kiểm định thống kê. Mẫu chỉ gồm video đã đứng đầu tìm kiếm, nên nó cho biết điều gì phổ biến trong nhóm TOP, không chứng minh điều gì tạo ra view.

## 6. Báo cáo và giao diện

Không thêm màn hình mới.

**Báo cáo**, theo thứ tự:

1. Cần lưu ý và ba điểm đáng chú ý.
2. **Đối thủ đang làm gì:** bảng 7 ngày và bảng 30 ngày. Mỗi kênh một dòng: số video thấy được, view trung vị, góc nội dung hay dùng nhất, link video cao view nhất. Kênh có thể bị sót video thì ghi "ít nhất".
3. Video nổi bật của đối thủ (có sẵn).
4. **Ngành đang chuộng gì:** TOP 10 của 7 ngày, TOP 10 của 30 ngày và bảng góc nội dung.
5. Nổi bật khác đối chứng, ý tưởng cho DHC, mốc kênh DHC, chi phí (có sẵn).

- Phần tổng hợp của AI nhận hai nhóm dữ liệu tách riêng và phải ghi rõ mỗi nhận định đến từ đối thủ hay ngành. Ý tưởng được dẫn video từ cả hai nhóm, trừ video có cờ tuân thủ.
- Excel thêm hai sheet: **Đối thủ 7-30 ngày** và **TOP ngành**. Sheet Xu hướng nhập tay được giữ nguyên.
- Báo cáo cũ không có phần mới vẫn mở được.

**Màn hình Kênh:** thêm ô **Từ khóa theo dõi ngành**, mỗi dòng một từ khóa, tối đa 5, kèm chi phí dự kiến. Để trống thì app chỉ chạy hướng đối thủ.

**Màn hình Chạy quét:** thêm hai bước vào tiến độ. Chi phí dự kiến gồm cả quét từ khóa và đọc caption.

## 7. Thay đổi dữ liệu và code

Thêm một bản nâng cấp vào cuối `MIGRATIONS`. App tự sao lưu trước, như hiện nay.

| Bảng | Thay đổi |
|---|---|
| `videos` | Bỏ ràng buộc phải thuộc bảng `channels`, vì video ngành đến từ creator lạ. Thêm `fans` và `language` |
| `selections` | Cho phép vai trò mới `market` |
| `market_scans` | Mới: thời điểm quét, mốc 7 hoặc 30 ngày, số kết quả, lỗi |
| `market_hits` | Mới: video, từ khóa, thời điểm thấy |
| `caption_labels` | Mới: video, đúng ngành, sản phẩm, góc nội dung, model, ngày |
| `meta` | Lưu danh sách từ khóa |

SQLite không sửa trực tiếp được ràng buộc, nên `videos` và `selections` được tạo lại rồi chép dữ liệu sang trong cùng một giao dịch.

| File | Thay đổi |
|---|---|
| `market.py` (mới) | Từ khóa, quét, chọn 4 video, bảng TOP, góc đang tăng |
| `label.py` (mới) | Đọc caption theo lô |
| `collect.py` | Quét sâu ở lần đầu mỗi tháng; lưu thêm `fans`, `language`; tính `isSponsored` là quảng cáo |
| `score.py` | View tối thiểu và giới hạn 30 ngày cho video nổi bật |
| `pipeline.py` | Hai bước mới; ước tính chi phí |
| `download.py` | Giữ lại tiền cho cả quét kênh và quét từ khóa của các tuần sau |
| `brief.py`, `report.py`, mẫu báo cáo | Phần ngành và bảng 7/30 ngày |
| `cli.py` | Lệnh `ttr market` và `ttr label` |
| `web/routes/channels.py`, mẫu trang | Ô từ khóa và chi phí |
| `probe.py` | Thử từ khóa ở Bước 0 |

`analyze.py` không cần biết video thuộc nhóm nào, nên AI vẫn đánh giá mù.

### Cấu hình thay đổi

| Khóa | Hiện tại | Mới |
|---|---|---|
| `apify.usd_per_result` | 0,005 | 0,003, **chỉ sau khi Bước 0 xác nhận** |
| `apify.usd_per_search_result` | Chưa có | 0,0063 |
| `apify.first_results_per_channel` | 20, chỉ lần đầu tiên | 20, lần đầu mỗi tháng |
| `gemini.max_videos_per_month` | 80 | 50 |
| `gemini.max_captions_per_month` | Chưa có | 400 |
| `select.max_outliers`, `max_per_channel` | 10, 2 | 3, 1 |
| `select.min_views`, `outlier_max_age_days` | Chưa có | 5.000, 30 |

Kênh có số video mỗi lần quét được đặt riêng vẫn dùng số đó, kể cả lần đầu tháng.

## 8. Chi phí

Giá Apify đọc từ trang công khai của công cụ ngày 25/12/2026, gói miễn phí. Giá quét từ khóa gồm 0,0037 kết quả + 0,0013 lọc ngày + 0,0013 xếp theo lượt thích, **giả định phụ phí tính trên từng video**.

| Khoản | Tháng thường (4,3 lần quét) | Tháng có 5 lần quét |
|---|---|---|
| Quét kênh | 795 video: 2,39 | 900 video: 2,70 |
| Quét từ khóa | 272 video: 1,71 | 300 video: 1,89 |
| Tải video | 43 video: 0,18 | 50 video: 0,21 |
| **Apify** | **4,28** | **4,80** |
| AI xem video | 1,84 | 2,14 |
| AI đọc 400 caption | 0,44 | 0,44 |
| AI viết tổng hợp | 0,19 | 0,23 |
| **Gemini** | **2,47** | **2,80** |
| **Tổng niêm yết (USD)** | **6,76** | **7,61** |

- Nếu credit miễn phí 5 USD của Apify áp dụng được toàn bộ, số phải trả là khoảng **2,5–2,8 USD/tháng** cho Gemini.
- Quét kênh, quét từ khóa và tải video sát trần 5 USD. Thêm kênh hoặc từ khóa phải giảm phần khác hoặc nâng trần.
- Khi gần hết tiền, thứ tự ưu tiên là quét kênh, quét từ khóa, rồi tải video.
- Trần tháng 5 USD cho mỗi dịch vụ và cách dự trù chi phí trước khi gọi được giữ nguyên.

## 9. Xử lý lỗi

| Tình huống | Cách xử lý |
|---|---|
| Quét từ khóa lỗi, đổi tên trường hoặc hết trần | Ghi cảnh báo, hướng đối thủ chạy tiếp |
| Một từ khóa không có kết quả | Ghi cảnh báo nêu từ khóa đó |
| Chạy lại trong tuần | Không quét lại mốc đã thành công |
| Video có ở cả hai hướng | Lưu một lần, đọc và phân tích một lần |
| Thiếu số người theo dõi | Không xét ô "kênh nhỏ bật lên", không coi là 0 |
| Đọc caption lỗi | Bảng TOP ghi "chưa phân loại", không chọn tải video ngành tuần đó |

## 10. Tuân thủ

- Quét từ khóa thu dữ liệu của creator **ngoài** danh sách 15 kênh, nên Pháp chế cần duyệt riêng phần này.
- Chỉ lưu tên kênh, số người theo dõi, caption, link và số liệu video. Không lưu ảnh đại diện, tiểu sử hoặc bình luận.
- Video ngành của creator ngoài danh sách, nếu không được chọn phân tích, sẽ bị xóa khỏi cơ sở dữ liệu sau 90 ngày. Pháp chế có thể rút ngắn thời hạn này.
- Các quyết định khác giữ nguyên: không đăng nhập, không vượt CAPTCHA, viên uống DHC ngoài phạm vi, số liệu Thử nghiệm không gửi ra ngoài.

## 11. Bước 0: thử dữ liệu thật trước khi làm tiếp

Mở rộng `probe.py` để thử 2 kênh và 2 từ khóa, mỗi từ khóa 10 video trong 7 ngày. Apify bị chặn tối đa **0,60 USD**; Gemini dự kiến dưới 0,10 USD. Thử lại từ khóa bằng `probe --keywords ... --country VN`, không quét lại kênh; mỗi lần thử lại bị chặn ở 0,50 USD, là mức thấp nhất công cụ tìm kiếm chấp nhận, và phải hỏi người dùng trước.

| Kiểm tra | Đi tiếp | Nếu không đạt |
|---|---|---|
| Giá thật mỗi video từ khóa | Không quá 0,0076 USD | Giảm số từ khóa, tính lại chi phí |
| Giá thật mỗi video kênh | Khoảng 0,003 USD | Giữ 0,005 và giảm số kênh hoặc từ khóa |
| Đúng 7 ngày và tiếng Việt | Ít nhất 14/20 video | Thử thêm tùy chọn quốc gia VN (+0,0013 USD/video), thử lại một lần |
| Marketing chấm liên quan | Ít nhất 12/20 video | Đổi từ khóa, thử lại một lần |
| Có view, ngày đăng, số người theo dõi | Có đủ | Thiếu view hoặc ngày: dừng. Thiếu người theo dõi: bỏ ô "kênh nhỏ bật lên" |

Nếu thử lại vẫn không đạt, chuyển sang **phương án A**: giữ hướng đối thủ, TOP ngành do người xem tay và ghi vào sheet Xu hướng.

### Kết quả ngày 25/12/2026 (chưa xong)

Apify đã tốn khoảng 0,41 USD. Dữ liệu thô nằm trong `data/probe/`, không đi theo git.

| Kiểm tra | Kết quả |
|---|---|
| Quét kênh | Đạt: 0,003 USD/video, đủ trường, có số người theo dõi |
| Giá quét từ khóa | Đạt: 0,0063 USD/video; phụ phí tính trên từng video |
| Chất lượng từ khóa ("son dưỡng", "kẽm", "dầu gội") | **Không đạt:** 27/27 video trong 7 ngày, nhưng chỉ 5 tiếng Việt và 0 liên quan ngành |
| Thử lại từ khóa từ Việt Nam ("son dưỡng môi", "dầu gội") | **Không đạt:** 5/20 tiếng Việt, 0/20 liên quan. Dừng cách này |
| Bảng Trending Videos của Creative Center | Bản công khai có Việt Nam, 7/30 ngày, ngành Beauty & Care, nhưng chỉ hiện 4 video khi chưa đăng nhập |
| Tải video từ bảng chung mọi ngành | 4/4 tải được bằng mã video; cả 4 có cờ `isAd` |
| Tải video của kênh | 0/2 video gắn giỏ hàng (`SHOP_VIDEO_MISSING_MEDIA`), 2/2 video không gắn giỏ hàng |
| Gemini xem video | `gemini-3.8-flash` quá tải (503, 504). `gemini-3.7-flash` bóc được kịch bản 10 cảnh của video 71 giây: 6.695 token vào, 4.278 token ra, khoảng 0,04 USD theo giá 3.8 trong cấu hình; giá 3.7 chưa kiểm tra |

Cần đổi thiết kế, chờ người dùng duyệt:

- `isAd` có ở 5/5 video Garnier và 2/5 video Trinh Meow. Loại mọi video có cờ này sẽ làm kênh thương hiệu mất hết dữ liệu.
- Video gắn giỏ hàng chỉ có số liệu và caption; không chọn để tải.
- Công cụ tìm kiếm từ chối chạy khi mức chặn dưới 0,50 USD, nên app phải ngừng quét từ khóa khi số tiền còn lại trong tháng thấp hơn mức đó.

Yêu cầu người dùng làm rõ sau Bước 0, chưa đưa vào các mục trên:

- Ưu tiên TOP 10–20 video xu hướng tại Việt Nam trong ngành, và bóc **kịch bản chi tiết** từng video theo cảnh.
- Với đối thủ: số video đăng, chất lượng và lưu lượng trong 7 ngày và 30 ngày.
- "TOP 7 ngày" của Creative Center là video được xem nhiều trong 7 ngày qua, không phải video đăng trong 7 ngày qua. Trong 4 video đã kiểm tra có video đăng từ tháng 4/2026.

## 12. Kiểm thử và nghiệm thu

Kiểm thử tự động dùng dịch vụ giả lập. 77 kiểm thử hiện có phải tiếp tục qua; chỉ sửa kiểm thử của hành vi được chủ ý đổi ở mục 4 và 7.

1. Nâng cấp cơ sở dữ liệu cũ giữ đủ kênh, video, số liệu, lựa chọn và phân tích.
2. Quét từ khóa lỗi thì báo cáo đối thủ vẫn được tạo, có cảnh báo.
3. Video 4.999 view không được chọn làm nổi bật; 5.000 view thì được.
4. Video 31 ngày tuổi không được chọn, nhưng vẫn góp vào mức thường của kênh.
5. Bốn suất ngành không lấy video của kênh đang theo dõi, video lạc đề, hoặc hai video cùng creator.
6. Video 7,5 ngày tuổi được tính vào nhóm 7 ngày và chỉ thuộc một nhóm khi tính góc đang tăng.
7. Lần quét đầu tháng lấy 20 video/kênh, các lần sau lấy 10; chạy lại không quét trùng.
8. Nội dung gửi Gemini khi đọc caption không có view, tên kênh hoặc nguồn video.
9. Tháng có 5 lần quét không vượt trần 5 USD của Apify theo giá cấu hình.
10. Báo cáo cũ vẫn mở được; các trang không cuộn ngang ở 1280, 1024 và 375 px.

## 13. Thứ tự triển khai

| Bước | Kết quả | Điều kiện |
|---|---|---|
| 0 | Kết quả thử thật | Duyệt thiết kế, người dùng chốt 2 kênh và 2 từ khóa |
| 1 | Nâng cấp dữ liệu, quét từ khóa, ô nhập từ khóa | Bước 0 đạt |
| 2 | Đọc caption và chọn video theo quy tắc mới | Kiểm thử qua |
| 3 | Báo cáo hai hướng, Excel | Kiểm thử qua |
| 4 | Chạy thật một tuần, Marketing chấm TOP 10 | Ít nhất 6/10 liên quan |
| 5 | Pilot 4 tuần | Pháp chế duyệt trước khi bật lịch tự động |

Với 3 cặp mỗi tuần, cần khoảng 7 tuần mới đủ 20 cặp để phần đối thủ có thể kết luận "đáng thử". Pilot 4 tuần chỉ cho quan sát ban đầu.

## 14. Cần từ phía công ty

| Việc | Người phụ trách | Cần trước |
|---|---|---|
| Duyệt thiết kế này | Người dùng | Bước 0 |
| Chốt 5 từ khóa và 15 kênh | Marketing | Bước 4 |
| Duyệt quét theo từ khóa và thời hạn lưu 90 ngày | Pháp chế | Bước 5; nên hỏi trước Bước 0 |

## 15. Nguồn đã kiểm tra ngày 25/12/2026

- https://apify.com/clockworks/tiktok-scraper
- https://apify.com/clockworks/tiktok-profile-scraper
- https://apify.com/clockworks/tiktok-video-scraper
- https://apify.com/doliz/tiktok-creative-center-scraper (lý do không dùng)
- Giá Gemini lấy từ `config/settings.toml`, chưa kiểm tra lại hôm nay.

## 16. Hướng thay thế: nghiên cứu kịch bản, lưu trữ và tự động phân tích

Người dùng duyệt phương án ngày 25/12/2026 và yêu cầu thêm: lưu trữ dữ liệu, không phân tích lại video đã phân tích, tự động phân tích. Bản xem trước: [mockup](../../mockups/2026-12-25-nghien-cuu-kich-ban.html).

**Bỏ:** quét từ khóa (`market_scans`, `usd_per_search_result`, ô từ khóa) và cách chọn 4 video ngành ở mục 4.

### Nguồn video mỗi tuần, bắt đầu với son dưỡng môi

| Nguồn | Cách lấy | Số video AI xem |
|---|---|---|
| Cùng sản phẩm, TOP ngành | Người dùng dán link | 10 |
| Đối thủ | App quét kênh | 5 |
| DHC, để tìm khoảng trống | App quét kênh | 5 video lần đầu, sau đó khoảng 2 video mới/tuần |

### Lưu trữ và không phân tích lại

- Khóa của kho là **mã video TikTok**, không phải link. Link có tham số, link rút gọn và link lặp đều quy về mã trước khi gọi Gemini. Link rút gọn chưa được thử thật.
- Video có kết quả thì mọi báo cáo dùng lại. Cập nhật view hoặc đổi model, đổi câu hỏi AI **không** tự kích hoạt phân tích lại.
- Chỉ nút **Phân tích lại**, có xác nhận chi phí, mới gọi AI lần nữa. Bản cũ được giữ, báo cáo cũ không đổi.
- Đã có sẵn: `analyses` lưu một dòng mỗi video và `analyze.py` bỏ qua video đã có dòng. Cần thêm: nhiều phiên bản cho một video, nguồn và mục đích của video.
- Giữ không thời hạn: kịch bản, số liệu, caption, link của video đã phân tích; báo cáo; kịch bản quay. MP4 giữ 30 ngày như cấu hình hiện tại. Video chưa phân tích của creator ngoài danh sách vẫn xóa sau 90 ngày theo mục 10.
- Sao lưu kho mỗi tuần một bản, giữ 8 bản. Hiện app chỉ sao lưu khi nâng cấp dữ liệu.
- Giới hạn: cùng một video đăng lại dưới mã khác vẫn bị coi là video mới.

### Tự động phân tích

| Cơ chế | Mặc định | Quy tắc |
|---|---|---|
| Phân tích khi có video mới | Bật | Hàng chờ xử lý từng video, bỏ qua video đã có |
| Thử lại khi dịch vụ quá tải | Bật | Mỗi 30 phút, tối đa 5 lần, rồi báo người dùng |
| Quét đối thủ và viết báo cáo, 08:00 thứ Hai | Khóa | Chỉ mở khi Pháp chế duyệt việc thu thập |

- Trạng thái video: đang chờ, đang phân tích, đã phân tích, không tải được, lỗi cần xem.
- Tắt app giữa chừng không làm mất hàng chờ. Mở lại thì chạy tiếp; lịch bị lỡ chạy bù một lần.
- Máy phải bật và app phải mở. Trần tháng 5 USD mỗi dịch vụ vẫn chặn trước khi gọi.
- Video gắn giỏ hàng không tải được: lưu số liệu và caption, cho phép chọn file MP4 mà công ty có quyền dùng.

### Chi phí ước tính mỗi tháng (USD)

Khoảng 64 video thị trường và đối thủ, cộng 9 video DHC; 0,042–0,055 mỗi video.

| Apify | Gemini | Tổng |
|---|---|---|
| ~3,7: quét kênh 2,4; tải 0,3; đo lại view 1,0 | ~3,3–4,2 (tháng đầu tới ~4,5) | ~7–8 |

Tháng có 5 tuần: Apify khoảng 4,3.

Trần số video mỗi tháng giữ 80, thay cho mức 50 ở mục 7.

### Kiểm thử thêm

1. Dán cùng video bằng ba dạng link chỉ tạo một phân tích và một lần gọi Gemini.
2. Chạy lại tuần cũ không gọi Gemini cho video đã có kết quả.
3. Phân tích lại giữ bản cũ; hủy ở hộp xác nhận thì không tốn phí.
4. Dịch vụ quá tải: thử lại đủ 5 lần rồi dừng, không vượt trần.
5. Tắt app khi đang có hàng chờ, mở lại thì chạy tiếp và không phân tích trùng.
6. Lịch tuần không chạy khi chưa được mở khóa.

## 17. Báo cáo theo từng video, trending và tra cứu

Người dùng yêu cầu ngày 25/12/2026: thấy cụ thể từng video đối thủ, TOP video ngành, video đang trending kèm cách dựng kịch bản; báo cáo linh hoạt; dữ liệu lưu để truy vấn.

### Kiểm tra app hiện tại

| Yêu cầu | Kết quả |
|---|---|
| Video đối thủ | Chưa đạt. Thử với 10 video quét thật ngày 25/12 (Garnier 5, Trinh Meow 5): lưu 10, `load_stats` chỉ giữ 1, chọn 0. `isAd` loại cả 5 video Garnier |
| TOP video ngành | Chưa có. `videos` chỉ nhận video của kênh đã khai báo |
| Đang trending | Chưa có bảng. `daily_growth` đã tính view/ngày nhưng chỉ cho video được chọn |
| Cách dựng kịch bản | Một phần. Có hook và đoạn; thiếu hình ảnh, góc máy, chữ trên hình của từng cảnh |
| Báo cáo linh hoạt | Chưa có. Chỉ đổi tuần và tải Excel |
| Lưu database | Một phần. Đã lưu video, mọi lần đo và báo cáo trong SQLite; thiếu hạng TOP, kịch bản chi tiết, phiên bản phân tích và màn hình tra cứu |

### Màn hình

| Màn hình | Nội dung |
|---|---|
| Báo cáo | Đang trending, TOP ngành, đối thủ, kịch bản đề xuất. Đổi được ngày số liệu, 7/30 ngày, sản phẩm |
| Tra cứu video | Mọi video đã lưu. Lọc theo nguồn, nhịp, kênh, sản phẩm, hook, mục đích, quảng cáo, ngày; xếp; gộp nhóm; tải Excel. Bộ lọc nằm trên địa chỉ trang nên lưu dấu trang được |
| Chi tiết video | Số liệu, view qua từng lần đo, kịch bản từng cảnh, điều DHC học được |
| Nạp và lưu trữ | Dán bảng TOP theo thứ tự hạng, hàng chờ, tự động, danh sách dữ liệu được lưu |

Màn hình Kênh và Chạy quét hiện có được giữ, mở từ Nạp và lưu trữ. Thử nghiệm giữ nguyên.

### Cách tính

- **View tăng/ngày:** view thêm giữa hai lần đo gần nhất, chia số ngày. Video mới đo một lần thì tính từ ngày đăng.
- **Nhịp:** so với lần tính trước. Từ 1,2 lần là đang tăng, từ 0,8 lần trở xuống là hạ nhiệt, còn lại là ổn định. Mới đo một lần thì ghi "mới".
- **Đang trending:** đang tăng hoặc mới, và từ 5.000 view/ngày. Ba ngưỡng này là điểm khởi đầu, xem lại sau 4 tuần.
- **View trong 7/30 ngày:** view hiện tại trừ view ở lần đo gần nhất trước mốc đầu. Thiếu lần đo thì ghi "chưa đủ số đo", không coi là 0.
- Trending chỉ xét video app đã lưu, không phải toàn TikTok.
- Video có `isAd` được tính, chọn và ghi nhãn; không còn bị loại.

### Dữ liệu và chi phí thêm

- Bảng mới `rankings`: ngày, bảng xếp hạng, mốc 7/30, hạng, mã video. `videos` bỏ ràng buộc với `channels`, thêm nguồn.
- Kịch bản lưu từng cảnh thành dòng riêng để tìm và gộp: giây, vai trò, hình ảnh, góc máy, lời nói, chữ, tác dụng.
- Đo lại view tối đa 40 video đang theo dõi, 2 lần/tuần, trong 30 ngày: 40 × 8,6 × 0,003 ≈ 1,0 USD/tháng. Lịch tự động khóa tới khi Pháp chế duyệt; có nút đo thủ công.

### Kiểm thử thêm

1. Video có `isAd` xuất hiện trong bảng đối thủ, có nhãn, và được chọn.
2. Nhịp đúng tại ngưỡng 0,8 và 1,2; video một lần đo không bị gọi là đang tăng.
3. Thiếu lần đo ở mốc đầu thì không hiện số 0.
4. Tổng view trong Tra cứu khớp Báo cáo với cùng bộ lọc.
5. Đổi ngày số liệu về quá khứ không dùng lần đo sau ngày đó.
6. Tải Excel chỉ gồm video khớp bộ lọc.

## 18. Màn hình Theo dõi: nền tảng, category, đối thủ

Người dùng yêu cầu ngày 25/12/2026: nhập đối thủ theo hai cột name và link; nơi hiển thị và chọn category; nơi chọn nền tảng TikTok hoặc Douyin.

### Giao diện

- **Nền tảng:** nút chọn TikTok hoặc Douyin ở Theo dõi và Báo cáo; bộ lọc ở Tra cứu có thêm "Cả hai". Báo cáo không trộn hai nền tảng trong một bảng xếp hạng.
- **Category:** danh sách có ô chọn, số video và ô thêm mới. Category bật mới hiện ở Báo cáo và Tra cứu. Tắt chỉ ẩn, không xóa dữ liệu. AI gắn category cho từng video theo danh sách này. Thực phẩm chức năng bị khóa, chờ Pháp chế.
- **Đối thủ:** bảng hai cột **Name** và **Link**, mỗi nền tảng một danh sách. Dán được hai cột từ Excel. Báo lỗi ngay tại ô khi thiếu tên, sai link, sai nền tảng hoặc trùng kênh; còn lỗi thì chưa lưu gì.
- Bỏ một dòng là tạm dừng quét, không xóa video và kịch bản cũ.
- Kênh DHC vẫn khai báo ở màn hình Kênh hiện có, để không bị tính là đối thủ.

### Dữ liệu và code

| Chỗ | Thay đổi |
|---|---|
| `channels` | Thêm `platform`, `name`, `url`. Khóa đổi từ `username` sang nền tảng + mã kênh, vì tên kênh có thể trùng giữa hai nền tảng |
| `videos`, `rankings` | Thêm `platform` |
| `categories` | Bảng mới: tên, đang bật |
| `parse_username` | Giữ cho TikTok, thêm cách đọc link `douyin.com/user/...` và link rút gọn `v.douyin.com` |
| `collect.py` | Gọi công cụ theo nền tảng, đưa hai kiểu dữ liệu về cùng cấu trúc |
| `download.py` | Tải từ link CDN của Douyin, có hạn từ khoảng 1 giờ đến 1 ngày tùy công cụ, nên phải tải ngay sau khi quét |

### Douyin: đã kiểm tra trên trang công khai của Apify, chưa chạy thử

| Công cụ | Giá gói miễn phí | Ghi chú |
|---|---|---|
| `rowfinch/douyin-scraper` | 0,003/video + 0,003/kênh + 0,001 cho lượt xem | Rẻ nhất, nhưng mới 47 người dùng, chưa có đánh giá. Gói miễn phí: 25 kết quả/lượt, 5 lượt/tháng |
| `natanielsantos/douyin-scraper` | 0,007/video | 7.200 người dùng, 3,8 sao; có tùy chọn lượt xem và tải video |
| `zen-studio/douyin-profile-scraper` | 0,00699/video | Gói miễn phí chỉ xem trước 5 lượt; lượt xem 0 nghĩa là không có số |

- Douyin ẩn lượt xem ở trang cá nhân. Thiếu lượt xem thì app ghi "không có số", tính nhịp bằng lượt thích và ghi rõ đơn vị; không coi 0 là số thật.
- Ước tính với công cụ rẻ nhất: 10 video/kênh/tuần ≈ 0,18 USD/kênh/tháng. Giới hạn gói miễn phí đủ khoảng 2 kênh, mỗi tuần một lượt, chưa gồm đo lại view hoặc tải video. Nhiều hơn cần gói Apify trả phí.
- TOP Douyin theo category chưa có nguồn miễn phí đã kiểm chứng. Bản đầu dùng cách dán link.
- Bước thử trước khi code phần Douyin: 1 kênh, 10 video, có lượt xem, tải 1 video, bóc kịch bản và dịch sang tiếng Việt. Chi phí dự kiến dưới 0,15 USD; xin người dùng duyệt trước khi chạy.

### Thứ tự

Làm TikTok trước, dữ liệu có sẵn cột `platform`. Bật Douyin sau khi bước thử đạt.

### Kiểm thử thêm

1. Dán hai cột từ Excel tạo đúng số dòng; một dòng sai thì không dòng nào được lưu.
2. Cùng kênh viết hoa, có tham số hoặc dấu gạch cuối vẫn bị nhận là trùng.
3. Cùng tên kênh ở hai nền tảng không đè dữ liệu nhau.
4. Tắt rồi bật category không mất video.
5. Lượt xem Douyin bằng 0 hoặc trống không làm video bị xếp là hạ nhiệt.
6. Nâng cấp cơ sở dữ liệu cũ gán mọi kênh là TikTok và giữ đủ video.

### Khác biệt khi code phần TikTok (25/12/2026)

- Khóa của `channels` vẫn là `username`. Mã kênh Douyin dài hơn 24 ký tự nên không trùng tên kênh TikTok. Không thêm cột `url`, vì link TikTok suy ra được từ tên kênh.
- `rankings` không có cột `platform`, vì lấy được từ `videos`.
- Nhãn "Mới" chỉ dùng cho video đăng trong 30 ngày. Video cũ hơn mới đo một lần ghi "Chưa đủ số đo".
- Nút Douyin hiện ở Theo dõi nhưng khóa. Báo cáo và Tra cứu chưa có bộ lọc nền tảng vì mới có TikTok.
- Lịch quét đối thủ và đo lại view chưa có, chỉ có nút bấm tay, chờ Pháp chế.

### Video gắn giỏ hàng (thử thật ngày 25/12/2026)

- `clockworks/tiktok-video-scraper` lấy qua bản web nên báo `SHOP_VIDEO_MISSING_MEDIA`, không có file và phụ đề.
- `scraptik/tiktok-api` lấy qua nguồn của app điện thoại, 0,002 USD mỗi video. Thử 2/2 video Garnier: có file MP4 đủ hình và tiếng.
- App chỉ gọi công cụ thứ hai khi công cụ đầu báo lỗi giỏ hàng. Đặt `shop_actor = ""` để tắt.
- Loại `novi/fast-tiktok-api` vì tài liệu của họ nói có vượt CAPTCHA.
- Cả hai video có cờ `allow_download = false`, kèm dòng "Nhà quảng cáo đã tắt tính năng tải về video". Chờ Pháp chế cho ý kiến.

### Chọn nguồn dữ liệu Apify hoặc TikHub (25/12/2026)

- `tikhub.py` nhận và trả cùng kiểu dữ liệu với cổng Apify, nên phần chọn video, đo view và bóc kịch bản không đổi. Lựa chọn lưu ở bảng `meta`, khóa `data_source`.
- TikHub tính 0,001 USD mỗi lượt gọi: tới 20 video của một kênh, hoặc một video lẻ kèm link phát. Phản hồi lỗi không bị tính phí theo tài liệu của họ; app vẫn tính phí khi hết thời gian chờ vì không biết chắc.
- Khóa sai hoặc hết tiền thì dừng lượt chạy và báo rõ. Lỗi tạm thời thì thử 3 lần, sau đó để hàng chờ thử lại.
- Quét TOP ngành tự động và Douyin qua TikHub chưa làm.

### Chia lại màn hình (25/12/2026)

- Lý do: kênh đối thủ sửa được ở hai nơi, nút quét nằm trong Nạp và lưu trữ, Báo cáo có ba bảng gần giống Tra cứu, kịch bản đề xuất nằm cuối Báo cáo.
- Năm tab: Báo cáo, Kho video, Kịch bản DHC, Lấy dữ liệu, Thiết lập. Mỗi form chỉ có ở một màn hình, có kiểm thử giữ quy tắc này.
- Báo cáo: tổng quan trước, chi tiết theo `?xem=trending|top|doi-thu`. Chỉ so sánh kiểu hook khi có ít nhất hai kiểu, mỗi kiểu từ 3 video.

### Đơn giản hóa Thiết lập và Lấy dữ liệu (25/12/2026)

- Lý do: người dùng không thấy nút chạy và dừng, không phân biệt được tự động với thủ công, phải xóa dòng để ngừng quét, và trang kênh DHC lẫn cả đối thủ.
- Lấy dữ liệu gộp bốn mục con thành một trang `/chay`. Nút Chạy và Dừng luôn hiện; chưa chạy được thì nút mờ và có lý do. Trang chỉ có một khối chính (trạng thái, Chạy, Dừng, 3 bước, công tắc tự động); thêm video, video chờ, đo lại view, lịch sử thu thành từng dòng, mỗi lúc mở một mục. Bỏ nút quét kênh riêng vì Chạy đã gồm việc này. Link dán vào mặc định là video lẻ, chỉ ghi hạng TOP khi người dùng chọn. Các trang `/nap`, `/nap/hang-cho`, `/nap/do-lai` đã bỏ.
- Chỉ bóc kịch bản có chế độ tự động. Quét kênh và đo view chỉ có thủ công tới khi Pháp chế duyệt.
- Đối thủ và kênh DHC dùng chung một bảng: Tên, Link, công tắc Quét (lưu ngay), Xóa. Link của kênh đã lưu không sửa được; đổi kênh thì xóa rồi thêm mới.
- Đối thủ đã tắt quét vẫn hiện trong Báo cáo khi còn dữ liệu.

### Ba phần lấy dữ liệu và hai bảng trong kho (25/12/2026)

- Người dùng chốt: ba phần (kênh đối thủ, TOP ngành, link cung cấp), mỗi phần đi qua quét, video, bóc kịch bản, ghi vào kho. Mỗi tuần bóc 5 video đối thủ và 10 video TOP. Content pillar theo danh sách cố định, content angle do AI viết, lời nói chỉ tóm ý.
- Cột `part` ở `queue` và `videos` ghi phần đã đưa video vào. Bấm Chạy ở phần nào chỉ bóc video của phần đó. Lượt tự động làm lần lượt từng phần.
- Phần TOP gọi `/api/v1/tiktok/ads/get_top_contents_list` của TikHub: bảng tuần, `country_code=VN`, nhãn `11002` (Beauty & Care), xếp theo lượt xem. Bảng chốt vào chủ nhật giờ UTC; chưa có thì lùi tối đa 3 tuần. Sau đó đọc từng video trong TOP 20 để lưu số liệu, rồi chọn 10 video hạng cao chưa có trong kho. Khoảng 0,02 USD mỗi tuần, chưa gồm tải video và Gemini.
- Tài liệu TikHub chỉ nêu tên `entityInfos` và `itemInfo.itemID`, nên app chỉ dùng hai trường này và đọc số liệu qua lệnh xem một video. **Chưa thử với khóa thật.**
- `videos` thêm `author_id`, `author_name`, `has_shop`. Ngày quét là lần đo đầu tiên. Sản phẩm lấy từ kết quả AI; cờ giỏ hàng chỉ có khi nguồn là Apify, và Apify không trả tên sản phẩm trong giỏ.
- `VideoAnalysis` thêm `content_pillar`, `content_angle`, prompt `v3`. Kịch bản cũ không tự bóc lại.
- Link dán tay không còn ghi hạng TOP. Bước viết kịch bản đề xuất không còn chạy kèm trên web; bấm ở Kịch bản DHC. Lệnh `ttr weekly` giữ như cũ và chưa gồm TOP.

### Kho dữ liệu theo cây nội dung (25/12/2026)

- Người dùng chốt thứ tự content pillar, content angle, kiểu hook; kênh và sản phẩm là bộ lọc. "Gộp theo" cũ đã bỏ.
- Angle tự do không gộp được, nên `VideoAnalysis` thêm `content_angle_group` theo danh sách cố định, prompt `v4`. Câu `content_angle` vẫn giữ.
- Bấm một dòng thì mở tầng dưới và lọc luôn hai bảng Video, Kịch bản. Trạng thái nằm trên địa chỉ trang, không cần JavaScript.
- Bốn số ở đầu trang và cây tính theo bộ lọc, không đổi khi chọn một nhánh. Nhóm dưới 3 video có thanh nhạt và ghi "ít video".
- View trong 7 hoặc 30 ngày là view ở lần đo cuối của video trừ view ở đầu kỳ, kỳ tính lùi từ lần đo cuối đó. Video đăng trong kỳ thì lấy toàn bộ view. Không có số đúng ngày đầu kỳ thì chia đều giữa hai lần đo hai bên, nếu cách nhau tối đa 14 ngày. Lần đo cuối cũ từ 7 ngày trở lên thì ghi "Chưa đủ số đo". Báo cáo và Excel dùng chung cách tính này.
- Trước đó, mốc đầu kỳ lấy lần đo gần nhất trước ngày đó dù cách bao lâu, và video lâu không đo bị ghi tăng 0.
- Lịch thu thập: quét kênh và đo lại view mỗi tuần một lần, ngày cố định. Mỗi kênh quét 40 video lần đầu, sau đó 20, để kênh đăng dưới 20 video/tuần không bị sót. "Đo lại view" theo dõi mỗi video 45 ngày, 40 video mỗi lần, vì 30 ngày không đủ để có cả số đầu và cuối kỳ 30 ngày.
- Bộ lọc "Ngày đăng" (`moi=1`) chỉ lấy video đăng trong khoảng đang xem, dùng được ngay sau lần quét đầu.

### Chọn video vượt trội và Kịch bản mẫu (25/12/2026)

- Mục đích cuối là tìm kịch bản tốt, nên video được chọn theo mức vượt trội so với chính kênh, thay cho view tăng/ngày vốn nghiêng về kênh lớn. Mức kênh là view trung vị của các video khác cùng kênh, đăng trong 90 ngày, không có cờ quảng cáo, từ 5 video trở lên.
- Đây là thứ tự ưu tiên, không phải ngưỡng: tuần không có video vượt trội thì vẫn bóc đủ số video đã đặt.
- Phần TOP giữ thứ hạng của TikTok, chỉ đẩy video có cờ quảng cáo xuống sau. Video TOP thường đến từ kênh chưa có đủ video để so.
- Bảng mới `samples(video_id, note, marked_at)`. Mẫu mới cho phép viết lại kịch bản DHC; sửa lý do thì không.
