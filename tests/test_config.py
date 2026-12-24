from datetime import datetime, timezone
from pathlib import Path

import pytest

from tiktok_research.config import load_channels, load_settings, load_terms, week_of

ROOT = Path(__file__).parents[1]


def test_loads_shipped_config():
    settings = load_settings(ROOT / "config/settings.toml")
    assert settings.apify.monthly_cap_usd == 5
    assert settings.gemini.cost(1_000_000, 1_000_000) == 9
    assert ("bác sĩ", "Dùng danh nghĩa nhân viên y tế") in load_terms(
        ROOT / "config/compliance_terms.csv"
    )


def test_channels_are_normalised_and_unique(tmp_path):
    path = tmp_path / "channels.csv"
    path.write_text("username,group,product,limit\n@ABC,brand,tay_trang,\n", encoding="utf-8")
    channel = load_channels(path)[0]
    assert (channel.username, channel.limit) == ("abc", None)
    path.write_text(
        "username,group,product,limit\nabc,brand,x,\n@ABC,dhc,x,5\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="trùng"):
        load_channels(path)


def test_week_uses_vietnam_time():
    # 18:00 UTC Chủ nhật đã là thứ Hai ở Việt Nam.
    assert week_of(datetime(2027, 1, 3, 18, tzinfo=timezone.utc)) == "2027-W01"
