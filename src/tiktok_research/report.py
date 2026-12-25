"""Xuất Excel từ danh sách video đã lọc."""

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font

from tiktok_research.config import VN
from tiktok_research.market import script_text


def add_rows(sheet, header: list[str], rows: list[list]) -> None:
    for r, row in enumerate([header, *rows], start=1):
        for c, value in enumerate(row, start=1):
            cell = sheet.cell(r, c, value)
            if isinstance(value, str):
                cell.data_type = "s"  # Caption bắt đầu bằng "=" không thành công thức.
            if r == 1:
                cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"


def minute(value: datetime) -> str:
    return value.astimezone(VN).strftime("%Y-%m-%d %H:%M")


def build_workbook(videos: list[dict], k: int) -> Workbook:
    book = Workbook()
    sheet = book.active
    sheet.title = "Video"
    add_rows(
        sheet,
        ["ID video", "Ngày quét", "ID kênh", "Tên kênh", "Link video", "Ngày giờ đăng", "Sản phẩm",
         "Gắn giỏ hàng", "Tên video", "Nguồn", "Hạng TOP", "Category", "Mục đích", "Content pillar",
         "Nhóm angle", "Content angle", "Kiểu hook", "Định dạng", "CTA", "Thời lượng (giây)", "Cờ quảng cáo", "Đo lần cuối",
         "Tổng view", f"View trong {k} ngày", "View tăng/ngày", "Gấp mấy lần mức kênh", "Nhịp", "Trending",
         "Tỷ lệ tương tác", "Tỷ lệ lưu, chia sẻ", "Kịch bản", "Nên học", "Cờ tuân thủ",
         "Caption"],
        [[v["id"], minute(v["first"]), v["author_id"], v["author"], v["url"], minute(v["created"]),
          ", ".join(v["products"]), {True: "Có", False: "Không"}.get(v["shop"], ""), v["title"],
          ", ".join(v["sources"]), v["rank"], v["category"], v["goal"], v["pillar"], v["angle_group"], v["angle"],
          v["hook"], a.get("format"), a.get("cta"), v["duration"],
          "Có" if v["is_ad"] else "", minute(v["measured"]),
          v["views"], v["gain"], round(v["per_day"]), v["lift"] and round(v["lift"], 1), v["pace"], "Có" if v["trending"] else "",
          v["engagement"], v["saves"], v["state"], "\n".join(a.get("lessons", [])),
          "\n".join(f"{r['level']}: {r['content']} ({r['reason']})" for r in a.get("risks", [])),
          v["caption"]] for v in videos for a in [v["analysis"] or {}]],
    )
    done = [v for v in videos if v["analysis"]]
    add_rows(
        book.create_sheet("Kịch bản"),
        ["ID video", "Tên video", "Tên kênh", "Link video", "Content pillar", "Nhóm angle",
         "Content angle", "Kịch bản", "Kịch bản mẫu", "Lý do chọn làm mẫu"],
        [[v["id"], v["title"], v["author"], v["url"], v["pillar"], v["angle_group"], v["angle"],
          script_text(v["analysis"]["scenes"]), "Có" if v["sample"] else "",
          v["sample"]["note"] if v["sample"] else ""] for v in done],
    )
    add_rows(
        book.create_sheet("Từng cảnh"),
        ["ID", "Tên", "Cảnh", "Từ giây", "Đến giây", "Vai trò", "Hình ảnh", "Góc máy",
         "Lời nói", "Chữ trên hình", "Tác dụng"],
        [[v["id"], v["title"], i, s["start_second"], s["end_second"], s["role"], s["visual"],
          s["camera"], s["speech"], s["on_screen_text"], s["purpose"]]
         for v in done
         for i, s in enumerate(v["analysis"]["scenes"], start=1)],
    )
    return book
