"""Bước 0: gọi thật ở quy mô nhỏ để đo giá và kiểm tra trường dữ liệu."""

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from tiktok_research.config import Settings, load_settings
from tiktok_research.gateways import ApifyGateway, GeminiGateway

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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("usernames", nargs=2, help="2 kênh công khai để thử")
    names = [n.lstrip("@").lower() for n in parser.parse_args().usernames]
    load_dotenv()
    settings = load_settings(Path("config/settings.toml"))
    out = Path("data/probe")
    out.mkdir(parents=True, exist_ok=True)
    apify = ApifyGateway(os.environ["APIFY_TOKEN"])
    gemini = GeminiGateway(os.environ["GEMINI_API_KEY"], settings.gemini.model)

    def save(name: str, value) -> None:
        (out / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    scan = apify.run(
        settings.apify.profile_actor,
        {
            "profiles": names,
            "resultsPerPage": 5,
            "profileSorting": "latest",
            "excludePinnedPosts": True,
        },
        max_charge_usd=0.25,
    )
    save("scan.json", scan.items)
    videos = [i for i in scan.items if i.get("id") and not i.get("isSlideshow")][:2]
    if not videos:
        raise SystemExit("Không quét được video nào, xem data/probe/scan.json")

    download = apify.run(
        settings.apify.video_actor,
        {
            "postURLs": [v["webVideoUrl"] for v in videos],
            "shouldDownloadVideos": True,
        },
        max_charge_usd=0.10,
    )
    save("download.json", download.items)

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
        ProbeAnswer.model_validate_json(result.text)
        tokens.append(
            {
                "seconds": (item.get("videoMeta") or {}).get("duration"),
                "input": result.input_tokens,
                "output": result.output_tokens,
            }
        )

    summary = {
        "scan": {"status": scan.status, "items": len(scan.items),
                 "usage_usd": scan.usage_usd, "events": scan.events},
        "missing_fields": missing_fields(scan.items),
        "download": {"status": download.status, "files": len(tokens),
                     "usage_usd": download.usage_usd, "events": download.events},
        "gemini": tokens,
    }
    if tokens:
        summary["monthly_projection_usd"] = project_monthly_cost(
            settings,
            sum(t["input"] for t in tokens) / len(tokens),
            sum(t["output"] for t in tokens) / len(tokens),
        )
    save("summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
