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


# Mỗi phần tử nâng cấu trúc lên một phiên bản. Chỉ thêm vào cuối, không sửa bản cũ.
MIGRATIONS = [
    [
        "ALTER TABLE channels ADD COLUMN per_scan INTEGER",
        "ALTER TABLE runs ADD COLUMN state TEXT NOT NULL DEFAULT 'final'",
        "ALTER TABLE runs ADD COLUMN job_id INTEGER",
        "CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE jobs(
          id INTEGER PRIMARY KEY, week TEXT NOT NULL, source TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'running'
            CHECK(status IN ('running','done','failed','stopped','interrupted')),
          step TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0,
          total INTEGER NOT NULL DEFAULT 0, started_at TEXT NOT NULL,
          heartbeat_at TEXT NOT NULL, finished_at TEXT,
          stop_requested INTEGER NOT NULL DEFAULT 0,
          notes TEXT NOT NULL DEFAULT '[]', error TEXT)""",
        "CREATE UNIQUE INDEX one_running_job ON jobs(status) WHERE status='running'",
        "CREATE TABLE reports(week TEXT PRIMARY KEY, created_at TEXT NOT NULL,"
        " data_json TEXT NOT NULL)",
        """CREATE TABLE experiments(
          id INTEGER PRIMARY KEY, source_key TEXT UNIQUE, name TEXT NOT NULL,
          hook TEXT NOT NULL DEFAULT '', scene TEXT NOT NULL DEFAULT '',
          message TEXT NOT NULL DEFAULT '', cta TEXT NOT NULL DEFAULT '',
          week TEXT NOT NULL DEFAULT '', reference_urls TEXT NOT NULL DEFAULT '[]',
          status TEXT NOT NULL DEFAULT 'Ý tưởng', posted_on TEXT, video_url TEXT,
          legal_ok_on TEXT, measured_on TEXT, views INTEGER, clicks INTEGER,
          orders INTEGER, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL)""",
    ],
]


def _backup(conn: sqlite3.Connection, path: Path) -> None:
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    # Kết nối riêng, vì kết nối chính đang giữ khóa ghi.
    source = sqlite3.connect(path)
    target = sqlite3.connect(folder / f"{path.stem}-{stamp}.db")
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()


def _migrate(conn: sqlite3.Connection, path: Path | None) -> None:
    if conn.execute("PRAGMA user_version").fetchone()[0] >= len(MIGRATIONS):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Đọc lại sau khi giữ khóa: chương trình khác có thể vừa nâng cấp xong.
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        has_data = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1"
        ).fetchone()
        if version < len(MIGRATIONS):
            if path and has_data:
                _backup(conn, path)
            if version == 0:
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        conn.execute(statement)
            for step in MIGRATIONS[version:]:
                for statement in step:
                    conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def connect(path: Path | str) -> sqlite3.Connection:
    file = None if path == ":memory:" else Path(path)
    if file:
        file.parent.mkdir(parents=True, exist_ok=True)
    # Web tạo và đóng kết nối ở các luồng khác nhau, nhưng không dùng đồng thời.
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    level, conn.isolation_level = conn.isolation_level, None
    _migrate(conn, file)
    if file and conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.isolation_level = level
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")
