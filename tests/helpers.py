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


def item(video_id, username="a", days=5.0, views=100, **extra):
    created = (NOW - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    return {
        "id": video_id, "webVideoUrl": f"https://www.tiktok.com/@{username}/video/{video_id}",
        "createTimeISO": created, "text": "caption", "hashtags": [{"name": "dhc"}],
        "authorMeta": {"name": username}, "videoMeta": {"duration": 30},
        "musicMeta": {"musicName": "m"}, "playCount": views, "diggCount": 5,
        "commentCount": 1, "shareCount": 2, "collectCount": 3,
        "isAd": False, "isPinned": False, "isSlideshow": False, **extra,
    }


class FakeApify:
    def __init__(self, *results, broken=()):
        self.results = list(results)
        self.broken = set(broken)
        self.inputs = []

    def run(self, actor, run_input, max_charge_usd):
        self.inputs.append(run_input)
        if "postURLs" in run_input:
            items = [
                {"id": u.rsplit("/", 1)[1], "videoMeta": {"downloadAddr": u}}
                for u in run_input["postURLs"]
            ]
        else:
            items = self.results.pop(0)
        return ActorResult("SUCCEEDED", items, 0.0, {})

    def fetch_file(self, url, target):
        if target.stem in self.broken:
            raise ValueError("hỏng")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"video")


ANALYSIS = {
    "hook_speech": "Da bạn còn cặn trang điểm?", "hook_text": "", "hook_visual": "Cận mặt",
    "hook_type": "câu hỏi",
    "segments": [{"start_second": 0, "end_second": 3, "kind": "vấn đề", "summary": "Cặn"}],
    "format": "review", "talking_head": True, "estimated_scenes": 4, "audio": "lời nói",
    "products": ["Dầu tẩy trang"], "main_benefits": ["Làm sạch"], "offer": "",
    "objections": [], "cta": "giỏ hàng", "risks": [], "confidence": "cao", "unclear": "",
}


class FakeGemini:
    def __init__(self, *texts):
        self.texts = list(texts)
        self.prompts = []

    def generate(self, prompt, schema, video=None):
        self.prompts.append(prompt)
        text = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        return Generation(text, 1000, 100)
