"""Read-path infrastructure shared by the mail wrapper's public commands."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from mailon_interface import (
    LARGE_FILE_LINKS,
    MAILON_ENV_ALLOWLIST,
    MAILON_INTERFACE,
    RESOLVE_GROUP_PRIORITY,
    SYSTEM_ENV_KEEP,
)

#: How long a timed-out mailon gets after SIGTERM to record its run and close its browser.
TERMINATE_GRACE_SECONDS = 30


def _cfg() -> dict:
    home = Path(os.environ.get("HOME", "~")).expanduser()
    # The vendored mailon package runs from a versioned runtime release outside
    # the git checkout (~/.hermes/mailon-runtime/current -> releases/<digest>);
    # `current` is deploy-managed so runtime writes (data/, logs/) never dirty
    # the checkout. Resolve the symlink first, then derive every path from the
    # SAME release so the wrapper read-path and mailon write-path cannot diverge
    # (split-brain). MAIL_WRAPPER_REPO overrides the runtime root (tests, cutover).
    default_repo = home / ".hermes" / "mailon-runtime" / "current"
    repo = Path(os.environ.get("MAIL_WRAPPER_REPO", default_repo))
    resolved = repo.resolve() if repo.is_symlink() else repo
    return {
        "repo": resolved,
        "python": Path(os.environ.get("MAIL_WRAPPER_PYTHON", resolved / ".venv/bin/python")),
        "env_file": Path(os.environ.get("MAIL_WRAPPER_ENV_FILE", home / ".env.secrets")),
        "db": Path(os.environ.get("MAIL_WRAPPER_DB", resolved / "data/state.db")),
        "mails_dir": Path(os.environ.get("MAIL_WRAPPER_MAILS_DIR", resolved / "data/mails")),
        "timeout": int(os.environ.get("MAIL_WRAPPER_TIMEOUT", "900")),
        "mask_salt": os.environ.get("MAIL_WRAPPER_MASK_SALT", ""),
    }


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        key = key.strip()
        if key in MAILON_ENV_ALLOWLIST:
            values[key] = raw.strip().strip("'\"")
    return values


def build_subprocess_env(cfg: dict) -> dict[str, str]:
    """Return the least-privilege environment for a mailon read subprocess."""
    env = {key: os.environ[key] for key in SYSTEM_ENV_KEEP if key in os.environ}
    file_values = parse_env_file(cfg["env_file"])
    for key in MAILON_ENV_ALLOWLIST:
        if key in os.environ:
            env[key] = os.environ[key]
        elif key in file_values:
            env[key] = file_values[key]
    env.setdefault("HEADLESS", "true")
    local_bin = str(Path(os.environ.get("HOME", "~")).expanduser() / ".local/bin")
    path = env.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    if local_bin not in path.split(":"):
        env["PATH"] = f"{local_bin}:{path}"
    return env


def mask_value(value: str, salt: str = "") -> str:
    digest = hashlib.sha256((salt + value).encode("utf-8")).hexdigest()
    return f"sha256:{digest[:16]}"


#: A rejected login quotes the page's own text after ``snippet=`` (mailon login.py); that text
#: is the webmail's, not a failure mark, so it never takes part in the classification.
_PAGE_SNIPPET = re.compile(r" snippet=.*$", re.M)


def classify_stderr(stderr: str) -> str:
    stderr = _PAGE_SNIPPET.sub("", stderr)
    for name, marker in MAILON_INTERFACE["failure_signatures"].items():
        if marker in stderr:
            return name
    return "unclassified"


def slow_page_seen(output: str) -> bool:
    """Did this mailon run meet a slow page before it ended (its stdout log and stderr)?"""
    output = _PAGE_SNIPPET.sub("", output)
    return any(marker in output for marker in MAILON_INTERFACE["slow_page_markers"])


def run_mailon(cfg: dict, argv: list[str]) -> tuple[int, str, str]:
    """Run only the cached read-only mailon command surface."""
    cmd = [str(cfg["python"]), "-m", MAILON_INTERFACE["module"], *argv]
    if argv[0] not in MAILON_INTERFACE["read_only_commands"]:
        raise ValueError(f"stage-1 wrapper is READ-ONLY; refusing: {argv[0]}")
    try:
        proc = subprocess.Popen(
            cmd, cwd=cfg["repo"], env=build_subprocess_env(cfg),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
    except FileNotFoundError:
        return -6, "", "mailon python missing"
    try:
        out, err = proc.communicate(timeout=cfg["timeout"])
    except subprocess.TimeoutExpired:
        # SIGTERM first: mailon then records the run as failed and closes its browser.
        # A bare SIGKILL left rows `running` and a browser alive for 15 h (2026-10-13).
        proc.terminate()
        try:
            proc.communicate(timeout=TERMINATE_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
        return -7, "", "mailon subprocess timeout"
    return proc.returncode, out, err


def _db_rows(cfg: dict, where: str, params: tuple, limit: int | None) -> list[dict]:
    if not cfg["db"].is_file():
        return []
    uri = f"file:{cfg['db']}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        sql = (
            "SELECT uid, folder, subject, sender, recv_date, markdown_path "
            f"FROM messages WHERE {where} "
            "ORDER BY recv_date DESC, saved_at DESC"
        )
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
        names = _folder_names(conn) if any((r["folder"] or "").startswith("folder:") for r in rows) else {}
        for row in rows:
            if row["folder"] in names:
                row["folder_name"] = names[row["folder"]]
        return rows
    finally:
        conn.close()


def _has_folders_table(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'folders'").fetchone() is not None


def _folder_names(conn: sqlite3.Connection) -> dict[str, str]:
    """``folder:<uid>`` -> user folder name, as mailon stored it (no table before the first user sync)."""
    if not _has_folders_table(conn):
        return {}
    return {f"folder:{uid}": name for uid, name in conn.execute("SELECT folder_uid, name FROM folders")}


def _user_folder_where(cfg: dict) -> tuple[str, tuple]:
    """Inbox plus the folders mailon recorded as user folders; inbox alone until it has any."""
    if cfg["db"].is_file():
        conn = sqlite3.connect(f"file:{cfg['db']}?mode=ro", uri=True)
        try:
            if _has_folders_table(conn):
                return ("folder = ? OR folder IN (SELECT 'folder:' || folder_uid FROM folders "
                        "WHERE kind = 'user')", ("inbox",))
        finally:
            conn.close()
    return "folder = ?", ("inbox",)


def _render_mail(row: dict, masked: bool, salt: str) -> dict:
    out = {
        "uid": row["uid"], "folder": row["folder"], "date": row["recv_date"],
        "subject": row["subject"] or "", "sender": row["sender"] or "",
        "markdown_path": row["markdown_path"],
    }
    if row.get("folder_name"):
        out["folder_name"] = mask_value(row["folder_name"], salt) if masked else row["folder_name"]
    if masked:
        out["subject"] = mask_value(out["subject"], salt)
        out["sender"] = mask_value(out["sender"], salt)
        out["markdown_path"] = mask_value(out["markdown_path"] or "", salt)
    return out


#: MailOn's large-file box as mailon writes it into the Markdown body, in the mail host's time:
#: "대용량 첨부파일 1 개 (13.7MB) 다운로드 : ~ 2026.12.25 18:14 ( 14 일간보관, ...".
_LARGE_EXPIRY = re.compile(
    r"대용량 첨부파일.{0,200}?다운로드\s*:\s*~\s*(\d{4})\.(\d{1,2})\.(\d{1,2})\s+(\d{1,2}):(\d{2})", re.S)


def large_link_expiry(markdown: str) -> datetime | None:
    """Until when the mail's large-file links download (naive, mail host time), or None."""
    found = _LARGE_EXPIRY.search(markdown)
    if found is None:
        return None
    try:
        return datetime(*(int(part) for part in found.groups()))
    except ValueError:
        return None


def is_large_file_link(href: str) -> bool:
    parts = urlsplit(href or "")
    if parts.scheme == "https" and parts.path.startswith(LARGE_FILE_LINKS["path"]):
        return True
    return parts.hostname in LARGE_FILE_LINKS["hosts"]


def mail_host_now() -> datetime:
    """Now on the webmail's clock (naive), to compare with the box's "다운로드 : ~" time."""
    return datetime.now(ZoneInfo(LARGE_FILE_LINKS["zone"])).replace(tzinfo=None)


def _attachment_state(status: str, large: bool, attempts: int, error: str | None,
                      expires: datetime | None, now: datetime) -> str:
    if status == "ok":
        return "saved"
    # The box's date decides; the expiry page alone counts only when the box shows none, since a
    # temporary HTML page would otherwise drop a file that still downloads.
    if large and (now > expires if expires is not None else error == LARGE_FILE_LINKS["expired_error"]):
        return "expired"
    if attempts >= LARGE_FILE_LINKS["retry_attempts"]["large-link" if large else "file"]:
        return "failed"
    return "not_saved"


def attachment_list(db: Path, uid: str, markdown: str, masked: bool, salt: str,
                    now: datetime) -> list[dict]:
    """Every attachment mailon recorded for one mail: name, kind, status, bytes, and for a
    large-file link until when it downloads. ``status`` is saved, not_saved (the collector
    retries it), failed (its retries are used up) or expired (a large-file link past its date).
    The link itself is never shown; an unreadable index lists nothing rather than failing get."""
    if not db.is_file():
        return []
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = conn.execute("SELECT filename, href, status, size_bytes, attempts, error_msg "
                                "FROM attachments WHERE uid = ? ORDER BY rowid", (uid,)).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    expires = large_link_expiry(markdown)
    out = []
    for filename, href, status, size, attempts, error in rows:
        large = is_large_file_link(href)
        state = _attachment_state(status, large, attempts or 0, error, expires, now)
        item = {"name": mask_value(filename, salt) if masked else filename,
                "kind": "large-link" if large else "file", "status": state, "bytes": size}
        if large and expires is not None:
            item["expires"] = expires.strftime("%Y-%m-%d %H:%M")
        out.append(item)
    return out


_RECIPIENT_KEYS = ("to", "cc", "bcc")
_YAML_ESCAPE = re.compile(r"\\(.)")


def recipients(markdown: str) -> dict[str, str | None]:
    """To/Cc/Bcc from the mailon front matter as written; a missing key is None (Bcc not filled yet)."""
    found: dict[str, str | None] = dict.fromkeys(_RECIPIENT_KEYS)
    lines = markdown.split("\n")
    if not lines or lines[0].strip() != "---":
        return found
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, _sep, value = line.partition(":")
        value = value.strip()
        if key in found and found[key] is None:
            quoted = len(value) >= 2 and value[0] == value[-1] == '"'
            found[key] = _YAML_ESCAPE.sub(r"\1", value[1:-1]) if quoted else value
    return found


def without_bcc(markdown: str) -> str:
    """The document minus its front-matter ``bcc:`` line (search and snippets never show Bcc)."""
    lines = markdown.split("\n")
    if not lines or lines[0].strip() != "---" or "---" not in (line.strip() for line in lines[1:]):
        return markdown
    end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    return "\n".join(line for i, line in enumerate(lines) if not (0 < i < end and line.startswith("bcc:")))


def rank_candidates(candidates: list[dict]) -> list[dict]:
    """Order `resolve` candidates deterministically: organization > contacts > history.

    Measured: one person returned three candidates carrying two distinct addresses, with
    nothing in the response saying which was current. A caller that picks arbitrarily
    sends to the wrong recipient, and that is an irreversible external effect — the
    owner approval gate catches it with human eyes, but a gate is a last line of
    defence, not a decision procedure. Unknown groups sort last rather than raise.
    """
    order = {group: index for index, group in enumerate(RESOLVE_GROUP_PRIORITY)}
    return sorted(
        candidates, key=lambda item: order.get(str(item.get("group", "")), len(order))
    )


def distinct_addresses(candidates: list[dict]) -> int:
    """How many different addresses the candidate set actually carries."""
    return len({str(item.get("email", "")).strip().lower() for item in candidates if item.get("email")})


def render_candidate(candidate: dict, masked: bool, salt: str) -> dict:
    item = {
        "group": str(candidate.get("group", "")), "name": str(candidate.get("name", "")),
        "email": str(candidate.get("email", "")), "org": str(candidate.get("org", "")),
    }
    if masked:
        item.update({key: mask_value(item[key], salt) for key in ("name", "email", "org")})
    return item