import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tiktok_research.config import Channel, load_settings
from tiktok_research.db import connect
from tiktok_research.gateways import ActorResult, Generation

ROOT = Path(__file__).parents[1]
NOW = datetime(2027, 1, 13, 3, tzinfo=timezone.utc)
WEEK = "2027-W02"
SETTINGS = load_settings(ROOT / "config/settings.toml")
CHANNELS = [
    Channel(username="a", group="brand", product="tay_trang"),
    Channel(username="own", group="dhc", product="tay_trang"),
]


def fresh_db(path=":memory:"):
    conn = connect(path)
    with conn:
        conn.executemany(
            "INSERT INTO channels(username, grp, product) VALUES(?,?,?)",
            [(c.username, c.group, c.product) for c in CHANNELS],
        )
    return conn


def item(video_id, username="a", days=5.0, views=100, now=NOW, **extra):
    created = (now - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    return {
        "id": video_id, "webVideoUrl": link(video_id, username),
        "createTimeISO": created, "text": f"caption {video_id}", "hashtags": [{"name": "dhc"}],
        "authorMeta": {"id": f"id-{username}", "name": username, "nickName": f"Kênh {username}"}, "videoMeta": {"duration": 30},
        "musicMeta": {"musicName": "m"}, "playCount": views, "diggCount": 5,
        "commentCount": 1, "shareCount": 2, "collectCount": 3,
        "isAd": False, "isPinned": False, "isSlideshow": False, **extra,
    }


def link(video_id, username="a"):
    return f"https://www.tiktok.com/@{username}/video/{video_id}"


class FakeApify:
    """results: kết quả quét kênh. details: ghi đè kết quả của từng video; None là không có.

    shop: link file của video giỏ hàng, lấy qua công cụ thứ hai."""

    def __init__(self, *results, details=None, broken=(), shop=None):
        self.results = list(results)
        self.details = details or {}
        self.broken = set(broken)
        self.shop = shop or {}
        self.inputs = []

    def run(self, actor, run_input, max_charge_usd):
        self.inputs.append(run_input)
        if "post_awemeId" in run_input:
            video_id = run_input["post_awemeId"]
            urls = self.shop.get(video_id)
            if isinstance(urls, Exception):
                raise urls
            found = [{"aweme_detail": {
                "aweme_id": video_id, "video": {"play_addr": {"url_list": urls}}}}]
            return ActorResult("SUCCEEDED", found if urls else [], 0.0, {})
        if "postURLs" not in run_input:
            return ActorResult("SUCCEEDED", self.results.pop(0), 0.0, {})
        items = []
        for url in run_input["postURLs"]:
            username, _, video_id = url.split("@")[1].split("/")
            found = self.details.get(video_id, item(video_id, username))
            if found is not None:
                meta = {"duration": 30, "downloadAddr": url} | found["videoMeta"]
                items.append({**found, "videoMeta": meta})
        return ActorResult("SUCCEEDED", items, 0.0, {})

    def fetch_file(self, url, target):
        if target.stem in self.broken or "hong" in url:
            raise ValueError("hỏng")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"video")


def scene(role, start, end, **extra):
    return {
        "start_second": start, "end_second": end, "role": role, "visual": "Cận mặt",
        "camera": "Cận cảnh", "speech": "Da bạn còn cặn trang điểm?", "on_screen_text": "",
        "purpose": "Giữ người xem", **extra,
    }


ANALYSIS = {
    "title": "Cặn trang điểm còn sót", "category": "Tẩy trang", "goal": "Chuyển đổi",
    "content_pillar": "Kiến thức chăm sóc", "content_angle_group": "Sửa sai lầm",
    "content_angle": "Cặn trang điểm còn sót dù đã rửa mặt",
    "hook_type": "câu hỏi", "format": "review", "talking_head": True, "estimated_cuts": 12,
    "pacing": "Nhanh", "audio": "lời nói",
    "scenes": [scene("hook", 0, 3), scene("demo", 3, 20), scene("CTA", 20, 30)],
    "products": ["Dầu tẩy trang"], "main_benefits": ["Làm sạch"], "offer": "",
    "objections": [], "cta": "giỏ hàng", "lessons": ["Hỏi đúng thói quen"], "risks": [],
    "confidence": "cao", "unclear": "",
}
GOOD = json.dumps(ANALYSIS, ensure_ascii=False)


class FakeGemini:
    def __init__(self, *texts):
        self.texts = list(texts)
        self.prompts = []

    def generate(self, prompt, schema, video=None):
        self.prompts.append(prompt)
        text = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        if isinstance(text, Exception):
            raise text
        return Generation(text, 1000, 100)
