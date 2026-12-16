"""A large-file link another mail of the thread already saved is copied, not downloaded again.

2026-12-16: a reply quoted the original mail's 32 MB large-file link. The original's copy was
saved and archived in the morning; the reply fetched the same link at about 10 KB/s that
afternoon, every try was cut off, and the archive recovery sent its five-tries notice.
"""
from __future__ import annotations

import http.server
import sys
import threading
import time
import types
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

from mailon import scraper as scraper_mod  # noqa: E402
from mailon.state import StateDB  # noqa: E402

BODY = b"%PDF-1.7 white paper" * 500


class _Handler(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):  # noqa: N802
        _Handler.hits += 1
        self.send_response(200)
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *args):
        pass


class _NoBrowser:
    def __getattr__(self, name):
        raise AssertionError(f"browser must not be used for a large-file link: {name}")


@pytest.fixture
def link(monkeypatch):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(scraper_mod, "LARGE_FILE_HOSTS", frozenset({"127.0.0.1"}))
    _Handler.hits = 0
    yield f"http://127.0.0.1:{httpd.server_address[1]}/download/box/paper.pdf"
    httpd.shutdown()


def _scraper(tmp_path):
    s = object.__new__(scraper_mod.InboxScraper)
    s.attachments_dir = tmp_path / "att"
    s.browser = _NoBrowser()
    return s


def _saved_original(tmp_path, db, href, name="paper.pdf"):
    original = tmp_path / "att" / "100" / name
    original.parent.mkdir(parents=True)
    original.write_bytes(BODY)
    db.record_attachment("100", filename=name, href=href, status="ok",
                         size_bytes=len(BODY), local_path=str(original))


def test_a_reply_with_the_saved_large_link_is_retried_by_copying_the_saved_file(tmp_path, link):
    # Given: the original mail saved the link's file, and the reply's copy failed on a slow link.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    db.record_attachment("200", filename="paper.pdf", href=link, status="fail",
                         error_msg="The read operation timed out")
    # When: the sync's retry takes the failed row.
    ok = _scraper(tmp_path)._retry_one(db, {"uid": "200", "filename": "paper.pdf", "href": link})
    # Then: the reply holds the same bytes without one request to the link server.
    assert ok and _Handler.hits == 0
    copy = tmp_path / "att" / "200" / "paper.pdf"
    assert copy.read_bytes() == BODY
    assert db.has_attachment_ok("200", "paper.pdf")
    assert not list(copy.parent.glob("*.part"))


def test_a_saved_copy_whose_file_is_gone_falls_back_to_the_download(tmp_path, link):
    # Given: the original's row says ok but its file was removed.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    (tmp_path / "att" / "100" / "paper.pdf").unlink()
    # When / Then: nothing is reused, and the download still fetches the file.
    scraper = _scraper(tmp_path)
    assert scraper.reuse_saved_large_link(db, "200", "paper.pdf", link) is None
    assert scraper._retry_one(db, {"uid": "200", "filename": "paper.pdf", "href": link})
    assert _Handler.hits == 1


def test_a_webmail_link_is_never_copied_from_another_mail(tmp_path):
    # Given: a saved row whose link is the webmail's own (each mail's attachment is its own file).
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, "https://mailon.kr/mail/download?uid=100&no=1")
    # When / Then: a different mail with that link gets no copy.
    assert _scraper(tmp_path).reuse_saved_large_link(
        db, "200", "paper.pdf", "https://mailon.kr/mail/download?uid=100&no=1") is None


def test_without_a_state_db_nothing_is_reused(tmp_path, link):
    assert _scraper(tmp_path).reuse_saved_large_link(None, "200", "paper.pdf", link) is None


def test_an_empty_saved_file_is_not_copied(tmp_path, link):
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    (tmp_path / "att" / "100" / "paper.pdf").write_bytes(b"")
    assert _scraper(tmp_path).reuse_saved_large_link(db, "200", "paper.pdf", link) is None


def test_a_failed_copy_leaves_no_part_file_and_falls_back(tmp_path, link, monkeypatch):
    # Given: the saved copy exists but the disk refuses the copy.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)

    def refuse(*_args, **_kwargs):
        raise OSError("no space left on device")

    monkeypatch.setattr(scraper_mod.shutil, "copyfile", refuse)
    # When / Then: nothing is reused and no partial file stays behind.
    assert _scraper(tmp_path).reuse_saved_large_link(db, "200", "paper.pdf", link) is None
    assert not list((tmp_path / "att").rglob("*.part"))


def _spent_reply(db, href, tries=scraper_mod.EXTERNAL_MAX_ATTEMPTS):
    for _ in range(tries):
        db.record_attachment("200", filename="paper.pdf", href=href, status="fail",
                             error_msg="The read operation timed out")


def test_a_row_past_the_retry_cap_is_copied_from_the_saved_file(tmp_path, link):
    # Given: the reply's row spent every try before the saved original could be copied.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    _spent_reply(db, link)
    # When: the sync's retry phase runs.
    succeeded, failing = _scraper(tmp_path).retry_failed_attachments(db)
    # Then: the copy saves it without one request to the link server.
    assert (succeeded, failing) == (1, 0) and _Handler.hits == 0
    assert (tmp_path / "att" / "200" / "paper.pdf").read_bytes() == BODY
    assert db.has_attachment_ok("200", "paper.pdf")


def test_a_row_past_the_retry_cap_without_a_saved_copy_is_left_alone(tmp_path, link, monkeypatch):
    # Given: a spent row whose link no other mail saved, past its backoff (only the cap holds it).
    monkeypatch.setattr(scraper_mod, "retry_due", lambda rec, now=None: True)
    db = StateDB(tmp_path / "state.db")
    _spent_reply(db, link)
    before = db.attachment_record("200", "paper.pdf")
    # When: the sync's retry phase runs.
    result = _scraper(tmp_path).retry_failed_attachments(db)
    # Then: no download, no new attempt, the row stays failed.
    assert result == (0, 0) and _Handler.hits == 0
    assert db.attachment_record("200", "paper.pdf") == before


def test_a_spent_row_whose_saved_file_is_gone_is_left_alone(tmp_path, link, monkeypatch):
    # Given: the original's row says ok but its file was removed; backoff is over.
    monkeypatch.setattr(scraper_mod, "retry_due", lambda rec, now=None: True)
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    (tmp_path / "att" / "100" / "paper.pdf").unlink()
    _spent_reply(db, link)
    before = db.attachment_record("200", "paper.pdf")
    # When / Then: the link is not fetched again and the row is untouched.
    assert _scraper(tmp_path).retry_failed_attachments(db) == (0, 0) and _Handler.hits == 0
    assert db.attachment_record("200", "paper.pdf") == before


EXPIRY_PAGE = "<script>alert('다운로드 기간이 만료되었거나, 파일이 없습니다.');</script>".encode()


@pytest.mark.parametrize("page", [
    EXPIRY_PAGE,
    b"\r\n" * 40 + b"\t<!DOCTYPE html><html><body>gone</body></html>",
    b"\xef\xbb\xbf<HTML><body>gone</body></HTML>",
])
def test_a_saved_expired_link_page_is_never_copied(tmp_path, link, page):
    # Given: an old row saved the link server's expiry page as the file and marked it ok.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link, name="bundle.zip")
    (tmp_path / "att" / "100" / "bundle.zip").write_bytes(page)
    _spent_reply(db, link)
    before = db.attachment_record("200", "paper.pdf")
    # When: the sync's retry phase runs.
    scraper = _scraper(tmp_path)
    assert scraper.reuse_saved_large_link(db, "200", "paper.pdf", link) is None
    assert scraper.retry_failed_attachments(db) == (0, 0)
    # Then: the page is not handed on and the reply's row stays failed.
    assert not (tmp_path / "att" / "200").exists() and _Handler.hits == 0
    assert db.attachment_record("200", "paper.pdf") == before


def test_the_real_saved_copy_is_used_when_another_copy_is_the_expiry_page(tmp_path, link):
    # Given: two mails saved the link; the newer copy is the expiry page, the older the real file.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    page = tmp_path / "att" / "150" / "paper.pdf"
    page.parent.mkdir(parents=True)
    page.write_bytes(EXPIRY_PAGE)
    db.record_attachment("150", filename="paper.pdf", href=link, status="ok",
                         size_bytes=len(EXPIRY_PAGE), local_path=str(page))
    _spent_reply(db, link)
    # When
    assert _scraper(tmp_path).retry_failed_attachments(db) == (1, 0)
    # Then: the real file is copied, not the page.
    assert (tmp_path / "att" / "200" / "paper.pdf").read_bytes() == BODY


def test_a_large_real_html_attachment_is_still_copied(tmp_path, link):
    # Given: the saved file really is a big HTML report.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link, name="report.html")
    report = b"<!doctype html><html>" + b"x" * (128 * 1024) + b"</html>"
    (tmp_path / "att" / "100" / "report.html").write_bytes(report)
    # When
    saved = _scraper(tmp_path).reuse_saved_large_link(db, "200", "report.html", link)
    # Then
    assert saved is not None and saved.local_path.read_bytes() == report


def test_the_copy_pass_stops_at_the_retry_phase_deadline(tmp_path, link):
    # Given: a spent row with a saved copy, and a retry phase whose deadline has passed.
    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    _spent_reply(db, link)
    before = db.attachment_record("200", "paper.pdf")
    # When
    copied = _scraper(tmp_path).copy_saved_large_links(db, deadline=time.monotonic() - 1)
    # Then: nothing is copied and the row waits for the next run, unchanged.
    assert copied == 0 and not (tmp_path / "att" / "200").exists()
    assert db.attachment_record("200", "paper.pdf") == before


def test_the_archive_recovery_fetch_copies_the_saved_file_without_the_link_server(
        tmp_path, link, monkeypatch):
    # Given: the archive recovery's fetch process, with the real MailOn state DB and scraper.
    import mail_attachment_retry as retry

    db = StateDB(tmp_path / "state.db")
    _saved_original(tmp_path, db, link)
    db.record_attachment("200", filename="paper.pdf", href=link, status="fail",
                         error_msg="The read operation timed out")
    cfg = SimpleNamespace(state_db_path=tmp_path / "state.db", attachments_dir=tmp_path / "att")
    fakes = {
        "mailon.config": {"load_config": lambda: cfg},
        "mailon.login": {"login": lambda browser, config: None},
        "mailon.main": {"_make_browser": lambda config: SimpleNamespace(close=lambda: None)},
    }
    for name, attributes in fakes.items():
        module = types.ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "argv", ["retry", "200", "paper.pdf", "600"])
    # When
    assert retry.main() == 0
    # Then: the reply's copy is saved and recorded without one request to the link server.
    assert _Handler.hits == 0
    assert (tmp_path / "att" / "200" / "paper.pdf").read_bytes() == BODY
    assert db.has_attachment_ok("200", "paper.pdf")
