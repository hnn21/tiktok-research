# Kế hoạch ngắn: Web app nghiên cứu TikTok

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Dùng tool qua bốn màn hình web trên PC này thay cho dòng lệnh, CSV và nhập liệu vào Excel.

**Architecture:** FastAPI gọi `pipeline.App`, cùng lớp mà lệnh `ttr` dùng. SQLite giữ kênh, lượt chạy, ảnh chụp báo cáo và thử nghiệm. Một lượt chạy nền tại một thời điểm.

**Tech Stack:** FastAPI, uvicorn, Jinja2, SQLite, JavaScript thuần.

**Thiết kế:** [2026-12-24-tiktok-research-webapp-design.md](../specs/2026-12-24-tiktok-research-webapp-design.md)

## Global Constraints

- Làm trên nhánh `webapp`. Mỗi task một commit; toàn bộ kiểm thử qua trước khi commit.
- Chỉ lắng nghe `127.0.0.1`; không tải tài nguyên từ internet.
- Kiểm thử không gọi dịch vụ thật.
- Số liệu Thử nghiệm không đi vào nội dung gửi Gemini hoặc Apify.

## Các task

| Task | File chính | Kiểm thử chứng minh |
|---|---|---|
| 1. Dữ liệu và chi phí dự trù | `db.py`, `budget.py`, `analyze.py`, `brief.py` | Sao lưu rồi nâng cấp dữ liệu cũ; tắt giữa lời gọi vẫn giữ chi phí |
| 2. Kênh, khóa chạy, pipeline, ảnh chụp báo cáo, thử nghiệm | `channels.py`, `jobs.py`, `pipeline.py`, `report.py`, `experiments.py`, `cli.py` | Hai lượt cùng lúc chỉ một lượt chạy; tạm dừng kênh; nhập CSV và Excel cũ |
| 3. Khung web, Báo cáo, Kênh | `web/app.py`, `web/routes/reports.py`, `web/routes/channels.py` | Chặn nguồn lạ; giữ dữ liệu khi form lỗi; báo cáo cũ không đổi |
| 4. Chạy quét | `web/routes/runs.py`, `web/static/app.js` | Chi phí dự kiến; tiến độ; dừng; thiếu khóa |
| 5. Thử nghiệm và biểu tượng mở app | `web/routes/experiments.py`, `web/server.py`, `Mo TikTok Research.cmd` | Thêm từ ý tưởng không trùng; số liệu không gửi ra ngoài |
| 6. Kiểm tra trên trình duyệt | bốn màn hình | 1280, 1024, 375 px; bàn phím; không cuộn ngang |

Chạy thật với Apify và Gemini nằm ngoài kế hoạch này vì cần khóa API.
