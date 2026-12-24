import shutil

from openpyxl import load_workbook

from tests.helpers import NOW, ROOT, FakeApify, FakeGemini, item
from tests.test_analyze import GOOD
from tests.test_brief import BRIEF
from tiktok_research.cli import App


def make_app(tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    (tmp_path / "config/channels.csv").write_text(
        "username,group,product,limit\na,brand,tay_trang,\nown,dhc,tay_trang,\n",
        encoding="utf-8",
    )
    videos = [item("90", views=900, text='=HYPERLINK("x")<script>')]
    videos += [item(str(i), views=100, days=4 + i / 10) for i in range(8)]
    videos += [item(f"5{i}", "own", views=77) for i in range(3)]
    app = App(tmp_path, NOW)
    app.apify = FakeApify(videos)
    app.gemini = FakeGemini(GOOD, GOOD, BRIEF)
    return app


def test_weekly_creates_reports_and_keeps_manual_sheet(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    html = (tmp_path / "reports/tiktok-2027-W02.html").read_text(encoding="utf-8")
    assert "gấp 9.0 lần" in html
    assert "Hỏi về cặn" in html
    assert "Quan sát ban đầu" in html
    assert "@own" in html

    path = tmp_path / "reports/tiktok-2027-W02.xlsx"
    book = load_workbook(path)
    caption = book["Video"]["L2"]
    assert (caption.data_type, caption.value) == ("s", '=HYPERLINK("x")<script>')
    book["Thử nghiệm"].append(["2027-01-14", "Ý tưởng 1", "", 1000, 20, 3, ""])
    book.save(path)

    app.week = "2027-W03"
    app.report()
    kept = load_workbook(tmp_path / "reports/tiktok-2027-W03.xlsx")["Thử nghiệm"]
    assert [c.value for c in kept[2]][:4] == ["2027-01-14", "Ý tưởng 1", None, 1000]
    assert "Ý tưởng 1" not in "".join(app.gemini.prompts)


def test_weekly_rerun_costs_nothing(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    calls = len(app.apify.inputs), len(app.gemini.prompts)
    app.weekly()
    assert (len(app.apify.inputs), len(app.gemini.prompts)) == calls


def test_report_warns_when_too_few_channels(tmp_path):
    app = make_app(tmp_path)
    app.apify.results[0] = [i for i in app.apify.results[0] if i["authorMeta"]["name"] == "a"]
    app.weekly()
    html = (tmp_path / "reports/tiktok-2027-W02.html").read_text(encoding="utf-8")
    assert "Chỉ quét được 1/2 kênh" in html
