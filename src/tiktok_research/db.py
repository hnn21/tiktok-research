import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(
  username TEXT PRIMARY KEY, grp TEXT NOT NULL, product TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES channels(username),
  url TEXT NOT NULL, caption TEXT, hashtags TEXT, created_at TEXT NOT NULL,
  duration REAL, music TEXT, is_ad INTEGER, is_pinned INTEGER, is_slideshow INTEGER);
CREATE TABLE IF NOT EXISTS snapshots(
  video_id TEXT NOT NULL REFERENCES videos(id), scanned_at TEXT NOT NULL,
  views INTEGER, likes INTEGER, comments INTEGER, shares INTEGER, saves INTEGER,
  PRIMARY KEY(video_id, scanned_at));
CREATE TABLE IF NOT EXISTS channel_scans(
  week TEXT NOT NULL, username TEXT NOT NULL, scanned_at TEXT NOT NULL,
  ok INTEGER NOT NULL, items INTEGER NOT NULL, gap INTEGER NOT NULL, error TEXT,
  PRIMARY KEY(username, scanned_at));
CREATE TABLE IF NOT EXISTS selections(
  week TEXT NOT NULL, video_id TEXT PRIMARY KEY REFERENCES videos(id),
  role TEXT NOT NULL CHECK(role IN ('outlier','control')), score REAL NOT NULL,
  low_confidence INTEGER NOT NULL, pair_id TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','failed','dropped')));
CREATE TABLE IF NOT EXISTS analyses(
  video_id TEXT PRIMARY KEY REFERENCES videos(id),
  status TEXT NOT NULL CHECK(status IN ('ok','invalid')), result_json TEXT,
  model TEXT NOT NULL, prompt_version TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS briefs(
  week TEXT PRIMARY KEY, result_json TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, step TEXT NOT NULL, provider TEXT NOT NULL,
  at TEXT NOT NULL, results INTEGER NOT NULL, cost_usd REAL NOT NULL, error TEXT);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")
