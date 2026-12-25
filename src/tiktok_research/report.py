"""Xuất Excel từ danh sách video đã lọc."""

from openpyxl import Workbook
from openpyxl.styles import Font

from tiktok_research.config import VN


def add_rows(sheet, header: list[str], rows: list[list]) -> None:
    for r, row in enumerate([header, *rows], start=1):
        for c, value in enumerate(row, start=1):
            cell = sheet.cell(r, c, value)
            if isinstance(value, str):
                cell.data_type = "s"  # Caption bắt đầu bằng "=" không thành công thức.
            if r == 1:
                cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"


def build_workbook(videos: list[dict], k: int) -> Workbook:
    book = Workbook()
    sheet = book.active
    sheet.title = "Video"
    add_rows(
        sheet,
        ["ID", "Tên", "Kênh", "Nguồn", "Hạng TOP", "Category", "Mục đích", "Kiểu hook",
         "Định dạng", "CTA", "Ngày đăng", "Thời lượng (giây)", "Cờ quảng cáo", "Đo lần cuối",
         "Tổng view", f"View trong {k} ngày", "View tăng/ngày", "Nhịp", "Trending",
         "Tỷ lệ tương tác", "Tỷ lệ lưu, chia sẻ", "Kịch bản", "Nên học", "Cờ tuân thủ",
         "Link", "Caption"],
        [[v["id"], v["title"], v["channel"], ", ".join(v["sources"]), v["rank"], v["category"],
          v["goal"], v["hook"], a.get("format"), a.get("cta"),
          v["created"].astimezone(VN).strftime("%Y-%m-%d"), v["duration"],
          "Có" if v["is_ad"] else "", v["measured"].astimezone(VN).strftime("%Y-%m-%d %H:%M"),
          v["views"], v["gain"], round(v["per_day"]), v["pace"], "Có" if v["trending"] else "",
          v["engagement"], v["saves"], v["state"], "\n".join(a.get("lessons", [])),
          "\n".join(f"{r['level']}: {r['content']} ({r['reason']})" for r in a.get("risks", [])),
          v["url"], v["caption"]] for v in videos for a in [v["analysis"] or {}]],
    )
    add_rows(
        book.create_sheet("Kịch bản"),
        ["ID", "Tên", "Cảnh", "Từ giây", "Đến giây", "Vai trò", "Hình ảnh", "Góc máy",
         "Lời nói", "Chữ trên hình", "Tác dụng"],
        [[v["id"], v["title"], i, s["start_second"], s["end_second"], s["role"], s["visual"],
          s["camera"], s["speech"], s["on_screen_text"], s["purpose"]]
         for v in videos if v["analysis"]
         for i, s in enumerate(v["analysis"]["scenes"], start=1)],
    )
    return book
