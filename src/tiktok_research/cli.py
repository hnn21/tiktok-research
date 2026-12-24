import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from tiktok_research.compare import compare, load_pairs
from tiktok_research.pipeline import STEPS, App
from tiktok_research.review import export_review, score_review


def show_selection(app: App) -> None:
    for r in app.conn.execute(
        "SELECT s.role, s.score, v.username, v.url FROM selections s"
        " JOIN videos v ON v.id=s.video_id WHERE s.week=? AND s.status='active'"
        " ORDER BY s.role DESC, s.score DESC", (app.week,),
    ):
        print(f"{r['role']:8} {r['score']:6.2f}  @{r['username']}  {r['url']}")


def show_comparison(app: App) -> None:
    for f in compare(load_pairs(app.conn)):
        label = "ĐÁNG THỬ" if f.worth_trying else "quan sát"
        print(f"{label:9} {f.outliers}/{f.pairs} so với {f.controls}/{f.pairs}  {f.feature}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ttr")
    parser.add_argument("--week", help="Ví dụ 2026-W53; mặc định là tuần này")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("collect").add_argument("--force", action="store_true")
    for name in ("score", "download", "analyze", "compare", "report", "weekly"):
        commands.add_parser(name)
    for name in ("review-export", "review-score"):
        commands.add_parser(name).add_argument("path", type=Path)
    web = commands.add_parser("web", help="Mở web app trên PC này")
    web.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        if args.command == "web":
            from tiktok_research.web.server import serve

            return serve(Path.cwd(), open_browser=not args.no_browser)
        app = App(Path.cwd(), datetime.now(timezone.utc), args.week)
        if args.command == "weekly":
            app.weekly()
        elif args.command in STEPS:
            app.run([args.command], "ttr", force=getattr(args, "force", False))
            if args.command == "score":
                show_selection(app)
        elif args.command == "compare":
            show_comparison(app)
        elif args.command == "review-export":
            print(f"Đã xuất {export_review(app.conn, args.path)} video để chấm")
        else:
            for name, value in score_review(app.conn, args.path).items():
                print(f"{name}: {value:.0%}")
        for note in app.notes:
            print(f"Lưu ý: {note}")
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Dừng: {exc}", file=sys.stderr)
        return 1
    return 0
