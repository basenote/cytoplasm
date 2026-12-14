"""MailOn "대용량 첨부" links in the attachment list (owner Q956, 2026-12-14).

On 2026-12-14 a 13.7 MB pptx behind a large-file link was cut at the sync's 90 s budget and saved
by a later retry 28 minutes on. In between, mail-get listed no attachments at all and
mail-attachment answered "no saved attachment by that name", so nobody could tell a file still
being fetched from a name typed wrong, or see until when the link downloads. A new file so the
existing large-link and gate cases keep their pins.
"""
from __future__ import annotations

import http.server
import inspect
import json
import shlex
import sqlite3
import sys
import threading
import types
from argparse import Namespace
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
for name in ("pyotp", "dotenv", "bs4"):
    if name not in sys.modules:
        try:
            __import__(name)
        except ImportError:
            stub = types.ModuleType(name)
            stub.TOTP = stub.load_dotenv = stub.BeautifulSoup = object  # type: ignore[attr-defined]
            sys.modules[name] = stub
sys.path.insert(0, str(ROOT / "skills/mail/vendor"))
sys.path.insert(0, str(ROOT / "skills/mail/scripts"))

import mail_wrapper  # noqa: E402
import mail_wrapper_read  # noqa: E402
import mailon_interface  # noqa: E402
from mailon import scraper as scraper_mod  # noqa: E402
from mailon.state import StateDB  # noqa: E402

from automation.yoodori_gate import yoodori_read_gate as gate  # noqa: E402

PPTX = "공간 배치 현황 자료.pptx"
HWP = "확인 사항.hwp"
LARGE = "https://mailon.kr:443/bigfileDownload/TOKENxyz"
BOX = ("대용량 첨부파일 1 개 (13.7MB) 다운로드 : ~ {date} ( 14 일간보관, 50 회 다운로드 가능) "
       f"{PPTX} (13.7MB) PC에 저장\n본문")


def test_the_cached_large_link_contract_matches_the_vendored_scraper() -> None:
    cached = mailon_interface.LARGE_FILE_LINKS
    assert cached["path"] == scraper_mod.MAILON_LARGE_FILE_PATH
    assert frozenset(cached["hosts"]) == scraper_mod.LARGE_FILE_HOSTS
    assert cached["expired_error"] == scraper_mod.EXPIRED_LARGE_LINK_ERROR
    file_limit = inspect.signature(scraper_mod.InboxScraper.retry_failed_attachments).parameters["max_attempts"]
    assert cached["retry_attempts"] == {"file": file_limit.default, "large-link": scraper_mod.EXTERNAL_MAX_ATTEMPTS}


def test_the_expiry_is_read_from_the_large_file_box_in_mail_host_time() -> None:
    assert mail_wrapper_read.large_link_expiry(BOX.format(date="2026.12.25 18:14")) == datetime(2026, 12, 25, 18, 14)
    # A plain "다운로드" line outside the box is not an expiry.
    assert mail_wrapper_read.large_link_expiry("다운로드 : ~ 2026.12.25 18:14") is None


def _mailbox(repo: Path, rows: list[tuple[str, str, str, int | None, str | None]], body: str,
             attempts: int = 1) -> Path:
    data = repo / "data"
    (data / "mails").mkdir(parents=True)
    (data / "mails/m.md").write_text(body, encoding="utf-8")
    db = data / "state.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE messages (uid TEXT PRIMARY KEY, folder TEXT, subject TEXT, sender TEXT,"
                 " recv_date TEXT, markdown_path TEXT, saved_at INTEGER)")
    conn.execute("INSERT INTO messages VALUES ('9900001', 'inbox', 's', 'x', '2026-12-14T15:41:19',"
                 " 'data/mails/m.md', 1)")
    conn.execute("CREATE TABLE attachments (uid TEXT, filename TEXT, href TEXT, status TEXT, size_bytes INTEGER,"
                 " error_msg TEXT, attempts INTEGER, local_path TEXT, first_seen INTEGER, last_attempt INTEGER)")
    for filename, href, status, size, error in rows:
        conn.execute("INSERT INTO attachments (uid, filename, href, status, size_bytes, error_msg, attempts)"
                     " VALUES ('9900001', ?, ?, ?, ?, ?, ?)", (filename, href, status, size, error, attempts))
    conn.commit()
    conn.close()
    return db


def _get(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], repo: Path,
         masked: bool = False) -> dict:
    monkeypatch.setenv("MAIL_WRAPPER_REPO", str(repo))
    monkeypatch.delenv("MAIL_WRAPPER_DB", raising=False)
    assert mail_wrapper.cmd_get(Namespace(uid="9900001", body=False, masked=masked)) == 0
    return json.loads(capsys.readouterr().out)["mail"]


def test_mail_get_lists_a_large_link_still_being_fetched_with_its_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    # Given: the 2026-12-14 state between the cut first try and the retry.
    _mailbox(tmp_path, [(HWP, "https://mailon.kr/mail/manage/attach/download?mailUid=1", "ok", 121344, None),
                        (PPTX, LARGE, "fail", 14360435, "large download still unfinished after 90s")],
             BOX.format(date="2099.12.25 18:14"))
    # When
    mail = _get(monkeypatch, capsys, tmp_path)
    # Then: both names mail-attachment takes, which one is on the node, and until when the link works.
    assert mail["attachments"] == [
        {"name": HWP, "kind": "file", "status": "saved", "bytes": 121344},
        {"name": PPTX, "kind": "large-link", "status": "not_saved", "bytes": 14360435,
         "expires": "2099-12-25 18:14"},
    ]
    assert "TOKENxyz" not in json.dumps(mail)


def test_a_large_link_past_its_date_reads_expired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _mailbox(tmp_path, [("a.pptx", LARGE, "fail", None, "large download still unfinished after 90s"),
                        ("b.zip", "https://filefree.mailplug.com/download/b", "fail", None,
                         scraper_mod.EXPIRED_LARGE_LINK_ERROR)],
             BOX.format(date="2001.01.01 00:00"))
    assert [item["status"] for item in _get(monkeypatch, capsys, tmp_path)["attachments"]] == ["expired", "expired"]


def test_the_expiry_page_before_the_box_date_is_not_expired_and_counts_only_without_a_date() -> None:
    error = scraper_mod.EXPIRED_LARGE_LINK_ERROR
    state = mail_wrapper_read._attachment_state
    now = datetime(2026, 12, 14, 18, 0)
    # A temporary HTML page while the box still says 12-25: the collector keeps trying.
    assert state("fail", True, 1, error, datetime(2026, 12, 25, 18, 14), now) == "not_saved"
    assert state("fail", True, 1, error, None, now) == "expired"
    assert state("fail", True, 1, "timed out", None, now) == "not_saved"


def test_a_row_whose_retries_are_used_up_reads_failed_at_the_scrapers_limits() -> None:
    state = mail_wrapper_read._attachment_state
    now = datetime(2026, 12, 14, 18, 0)
    future = datetime(2099, 1, 1)
    assert state("fail", False, 4, "x", None, now) == "not_saved"
    assert state("fail", False, 5, "x", None, now) == "failed"
    assert state("fail", True, 9, "x", future, now) == "not_saved"
    assert state("fail", True, 10, "x", future, now) == "failed"


def test_an_index_without_the_newer_columns_lists_nothing_and_get_still_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    db = _mailbox(tmp_path, [], "본문")
    conn = sqlite3.connect(db)
    conn.execute("DROP TABLE attachments")
    conn.execute("CREATE TABLE attachments (uid TEXT, filename TEXT, status TEXT)")
    conn.commit()
    conn.close()
    assert _get(monkeypatch, capsys, tmp_path)["attachments"] == []


def test_the_box_date_is_compared_on_the_webmail_clock() -> None:
    assert abs((mail_wrapper_read.mail_host_now() - datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None))
               .total_seconds()) < 5


def test_a_saved_large_link_stays_saved_after_its_date_and_masked_names_are_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _mailbox(tmp_path, [(PPTX, LARGE, "ok", 14360435, None)], BOX.format(date="2001.01.01 00:00"))
    [item] = _get(monkeypatch, capsys, tmp_path, masked=True)["attachments"]
    assert item["status"] == "saved" and item["kind"] == "large-link"
    assert item["name"] == mail_wrapper.mask_value(PPTX, "") and PPTX not in json.dumps(item)


class _ExpiredPage(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):  # noqa: N802
        _ExpiredPage.hits += 1
        page = "<html>기간이 만료된 파일입니다</html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args):
        pass


@pytest.fixture
def expired_server(monkeypatch: pytest.MonkeyPatch):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _ExpiredPage)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(scraper_mod, "LARGE_FILE_HOSTS", frozenset({"127.0.0.1"}))
    _ExpiredPage.hits = 0
    yield f"http://127.0.0.1:{httpd.server_address[1]}/download/x/a.pptx"
    httpd.shutdown()


def _scraper(tmp_path: Path):
    s = object.__new__(scraper_mod.InboxScraper)
    s.attachments_dir = tmp_path / "att"
    s.browser = None
    s.large_download_budget_s = None
    s.download_deadline = None
    return s


def test_an_expired_page_is_recorded_as_such_leaves_no_file_and_is_still_retried_by_count(
    tmp_path: Path, expired_server: str,
) -> None:
    # Given: a large-file link whose server now answers with its HTML notice page.
    db = StateDB(tmp_path / "state.db")
    db.record_attachment("7", filename="a.pptx", href=expired_server, status="fail", error_msg="timed out")
    with db._conn() as c:
        c.execute("UPDATE attachments SET last_attempt = last_attempt - 86400")
        c.commit()
    scraper = _scraper(tmp_path)
    # When: the retry phase runs, then runs again once its wait is over.
    assert scraper.retry_failed_attachments(db) == (0, 1)
    with db._conn() as c:
        c.execute("UPDATE attachments SET last_attempt = last_attempt - 86400")
        c.commit()
    second = scraper.retry_failed_attachments(db)
    # Then: the row names the expiry page and no partial file is left; a temporary page must not
    # drop a file for good, so the next due run asks again (mail-get decides expiry by the box date).
    [row] = db.all_failed_attachments(max_attempts=scraper_mod.EXTERNAL_MAX_ATTEMPTS)
    assert row["error_msg"] == scraper_mod.EXPIRED_LARGE_LINK_ERROR
    assert second == (0, 1) and _ExpiredPage.hits == 2
    assert not [path for path in (tmp_path / "att").rglob("*") if path.is_file()]


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    data = home / ".hermes/mailon-runtime/state/data"
    data.mkdir(parents=True)
    conn = sqlite3.connect(data / "state.db")
    conn.execute("CREATE TABLE attachments (uid TEXT, filename TEXT, href TEXT, status TEXT, size_bytes INTEGER,"
                 " error_msg TEXT, attempts INTEGER, local_path TEXT, first_seen INTEGER, last_attempt INTEGER)")
    conn.execute("INSERT INTO attachments (uid, filename, status) VALUES ('9900001', ?, 'ok')", (HWP,))
    conn.execute("INSERT INTO attachments (uid, filename, href, status) VALUES ('9900001', ?, ?, 'fail')",
                 (PPTX, LARGE))
    conn.commit()
    conn.close()
    (data / "attachments/9900001").mkdir(parents=True)
    (data / "attachments/9900001" / HWP).write_bytes(b"hwp")
    monkeypatch.setattr(gate, "HOME", home)
    monkeypatch.setattr(gate, "STAGING", home / ".local/share/yoodori-staging")
    monkeypatch.setattr(gate, "_release_modules", lambda: (None, SimpleNamespace(resolve_token=lambda environ=None: "t")))
    monkeypatch.setattr(gate, "_owner_id", lambda: "111111111111111111")
    monkeypatch.setattr(gate, "_log", lambda *a: None)
    return home


def _run(monkeypatch: pytest.MonkeyPatch, *words: str) -> int:
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", shlex.join(["mail-attachment", *words]))
    return gate.main()


def test_a_named_large_link_not_on_the_node_yet_is_refused_as_such(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert _run(monkeypatch, "9900001", PPTX) == 2
    assert "not on the node yet; mail-get shows its status" in capsys.readouterr().err
    # A name the mail never had keeps the old refusal.
    assert _run(monkeypatch, "9900001", "없는.pdf") == 2
    assert "no saved attachment by that name" in capsys.readouterr().err


def test_all_names_the_large_link_it_could_not_stage(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert _run(monkeypatch, "9900001", "--all") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("STAGED mail-9900001-1.hwp ")
    assert lines[1] == f"NOT-STAGED original={PPTX} reason=not on the node yet; mail-get shows its status"
