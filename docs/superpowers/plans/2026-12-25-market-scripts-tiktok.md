# Kế hoạch: nghiên cứu kịch bản thị trường, phần TikTok

> Thực hiện trực tiếp trong phiên ngày 25/12/2026. Mỗi bước: viết kiểm thử, thấy lỗi, viết code, chạy lại toàn bộ.

**Mục tiêu:** App thật làm được những gì mockup đã duyệt, cho TikTok: khai báo đối thủ và category, nạp link TOP, tự bóc kịch bản từng cảnh, thấy video đang trending, tra cứu và tải Excel.

**Cách làm:** Giữ khung sẵn có (SQLite, `App.run` dưới khóa chung, FastAPI/Jinja). Thay lõi "nổi bật so với đối chứng" bằng hàng chờ một-video-một-lần và một hàm tính số liệu dùng chung cho Báo cáo, Tra cứu và Excel.

## Ràng buộc

- Trần mỗi tháng: Apify 5 USD, Gemini 5 USD, 80 video được phân tích.
- AI không được biết view, điểm, tên kênh hoặc video thuộc nhóm nào.
- Số liệu Thử nghiệm không gửi ra ngoài. Không tự viết crawler, không đăng nhập TikTok, không thu bình luận.
- Kiểm thử không gọi dịch vụ thật. Không commit khi người dùng chưa yêu cầu.
- Quét và đo lại theo lịch: khóa, chờ Pháp chế. Chỉ có nút bấm tay.

## Quyết định khi lập kế hoạch

| Việc | Quyết định | Lý do |
|---|---|---|
| Khóa của `channels` | Giữ `username`, thêm `platform` và `name` | Mã kênh Douyin dài hơn 24 ký tự nên không trùng tên TikTok; không cần dựng lại bảng |
| Nguồn của video | Suy ra từ `rankings` và `channels`, không lưu cột riêng | Một video có thể vừa là TOP vừa của đối thủ |
| Phiên bản phân tích | `analyses` giữ bản mới nhất, bản cũ chuyển sang `analysis_history` | Mọi truy vấn hiện có vẫn đúng |
| Mốc 7/30 ngày | So theo ngày Việt Nam, không theo giờ | Quét sáng thứ Hai lệch vài phút không làm mất mốc |
| Hai lần đo cách nhau dưới 12 giờ | Chỉ lấy lần sau | Tránh nhịp tăng giả |
| Video cũ hơn 30 ngày mới đo một lần | Ghi "Chưa đủ số đo", không gọi là "Mới" | Video viral năm ngoái không bị coi là đang trending |
| Cờ tuân thủ | Hai mức: "không dùng", "cần đối chiếu" | Video mỹ phẩm nào cũng có công dụng cần đối chiếu; loại hết thì không còn gì để học |
| Báo cáo tuần cũ, cặp đối chứng | Bỏ (`score.py`, `compare.py`, `brief.py`) | Mục 16 thay thế; chưa từng có dữ liệu thật |

## Các bước

1. **Dữ liệu** (`db.py`, `config`): bản nâng cấp 2 gồm `channels.platform/name`, `videos` bỏ ràng buộc kênh, `rankings`, `queue`, `scenes`, `analysis_history`, `scripts`, `categories`. Sao lưu mỗi tuần, giữ 8 bản.
2. **Theo dõi** (`tracking.py`): `categories`, `save_categories`, `competitors`, `save_competitors`.
3. **Nạp link** (`intake.py`): `check_links(conn, text, resolve)`, `save_links(conn, check, period, now)`, `enqueue`.
4. **Hàng chờ** (`process.py`, `analyze.py`, `schema.py`): `workable`, `process`, `try_later`, `save_analysis`.
5. **Số liệu** (`market.py`): `load`, `search`, `group`, `competitor_table`; `pick.py`: chọn 5 đối thủ + DHC mỗi tuần, `measure`.
6. **Kịch bản quay** (`ideas.py`): `make_scripts`.
7. **Web**: Báo cáo, Tra cứu, Chi tiết video, Kịch bản quay, Theo dõi, Nạp và lưu trữ; Excel; luồng nền tự xử lý hàng chờ.
8. **Kiểm tra**: toàn bộ kiểm thử, mở app với dữ liệu mẫu ở 1280 và 375 px, cập nhật README và BAN-GIAO.
