"""Nguồn dữ liệu TikHub. Nhận và trả cùng kiểu dữ liệu với Apify, nên phần còn lại không phải đổi."""

import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import httpx

from tiktok_research.budget import AccountProblem
from tiktok_research.gateways import ActorResult, save_mp4

HOST = "https://api.tikhub.io"
PAGE = 20
TRIES = 3


def play_links(aweme: dict) -> list[str]:
    """Link phát video trong dữ liệu của app TikTok, có cả với video gắn giỏ hàng."""
    video = aweme.get("video") or {}
    return (video.get("play_addr_h264") or video.get("play_addr") or {}).get("url_list") or []


def top_ids(data: dict) -> list[str]:
    """Mã video trong bảng TOP, theo thứ hạng. TikHub có thể bọc kết quả thêm một lớp data."""
    rows = data.get("entityInfos") or (data.get("data") or {}).get("entityInfos") or []
    return [str(info["itemID"]) for row in rows if (info := row.get("itemInfo") or {}).get("itemID")]


def to_item(aweme: dict) -> dict:
    """Đổi một video từ kiểu của app TikTok sang kiểu mà collect.store đang đọc."""
    author = aweme.get("author") or {}
    name = author.get("unique_id")
    video_id, created = str(aweme.get("aweme_id") or ""), aweme.get("create_time")
    stats, video = aweme.get("statistics") or {}, aweme.get("video") or {}
    commerce = aweme.get("commerce_info") or {}
    return {
        "id": video_id,
        "webVideoUrl": f"https://www.tiktok.com/@{name}/video/{video_id}" if name else None,
        "createTimeISO":
            datetime.fromtimestamp(created, timezone.utc).isoformat() if created else None,
        "authorMeta": {"name": name, "id": author.get("uid"), "nickName": author.get("nickname")}
                      if name else None,
        "text": aweme.get("desc"),
        "hashtags": [{"name": t.get("hashtag_name")} for t in aweme.get("text_extra") or []
                     if t.get("hashtag_name")],
        "musicMeta": {"musicName": (aweme.get("music") or {}).get("title")},
        "videoMeta": {
            "duration": video["duration"] / 1000 if video.get("duration") else None,
            "downloadLinks": play_links(aweme),
        },
        "playCount": stats.get("play_count"), "diggCount": stats.get("digg_count"),
        "commentCount": stats.get("comment_count"), "shareCount": stats.get("share_count"),
        "collectCount": stats.get("collect_count"),
        # ad_source=1 xuất hiện ở cả hai video mà Apify báo là quảng cáo, và vắng ở video thường.
        "isAd": bool(aweme.get("is_ads") or aweme.get("ad_aweme_source")
                     or commerce.get("ad_source") or commerce.get("branded_content_type")),
        "isPinned": bool(aweme.get("is_top")),
        "isSlideshow": bool(aweme.get("image_post_info")),
    }


class OutOfMoney(Exception):
    """Đã tới mức tối đa cho phép của lượt này."""


class TikHubGateway:
    def __init__(self, token: str, usd_per_request: float, client: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._client = client or httpx.Client(timeout=60)
        self._token, self._price, self._sleep = token, usd_per_request, sleep
        self._paid, self._limit = 0, 0

    def run(self, actor: str, run_input: dict, max_charge_usd: float) -> ActorResult:
        self._paid, self._limit = 0, int(max_charge_usd / self._price + 1e-9)
        items, complete = [], True
        try:
            if "profiles" in run_input:
                for name in run_input["profiles"]:
                    found, whole = self._channel(actor, name, run_input["resultsPerPage"])
                    items += found
                    complete = complete and whole
            elif "rankings" in run_input:
                for body in run_input["rankings"]:  # Tuần mới nhất chưa có bảng thì lùi một tuần.
                    items = [{"id": i} for i in top_ids(self._get(actor, {}, body) or {})]
                    if items:
                        break
            else:
                for url in run_input["postURLs"]:
                    video_id = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
                    data = self._get(actor, {"aweme_id": video_id})
                    complete = complete and data is not None
                    data = data or {}
                    for aweme in data.get("aweme_details") or [data.get("aweme_detail") or {}]:
                        if str(aweme.get("aweme_id")) == video_id:
                            items.append(to_item(aweme))
        except OutOfMoney:
            complete = False
        return ActorResult("SUCCEEDED" if complete else "PARTIAL", items,
                           self._paid * self._price, {"request": self._paid})

    def _channel(self, path: str, name: str, limit: int) -> tuple[list[dict], bool]:
        items: list[dict] = []
        cursor = 0
        for _ in range(limit // PAGE + 2):  # Trang đầu có thể lẫn video ghim nên cần dư một trang.
            data = self._get(path, {
                "unique_id": name, "max_cursor": cursor, "count": PAGE, "sort_type": 0,
                "region": "VN",
            })
            if data is None:
                return items[:limit], False
            items += [to_item(a) | {"input": name} for a in data.get("aweme_list") or []
                      if not a.get("is_top")]
            cursor = data.get("max_cursor")
            if len(items) >= limit or not data.get("has_more") or not cursor:
                break
        return items[:limit], True

    def _get(self, path: str, params: dict, body: dict | None = None) -> dict | None:
        """None nghĩa là TikHub đang lỗi, không phải là video không tồn tại."""
        for attempt in range(TRIES):
            if self._paid >= self._limit:
                raise OutOfMoney
            if attempt:
                self._sleep(2 * attempt)
            try:
                response = self._client.request(
                    "POST" if body else "GET", HOST + path, params=params, json=body,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
                if response.status_code == 200:
                    self._paid += 1
                    return response.json().get("data") or {}
            except httpx.TimeoutException:
                self._paid += 1  # Không biết đã bị tính phí chưa nên ghi mức thận trọng.
                continue
            except (httpx.HTTPError, ValueError):
                continue
            if response.status_code in (401, 403):
                raise AccountProblem("TikHub từ chối khóa. IT kiểm tra TIKHUB_API_KEY và quyền của khóa")
            if response.status_code == 402:
                raise AccountProblem("Tài khoản TikHub hết tiền. Nạp thêm hoặc đổi nguồn dữ liệu")
        return None

    def fetch_file(self, url: str, target: Path) -> None:
        save_mp4(url, target, {})  # Link nằm ở máy chủ TikTok, không gửi khóa TikHub theo.
