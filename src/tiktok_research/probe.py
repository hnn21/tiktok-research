"""Bước 0: gọi thật ở quy mô nhỏ để đo giá và kiểm tra trường dữ liệu."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from tiktok_research.config import Settings, load_settings
from tiktok_research.gateways import ActorResult, ApifyGateway, GeminiGateway

FIELDS = [
    "id", "webVideoUrl", "createTimeISO", "text", "hashtags", "playCount",
    "diggCount", "commentCount", "shareCount", "collectCount", "isPinned",
    "isAd", "isSlideshow", "authorMeta.name", "videoMeta.duration",
    "musicMeta.musicName",
]


class ProbeAnswer(BaseModel):
    hook: str
    summary: str


def has_path(item: dict, path: str) -> bool:
    value = item
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return False
        value = value[key]
    return True


def missing_fields(items: list[dict]) -> list[str]:
    return [f for f in FIELDS if not any(has_path(i, f) for i in items)]


def check_search(items: list[dict], now: datetime) -> dict[str, int]:
    """Đếm video từ khóa đạt từng điều kiện đi tiếp của Bước 0."""
    def recent(i: dict) -> bool:
        created = datetime.fromisoformat(i["createTimeISO"].replace("Z", "+00:00"))
        return (now - created).total_seconds() < 8 * 86400

    vietnamese = [i for i in items if i.get("textLanguage") == "vi"]
    return {
        "items": len(items),
        "vietnamese": len(vietnamese),
        "last_7_days": sum(recent(i) for i in items),
        "both": sum(recent(i) for i in vietnamese),
        "views": sum(i.get("playCount") is not None for i in items),
        "fans": sum((i.get("authorMeta") or {}).get("fans") is not None for i in items),
    }


def usage(result: ActorResult) -> dict:
    return {"status": result.status, "items": len(result.items),
            "usage_usd": result.usage_usd, "events": result.events}


def project_monthly_cost(
    settings: Settings, input_tokens: float, output_tokens: float
) -> dict[str, float]:
    a, g = settings.apify, settings.gemini
    scan = 15 * a.results_per_channel * 4.3 * a.usd_per_result
    download = g.max_videos_per_month * a.usd_per_download
    ai = g.max_videos_per_month * g.cost(input_tokens, output_tokens)
    return {
        "scan": round(scan, 2),
        "download": round(download, 2),
        "gemini": round(ai, 2),
        "total_before_credit": round(scan + download + ai, 2),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("usernames", nargs="*", help="2 kênh công khai để thử")
    parser.add_argument("--keywords", nargs="+", default=[], help="Tối đa 3 từ khóa để thử")
    parser.add_argument("--country", help="Tìm như người ở nước này, ví dụ VN; có tính thêm phí")
    args = parser.parse_args(argv)
    names = [n.lstrip("@").lower() for n in args.usernames]
    if len(names) != 2 and (names or not args.keywords):
        parser.error("cần đúng 2 kênh, hoặc chỉ --keywords để thử lại từ khóa")
    if len(args.keywords) > 3:
        parser.error("tối đa 3 từ khóa")
    load_dotenv()
    settings = load_settings(Path("config/settings.toml"))
    out = Path("data/probe")
    out.mkdir(parents=True, exist_ok=True)
    apify = ApifyGateway(os.environ["APIFY_TOKEN"])
    gemini = GeminiGateway(os.environ["GEMINI_API_KEY"], settings.gemini.model)
    summary: dict = {}

    def save(name: str, value) -> None:
        (out / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def note(**parts) -> None:
        # Lưu sau từng bước, để lỗi ở bước sau không làm mất số liệu đã trả tiền.
        summary.update(parts)
        save("summary.json", summary)

    # Ba mức max_charge_usd cộng lại là 0,60 USD, đúng trần đã duyệt cho Bước 0.
    videos = []
    if names:
        scan = apify.run(
            settings.apify.profile_actor,
            {
                "profiles": names,
                "resultsPerPage": 5,
                "profileSorting": "latest",
                "excludePinnedPosts": True,
            },
            max_charge_usd=0.05,
        )
        save("scan.json", scan.items)
        note(scan=usage(scan), missing_fields=missing_fields(scan.items))
        videos = [i for i in scan.items if i.get("id") and not i.get("isSlideshow")][:2]

    if args.keywords:
        search_input = {
            "searchQueries": args.keywords,
            "searchSection": "/video",
            "resultsPerPage": 10,
            "videoSearchSorting": "MOST_LIKED",
            "videoSearchDateFilter": "PAST_WEEK",
        }
        if args.country:
            search_input["proxyCountryCode"] = args.country
        search = apify.run(settings.apify.search_actor, search_input, max_charge_usd=0.50)
        save("search.json", search.items)
        found = [i for i in search.items if i.get("id") and i.get("createTimeISO")]
        note(search=usage(search) | {"check": check_search(found, datetime.now(timezone.utc))})

    if names and not videos:
        raise SystemExit("Không quét được video nào, xem data/probe/scan.json")
    if videos:
        download = apify.run(
            settings.apify.video_actor,
            {
                "postURLs": [v["webVideoUrl"] for v in videos],
                "shouldDownloadVideos": True,
            },
            max_charge_usd=0.05,
        )
        save("download.json", download.items)
        note(download=usage(download))

        tokens = []
        for item in download.items:
            link = (item.get("videoMeta") or {}).get("downloadAddr")
            if not link:
                continue
            path = out / f"{item['id']}.mp4"
            apify.fetch_file(link, path)
            result = gemini.generate(
                "Tóm tắt video và mô tả hook 3 giây đầu bằng tiếng Việt.",
                ProbeAnswer,
                path,
            )
            tokens.append(
                {
                    "seconds": (item.get("videoMeta") or {}).get("duration"),
                    "input": result.input_tokens,
                    "output": result.output_tokens,
                }
            )
            note(gemini=tokens)
            ProbeAnswer.model_validate_json(result.text)
        if tokens:
            note(monthly_projection_usd=project_monthly_cost(
                settings,
                sum(t["input"] for t in tokens) / len(tokens),
                sum(t["output"] for t in tokens) / len(tokens),
            ))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
