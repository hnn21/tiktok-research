"""Nguồn dữ liệu người dùng đang chọn, lưu trong cơ sở dữ liệu."""

import sqlite3

from tiktok_research.config import Settings

SOURCES = ("apify", "tikhub")
CHOICE = "data_source"


def with_source(conn: sqlite3.Connection, settings: Settings) -> Settings:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (CHOICE,)).fetchone()
    return settings.model_copy(update={"source": row[0]}) if row else settings


def choose(conn: sqlite3.Connection, source: str) -> None:
    if source not in SOURCES:
        raise ValueError("Nguồn dữ liệu không hợp lệ")
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (CHOICE, source))
