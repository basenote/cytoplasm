"""SQLite-backed state store for incremental sync.

Tracks:
  - messages: which mails we've already saved as Markdown
  - attachments: which attachments we've downloaded (or failed)
  - runs: execution history

Duplicate-prevention contract:
  * If a message is in `messages` AND all its attachments are in
    `attachments` with status='ok' → skip entirely
  * If a message is in `messages` but some attachments are status='fail'
    → retry ONLY the failed attachments (don't re-parse body)
  * If a message is NOT in `messages` → full fetch (body + attachments)
"""
from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


log = logging.getLogger(__name__)

#: A run still ``running`` after this long died without finishing (the wrapper's
#: timeout is 900 s). Closing it lets the runs table say whether collection is alive.
STALE_RUN_SECONDS = 2 * 60 * 60


SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    uid           TEXT PRIMARY KEY,
    folder        TEXT NOT NULL DEFAULT 'inbox',
    subject       TEXT,
    sender        TEXT,
    recv_date     TEXT,     -- ISO-8601
    markdown_path TEXT,     -- relative to project root
    saved_at      INTEGER NOT NULL  -- unix timestamp
);

CREATE INDEX IF NOT EXISTS idx_messages_folder_date
    ON messages (folder, recv_date);

CREATE TABLE IF NOT EXISTS attachments (
    uid           TEXT NOT NULL,      -- parent message uid
    filename      TEXT NOT NULL,      -- sanitized filename
    href          TEXT NOT NULL,      -- original download URL (or path)
    status        TEXT NOT NULL,      -- 'ok' | 'fail' | 'pending'
    size_bytes    INTEGER,            -- reported or actual size
    error_msg     TEXT,               -- last error if status='fail'
    attempts      INTEGER NOT NULL DEFAULT 0,
    local_path    TEXT,               -- relative to project root, NULL if failed
    first_seen    INTEGER NOT NULL,   -- unix ts when first discovered
    last_attempt  INTEGER,            -- unix ts of last attempt
    PRIMARY KEY (uid, filename)
);

CREATE INDEX IF NOT EXISTS idx_attachments_status
    ON attachments (status);

-- Names of the user folders a user-folder sync collected (messages.folder = 'folder:' || folder_uid).
-- Added for issue #251; CREATE IF NOT EXISTS leaves an existing state.db's rows as they are.
CREATE TABLE IF NOT EXISTS folders (
    folder_uid TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL,      -- 'user' (the only kind recorded today)
    seen_at    INTEGER NOT NULL
);

-- Mails already looked at by the large-link backfill (heal.py), so each is re-read at most once.
CREATE TABLE IF NOT EXISTS large_link_checked (
    uid        TEXT PRIMARY KEY,
    checked_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   INTEGER NOT NULL,
    finished_at  INTEGER,
    status       TEXT NOT NULL,          -- 'running' | 'ok' | 'fail'
    new_mails    INTEGER NOT NULL DEFAULT 0,
    error        TEXT
);
"""


class StateDB:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            c.commit()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    # -------------------------------------------------------- messages

    def has_message(self, uid: str) -> bool:
        with self._conn() as c:
            row = c.execute(
                "SELECT 1 FROM messages WHERE uid = ? LIMIT 1", (uid,)
            ).fetchone()
            return row is not None

    def record_message(
        self,
        uid: str,
        *,
        folder: str,
        subject: str,
        sender: str,
        recv_date: str,
        markdown_path: str,
    ) -> None:
        with self._conn() as c:
            c.execute(
                """INSERT OR REPLACE INTO messages
                   (uid, folder, subject, sender, recv_date, markdown_path, saved_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    uid,
                    folder,
                    subject,
                    sender,
                    recv_date,
                    markdown_path,
                    int(time.time()),
                ),
            )
            c.commit()

    def delete_message(self, uid: str) -> None:
        """Forget one message and its attachment rows (a draft no longer in the drafts box); files stay on disk."""
        with self._conn() as c:
            c.execute("DELETE FROM attachments WHERE uid = ?", (uid,))
            c.execute("DELETE FROM messages WHERE uid = ?", (uid,))
            c.commit()

    def existing_uids(self, folder: str = "inbox") -> set[str]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT uid FROM messages WHERE folder = ?", (folder,)
            ).fetchall()
            return {r["uid"] for r in rows}

    def all_uids(self) -> set[str]:
        with self._conn() as c:
            return {r["uid"] for r in c.execute("SELECT uid FROM messages").fetchall()}

    def record_folder(self, folder_uid: str, *, name: str, kind: str = "user") -> None:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO folders (folder_uid, name, kind, seen_at) VALUES (?, ?, ?, ?)",
                (folder_uid, name, kind, int(time.time())),
            )
            c.commit()

    def message_count(self, folder: str = "inbox") -> int:
        with self._conn() as c:
            row = c.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE folder = ?", (folder,)
            ).fetchone()
            return row["n"] if row else 0

    # ----------------------------------------------------- attachments

    def record_attachment(
        self,
        uid: str,
        *,
        filename: str,
        href: str,
        status: str,
        size_bytes: int | None = None,
        error_msg: str | None = None,
        local_path: str | None = None,
    ) -> None:
        """Upsert an attachment record. Increments `attempts` on every call."""
        with self._conn() as c:
            # Get current attempts count if exists
            row = c.execute(
                "SELECT attempts FROM attachments WHERE uid=? AND filename=?",
                (uid, filename),
            ).fetchone()
            prev_attempts = row["attempts"] if row else 0
            now = int(time.time())

            c.execute(
                """INSERT INTO attachments
                       (uid, filename, href, status, size_bytes, error_msg,
                        attempts, local_path, first_seen, last_attempt)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(uid, filename) DO UPDATE SET
                       href = excluded.href,
                       status = excluded.status,
                       size_bytes = COALESCE(excluded.size_bytes, size_bytes),
                       error_msg = excluded.error_msg,
                       attempts = attempts + 1,
                       local_path = excluded.local_path,
                       last_attempt = excluded.last_attempt""",
                (
                    uid, filename, href, status, size_bytes, error_msg,
                    prev_attempts + 1, local_path, now, now,
                ),
            )
            c.commit()

    def has_attachment_ok(self, uid: str, filename: str) -> bool:
        """Return True if this attachment is already downloaded successfully."""
        with self._conn() as c:
            row = c.execute(
                """SELECT 1 FROM attachments
                   WHERE uid=? AND filename=? AND status='ok' LIMIT 1""",
                (uid, filename),
            ).fetchone()
            return row is not None

    def saved_paths_for_href(self, href: str, *, exclude_uid: str) -> list[str]:
        """Local paths other mails saved from this exact link, newest first."""
        with self._conn() as c:
            rows = c.execute(
                """SELECT local_path FROM attachments
                   WHERE href=? AND uid!=? AND status='ok' AND local_path IS NOT NULL
                   ORDER BY last_attempt DESC""",
                (href, exclude_uid),
            ).fetchall()
            return [r["local_path"] for r in rows]

    def failed_attachments_with_saved_copy(self) -> list[dict]:
        """Failed rows, whatever their attempts, whose exact link another mail saved."""
        with self._conn() as c:
            rows = c.execute(
                """SELECT a.uid, a.filename, a.href FROM attachments AS a
                   WHERE a.status='fail' AND a.href!='' AND EXISTS (
                       SELECT 1 FROM attachments AS b
                       WHERE b.href=a.href AND b.uid!=a.uid AND b.status='ok'
                         AND b.local_path IS NOT NULL AND b.local_path!='')
                   ORDER BY a.first_seen""",
            ).fetchall()
            return [dict(r) for r in rows]

    def attachment_record(self, uid: str, filename: str) -> dict | None:
        """Status, attempts and last attempt time of one attachment, or None."""
        with self._conn() as c:
            row = c.execute(
                """SELECT status, attempts, last_attempt FROM attachments
                   WHERE uid=? AND filename=?""",
                (uid, filename),
            ).fetchone()
            return dict(row) if row else None

    def failed_attachments_for(
        self, uid: str, max_attempts: int = 5
    ) -> list[dict]:
        """Return attachments that failed and still have retry budget."""
        with self._conn() as c:
            rows = c.execute(
                """SELECT uid, filename, href, size_bytes, attempts, error_msg
                   FROM attachments
                   WHERE uid=? AND status='fail' AND attempts < ?""",
                (uid, max_attempts),
            ).fetchall()
            return [dict(r) for r in rows]

    def all_failed_attachments(self, max_attempts: int = 5) -> list[dict]:
        """All retryable failed attachments across the DB."""
        with self._conn() as c:
            rows = c.execute(
                """SELECT uid, filename, href, size_bytes, attempts, error_msg,
                          status, last_attempt
                   FROM attachments
                   WHERE status='fail' AND attempts < ?
                   ORDER BY first_seen""",
                (max_attempts,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------- heal (heal.py)

    def attachment_rows(self, uid: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT filename, href, status FROM attachments WHERE uid=?", (uid,)
            ).fetchall()
            return [dict(r) for r in rows]

    def uids_with_attachment_names(self, names: frozenset[str]) -> list[str]:
        marks = ",".join("?" for _ in names)
        with self._conn() as c:
            rows = c.execute(
                f"SELECT DISTINCT uid FROM attachments WHERE filename IN ({marks})", tuple(names)
            ).fetchall()
            return [r["uid"] for r in rows]

    def delete_attachments(self, uid: str, names: frozenset[str]) -> None:
        marks = ",".join("?" for _ in names)
        with self._conn() as c:
            c.execute(
                f"DELETE FROM attachments WHERE uid=? AND filename IN ({marks})", (uid, *names)
            )
            c.commit()

    def message_row(self, uid: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM messages WHERE uid=?", (uid,)).fetchone()
            return dict(row) if row else None

    def unchecked_messages_since(self, since_iso: str) -> list[dict]:
        """Messages received at or after `since_iso` the large-link backfill has not seen, newest first."""
        with self._conn() as c:
            rows = c.execute(
                """SELECT * FROM messages
                   WHERE recv_date >= ? AND uid NOT IN (SELECT uid FROM large_link_checked)
                   ORDER BY recv_date DESC""",
                (since_iso,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_large_link_checked(self, uid: str) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO large_link_checked (uid, checked_at) VALUES (?, ?)",
                (uid, int(time.time())),
            )
            c.commit()

    def attachment_stats(self) -> dict:
        """Summary: {ok:N, fail:N, pending:N}."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT status, COUNT(*) AS n FROM attachments GROUP BY status"
            ).fetchall()
            stats = {"ok": 0, "fail": 0, "pending": 0}
            for r in rows:
                stats[r["status"]] = r["n"]
            return stats

    # ---------------------------------------------------------- runs

    def start_run(self) -> int:
        now = int(time.time())
        with self._conn() as c:
            c.execute(
                """UPDATE runs SET status = 'fail', finished_at = ?,
                   error = 'abandoned: the process ended before the run finished'
                   WHERE status = 'running' AND started_at < ?""",
                (now, now - STALE_RUN_SECONDS),
            )
            cur = c.execute(
                "INSERT INTO runs (started_at, status) VALUES (?, 'running')",
                (int(time.time()),),
            )
            c.commit()
            return cur.lastrowid  # type: ignore[return-value]

    def finish_run(
        self, run_id: int, *, status: str, new_mails: int = 0, error: str | None = None
    ) -> None:
        with self._conn() as c:
            c.execute(
                """UPDATE runs SET finished_at = ?, status = ?, new_mails = ?, error = ?
                   WHERE run_id = ?""",
                (int(time.time()), status, new_mails, error, run_id),
            )
            c.commit()
