"""Scrape the mailon.kr inbox using its internal JSON APIs.

REVERSE-ENGINEERED APIs (Crinity G-Cloud):

  1) POST /mail/list_async.json
     Body (URL-encoded form):
       folderUid=<id>, page=<n>, listCountPerPage=20, currentPage=<n>,
       sortField=timeMillis, sortDir=DESC, start=<n*20>, limit=20,
       includeContent=false
     Response (JSON):
       { "result": true,
         "folder": { "folderUid": 49527, "newMsgNum": 220, ... },
         "contents": [
           { "mailUid": 7425666, "folderUid": 49527,
             "adrFrom": "..., adrFromName, adrFromEml,
             "adrTo": "...", "subject": "...",
             "timeMillis": 1776836838000, "attachCount": 0,
             "isSeen": 1, "isFlagged": 0, "msgSize": 118742, ... },
           ...
         ],
         "pagingInfo": {...}
       }

  2) GET /mail/view_async?mailUid=<uid>&folderUid=<fid>&_dc=<ms>
     Response: HTML fragment with:
       <input id="timeMillis" value="..." />         (Unix ms)
       <input id="userEmail" value="..." />
       <div id="mvw_wrap">
         <div class="hd"><h4>...subject...</h4></div>
         <li id="from-item-0" data-address="..." data-personal="..." />
         <li id="to-item-0"   data-address="..." data-personal="..." />
         <li id="cc-item-0"   ... />                 (optional)
         <li id="bcc-item-0"  ... />                 (optional; a sent mail, sender's view)
         <div class="bd">
           <div class="ct">...full body HTML...</div>
         </div>
       </div>

  3) INBOX folderUid resolution:
     Harvested once from the DOM (sidebar link with name="받은메일함")
     or from any mail row's onclick attribute.

This eliminates all DOM-scraping fragility for listing + parsing.
"""
from __future__ import annotations

import base64
import http.client
import json
import logging
import re
import shutil
import time
import traceback
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Generator
from urllib.parse import urljoin, urlencode, urlsplit

from bs4 import BeautifulSoup

from .browser import AgentBrowser, BrowserError
from .config import keep_unread
from .folders import _fetch_all_folder_page, recover_inbox_uid
from .state import StateDB
from .writer import Attachment, Mail


log = logging.getLogger(__name__)


# ------------------------------------------------------------ constants

MAILON_ORIGIN = "https://mailon.kr"
LIST_ENDPOINT = "/mail/list_async.json"
VIEW_ENDPOINT = "/mail/view_async"
PAGE_SIZE = 20
#: Most pages one user folder's walk reads (500 rows); the date cutoff usually ends it first.
USER_FOLDER_MAX_PAGES = 25

# Attachment download strategy thresholds.
# Small attachments: use in-browser fetch + base64 (simple, fast).
# Large attachments: extract cookies from browser session and download
# via Python urllib streaming to disk (no memory limit, streams 1GB+).
SMALL_ATTACHMENT_MAX_BYTES = 30 * 1024 * 1024   # 30 MB
# Mailplug "대용량 첨부" links point outside the webmail origin, so an in-page fetch() fails
# with a CORS "Failed to fetch". They are public download URLs (no login, 2026-10-19 check), so
# they are fetched directly — never with the webmail session cookies, which stay on mailon.kr.
LARGE_FILE_HOSTS = frozenset({"filefree.mailplug.com"})
# MailOn's own "대용량 첨부파일" box links to mailon.kr/bigfileDownload/<token>/ (mixed case, so the
# '/download' selector never matched it). Also public: 200 + the file without cookies (2026-10-19).
# Other institutes run the same webmail (e.g. a sender's own mail host), with the same path.
MAILON_LARGE_FILE_PATH = "/bigfileDownload/"
# An expired large-file link answers 200 with MailOn's HTML notice page. This exact error is left
# on its row; mail-get reads it as expired only when the mail's box shows no date to go by
# (scripts/mailon_interface.LARGE_FILE_LINKS caches it). A temporary HTML page is retried as usual.
EXPIRED_LARGE_LINK_ERROR = "large-file link returned an HTML page (expired link)"
# Links that failed under the old in-page fetch get a fresh retry budget on top of the usual 5.
EXTERNAL_MAX_ATTEMPTS = 10
# Webmail buttons that look like attachment links: English UI "Save" (the file's own href) and
# "Download all" (a zip of every file), the large-file box's "PC에 저장", and the Korean labels.
BUTTON_NAMES = frozenset({
    "모두저장", "저장", "미리보기", "전체저장", "다운로드", "Save", "Download all", "PC에 저장",
})


# The webmail's own hosts: only these get its session cookies when a slow in-page fetch is
# streamed instead (2026-11-16), never a foreign host an attachment link happens to point at.
WEBMAIL_HOSTS = frozenset({"mailon.kr"})
WEBMAIL_SCHEME = "https"


def is_webmail_link(href: str) -> bool:
    parts = urlsplit(href or "")
    return parts.scheme == WEBMAIL_SCHEME and parts.hostname in WEBMAIL_HOSTS


class _WebmailOnlyCookieRedirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect, but the session cookie never leaves the webmail's own https hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and not is_webmail_link(newurl):
            new.remove_header("Cookie")
        return new


def is_large_file_link(href: str) -> bool:
    parts = urlsplit(href or "")
    if parts.scheme == "https" and parts.path.startswith(MAILON_LARGE_FILE_PATH):
        return True
    return parts.hostname in LARGE_FILE_HOSTS
URLLIB_CHUNK_SIZE = 1024 * 1024                  # 1 MB per read
# 2026-10-21: two sync runs in a row hit the wrapper's 900 s limit while large-file links were
# being downloaded: one external host stopped at 8 MiB until its 300 s read timeout, and the
# webmail's own large-file server sent a 22 MB file at about 32 KB/s for 11 minutes. The sync's
# job is to save new mails, so it gives each large download this long; a file that is still
# coming stays 'fail' for the next retry and for the attachment archive's own recovery run,
# which keeps no budget (see mail_attachment_retry.py).
SYNC_LARGE_DOWNLOAD_BUDGET_S = 90.0
# 2026-12-09: the webmail sent three 1-1.3 MB attachments of one mail at about 14 KB/s, so each
# stopped at the 90 s above in the sync and again in its retries (the retry phase used the same
# budget). A retried file gets this long instead, and the whole retry phase ends at the deadline
# the sync passes (main.SYNC_RETRY_PHASE_END_S), so the run still ends inside the wrapper's 900 s.
RETRY_LARGE_DOWNLOAD_BUDGET_S = 600.0
#: A retried file is started only with at least this long left before the retry phase's
#: deadline: with less it gets no more than its first try had (a 30 s in-page fetch, then 90 s
#: streamed), so it waits for the next run instead, without spending an attempt.
RETRY_MIN_START_S = 120.0

# How long the inbox list may take to show its first row after login. It was 90 s (31 polls);
# from 2026-11-30 the node's polls before the first row rose from at most 5 (11-29) to 21
# (11-30) and 28 (12-01), and one 12-01 run hit the 31-poll end. 150 s keeps that slowest
# day well inside the budget; the sync passes MAILON_INBOX_WAIT_S when a node sets it.
INBOX_WAIT_S = 150.0
# Longest single socket wait when a budget is set, so a stalled server cannot hold one read
# far past the budget.
BUDGETED_READ_TIMEOUT_S = 30.0
# A failed attachment waits before the sync tries it again (30 min, doubling per attempt, at
# most 6 h), so the same slow file is not re-fetched on every 10-minute tick.
RETRY_BACKOFF_BASE_S = 30 * 60
RETRY_BACKOFF_MAX_S = 6 * 60 * 60


# Before the downloader refused a text/html answer, an expired large-file link was saved as the
# link server's 93-byte "download period expired" alert page under the file's own name and marked
# ok; copying such a file would hand that page on as another mail's attachment. Only a small file is
# judged, so a real multi-megabyte .html (or HTML-format .xls) attachment is still reused.
_HTML_PAGE_STARTS = (b"<script", b"<html", b"<!doctype html")
_HTML_PAGE_MAX_BYTES = 64 * 1024


def _is_html_page(path: Path) -> bool:
    if path.stat().st_size > _HTML_PAGE_MAX_BYTES:
        return False
    with path.open("rb") as f:
        head = f.read(4096).removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    return head.startswith(_HTML_PAGE_STARTS)


def retry_due(rec: dict | None, now: float | None = None) -> bool:
    """True unless this attachment failed recently enough to wait (no record = due)."""
    if not rec or rec.get("status", "fail") != "fail" or not rec.get("last_attempt"):
        return True
    attempts = max(1, int(rec.get("attempts") or 1))
    wait = min(RETRY_BACKOFF_BASE_S * 2 ** (attempts - 1), RETRY_BACKOFF_MAX_S)
    return (time.time() if now is None else now) - int(rec["last_attempt"]) >= wait
MAX_MAIL_FETCH_ATTEMPTS = 3
MAIL_FETCH_RETRY_DELAY_S = 2.0


# ------------------------------------------------------------ helpers

def _unwrap_eval(raw: str):
    """Unwrap agent-browser eval output and JSON-parse."""
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = json.loads(raw)
    return json.loads(raw) if isinstance(raw, str) else raw


def parse_korean_date(text: str) -> datetime | None:
    """Parse list-view date strings like '26.04.20 13:28'."""
    if not text:
        return None
    text = re.sub(r"\([^)]*\)", "", text).strip()
    patterns = [
        "%y.%m.%d %H:%M",
        "%Y.%m.%d %H:%M:%S",
        "%Y.%m.%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y.%m.%d",
        "%Y-%m-%d",
        "%y.%m.%d",
    ]
    for fmt in patterns:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_millis(ms: int | str | None) -> datetime | None:
    """Convert Unix millisecond timestamp to datetime."""
    if ms is None:
        return None
    try:
        n = int(ms)
        if n <= 0:
            return None
        return datetime.fromtimestamp(n / 1000)
    except (ValueError, TypeError, OSError):
        return None


@dataclass
class MailRef:
    """Metadata for one mail in the inbox list (from list_async.json)."""
    uid: str
    folder_uid: str
    subject: str
    sender: str          # adrFrom (formatted string)
    to: str              # adrTo
    date: datetime | None
    size: int            # msgSize (bytes)
    unread: bool
    flagged: bool
    attach_count: int


# ---------------------------------------------------- filename helpers

# Matches trailing " <digits>" where digits = byte size reported by UI.
# Observed pattern: "파일명.확장자 547980148" (size = 547 MB mp4).
# We require at least 4 digits to avoid eating legitimate numeric suffixes.
_TRAILING_SIZE_RE = re.compile(r"\s+(\d{4,})\s*$")
# Also seen (2024-2026 node data, 25 rows): "파일명.pptx (1.37 MB)" / "파일명.mp4 12.9 MB".
_TRAILING_HUMAN_SIZE_RE = re.compile(r"\s*\(?\s*(\d+(?:\.\d+)?)\s*([KMG])B\s*\)?\s*$", re.I)
_UNIT = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}


def split_filename_and_size(raw: str) -> tuple[str, int | None]:
    """Split '파일.mp4 547980148' into ('파일.mp4', 547980148).

    mailon.kr's UI renders attachment links as "<filename> <bytes>" in
    the text content; our scraper picks up both. Strip the trailing size.

    Also handles common variants:
      - 'file.pdf 123456'      -> ('file.pdf', 123456)
      - 'file.pdf'             -> ('file.pdf', None)
      - 'file 123 v2.pdf 456'  -> ('file 123 v2.pdf', 456)   (only trailing)
      - '이름.hwp'             -> ('이름.hwp', None)
    """
    if not raw:
        return "", None
    s = raw.strip()
    m = _TRAILING_SIZE_RE.search(s)
    if not m:
        human = _TRAILING_HUMAN_SIZE_RE.search(s)
        name = s[:human.start()].strip() if human else ""
        if human and "." in name:
            return name, int(float(human.group(1)) * _UNIT[human.group(2).upper()])
        return s, None
    try:
        size = int(m.group(1))
    except ValueError:
        return s, None
    return _TRAILING_SIZE_RE.sub("", s).strip(), size


# ---------------------------------------------------- view_async parser

def _format_address(personal: str, address: str) -> str:
    """Format 'Name <email>' or just 'email'."""
    personal = (personal or "").strip()
    address = (address or "").strip()
    if personal and address:
        return f'"{personal}" <{address}>'
    return address or personal or ""


def parse_view_async_html(html: str) -> dict:
    """Parse /mail/view_async response HTML into structured fields."""
    soup = BeautifulSoup(html, "lxml")

    out: dict = {
        "subject": "", "from": "", "to": "", "cc": "", "bcc": "",
        "date": None, "body_html": "", "body_text": "",
        "attachments": [],
    }

    # Hidden inputs (timeMillis, mailUid, etc.)
    hidden = {}
    for inp in soup.select('input[type="hidden"][id]'):
        hidden[inp.get("id")] = inp.get("value", "")
    tm = hidden.get("timeMillis")
    if tm and str(tm).isdigit():
        out["date"] = parse_millis(tm)

    # Subject: <div class="hd"> <h4>...subject...</h4> </div>
    subject = ""
    for sel in ("#mvw_wrap .hd h4", ".hd h4", "#mvw_wrap .hd"):
        el = soup.select_one(sel)
        if el:
            text = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
            if text and len(text) < 500:
                subject = text
                break
    out["subject"] = subject

    # From / To / Cc / Bcc (the sender's own view of a sent mail lists bcc-item-N rows)
    for kind, key in (("from", "from-item-"), ("to", "to-item-"), ("cc", "cc-item-"),
                      ("bcc", "bcc-item-")):
        parts: list[str] = []
        for li in soup.select(f'li[id^="{key}"]'):
            addr = str(li.get("data-address") or "").strip()
            personal = str(li.get("data-personal") or "").strip()
            pair = _format_address(personal, addr)
            if pair:
                parts.append(pair)
        out[kind] = ", ".join(parts)

    # Body
    body_el = soup.select_one("#mvw_wrap .bd .ct") \
        or soup.select_one(".bd .ct") \
        or soup.select_one("#mvw_wrap .bd") \
        or soup.select_one(".bd")
    if body_el:
        out["body_html"] = body_el.decode_contents()
        out["body_text"] = body_el.get_text("\n", strip=True)

    # Attachments - filter out UI buttons (BUTTON_NAMES) and the zip-of-everything link
    seen = set()
    for sel in ('a[href*="/mail/download"]', 'a[href*="/download"]', 'a[href*="attach"]',
                f'a[href*="{MAILON_LARGE_FILE_PATH}"]'):
        for a in soup.select(sel):
            link = attachment_link(
                str(a.get("href") or ""),
                str(a.get("data-filename") or "")
                or str(a.get("download") or "")
                or a.get_text(" ", strip=True),
            )
            if link is None:
                continue
            key = (link["href"], link["filename"])
            if key in seen:
                continue
            seen.add(key)
            out["attachments"].append(link)

    return out


def attachment_link(href: str, raw_name: str) -> dict | None:
    """One attachment from a link, or None for scripts, buttons and the zip-of-everything link."""
    if not href or href.startswith("javascript") or "allDownload=true" in href:
        return None
    # Strip trailing size bytes (mailon.kr's UI quirk: "file.mp4 547980148")
    name, declared_size = split_filename_and_size(raw_name.strip())
    if not name or name in BUTTON_NAMES:
        return None
    return {"filename": name, "href": href, "declared_size": declared_size}


class SyncStop(BaseException):
    """The run is out of time. A BaseException on purpose: the per-mail loops log an ``Exception`` and go on."""


def failure_reason(error: Exception) -> str:
    """Why a read failed, never the exception text: that can quote a page, a subject or an address."""
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, TimeoutError):
        return "timed out"
    if isinstance(error, BrowserError):
        said = str(error).rpartition("stderr=")[2]  # after the command, which quotes our own script
        if status := re.search(r"\bHTTP (\d{3})\b", said):
            return f"HTTP {status[1]}"
        if "timed out" in said:
            return "timed out"
    frames = traceback.extract_tb(error.__traceback__)
    return f"at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "no detail"


# ------------------------------------------------------------ scraper class

class InboxScraper:
    """Scrape inbox using Crinity JSON APIs.

    Usage:
        scr = InboxScraper(browser, attachments_dir)
        scr.resolve_inbox_folder_uid()   # once, after login
        for mail in scr.iter_new_mails(skip_uids, limit=0):
            ...
    """

    def __init__(
        self, browser: AgentBrowser, attachments_dir: Path,
        *, folder_label: str = "inbox", all_folders: bool = False,
        large_download_budget_s: float | None = None,
        inbox_wait_s: float = INBOX_WAIT_S,
        unread_uids: set[str] | None = None,
    ) -> None:
        self.browser = browser
        self.attachments_dir = attachments_dir
        self.folder_label = folder_label
        self.all_folders = all_folders
        self.keep_unread = keep_unread()
        #: Mails a list showed unread. One run shares the set, so a later pass over them knows it too.
        self.unread_uids: set[str] = set() if unread_uids is None else unread_uids
        self.stopping = False
        self.folder_uid: str | None = None
        #: Sent folder uid: an all-folder row from it is stored as folder 'sent' (issue #251).
        self.sent_uid: str | None = None
        self.large_download_budget_s = large_download_budget_s
        self.inbox_wait_s = inbox_wait_s

    #: Seconds one urllib download may take in total; None keeps no limit.
    large_download_budget_s: float | None = None
    #: time.monotonic() at which any urllib download ends, whatever its own budget; None = none.
    download_deadline: float | None = None

    # ------------------------------------------------------------ setup

    def resolve_inbox_folder_uid(
        self, *, timeout_s: float | None = None, poll_interval_s: float = 3.0,
    ) -> str:
        """Determine the inbox's folderUid from any mail row's onclick.

        The SPA renders the mail list tens of seconds after login on slow
        days (2026-07-20: one-shot probes failed repeatedly), so poll until
        the deadline (``timeout_s``, else ``inbox_wait_s``) like the send path does.
        """
        if timeout_s is None:
            timeout_s = self.inbox_wait_s
        # Try navigating via sidebar text link - any failure is OK as long as
        # mail rows become visible.
        for text in ("받은메일함", "Inbox", "INBOX"):
            try:
                self.browser.find_click("text", text, exact=False)
                self.browser.wait_ms(1500)
                break
            except BrowserError:
                continue

        # Extract folderUid from any .mail-metadata anchor
        js = r"""
        (() => {
          const a = document.querySelector('a.mail-metadata[onclick*="folderUid"]');
          if (!a) return null;
          const m = (a.getAttribute('onclick')||'').match(/folderUid:'(\d+)'/);
          return m ? m[1] : null;
        })()
        """
        deadline = time.monotonic() + timeout_s
        attempts = 0
        while True:
            attempts += 1
            raw = self.browser.eval_js(js).strip()
            if raw.startswith('"') and raw.endswith('"'):
                raw = json.loads(raw)
            if raw not in (None, "null", ""):
                self.folder_uid = str(raw)
                log.info("inbox folderUid resolved: %s (attempt %d)",
                         self.folder_uid, attempts)
                return self.folder_uid
            if time.monotonic() >= deadline:
                found = self._resolve_without_rows(poll_interval_s)
                if found:
                    self.folder_uid = found[0]
                    log.warning("inbox folderUid %s resolved by %s "
                                "(list rows never rendered after %d attempt(s))",
                                found[0], found[1], attempts)
                    return found[0]
                raise RuntimeError(
                    "could not resolve inbox folderUid from DOM after "
                    f"{attempts} attempt(s)")
            self.browser.wait_ms(int(poll_interval_s * 1000))

    def _resolve_without_rows(self, poll_interval_s: float) -> tuple[str, str] | None:
        """Recovery when the mail list never renders (2026-10-06: rows stayed
        at 0 while the sidebar and its folder data were present): reload, then
        a label-anchored uid only if the list API confirms it is that folder."""
        return recover_inbox_uid(self.browser, self._list_api_confirms,
                                 poll_s=poll_interval_s)

    def _list_api_confirms(self, uid: str) -> bool:
        try:
            return bool(self.folder_info(uid))
        except Exception as error:
            log.warning("list_async check for folderUid %s failed: %s", uid, str(error)[:150])
            return False

    # ------------------------------------------------------ list API

    def fetch_list_page(self, page: int) -> dict:
        """Call POST /mail/list_async.json for one page of the inbox.

        Returns the parsed JSON response.
        """
        assert self.folder_uid, "call resolve_inbox_folder_uid() first"
        if self.all_folders:
            return {
                "result": True,
                "contents": _fetch_all_folder_page(self.browser, self.folder_uid, page),
            }
        start = (page - 1) * PAGE_SIZE
        form_params = {
            "tenant": "",
            "value": "0",
            "longValue": "0",
            "listCountPerPage": str(PAGE_SIZE),
            "currentPage": str(page),
            "sortField": "timeMillis",
            "sortDir": "DESC",
            "folderUid": self.folder_uid,
            "allFolder": "false",
            "includeContent": "false",
            "page": str(page),
            "start": str(start),
            "limit": str(PAGE_SIZE),
            "sort": "timeMillis",
            "dir": "DESC",
        }
        # URL-encoded form body, UTF-8 safe
        body = urlencode(form_params)

        js = (
            "(async () => {"
            f"  const r = await fetch({json.dumps(LIST_ENDPOINT)}, {{"
            "     method:'POST',"
            "     credentials:'include',"
            "     headers:{'Content-Type':'application/x-www-form-urlencoded'},"
            f"    body:{json.dumps(body)}"
            "  });"
            "   if (!r.ok) throw new Error('HTTP ' + r.status);"
            "   return await r.text();"
            "})()"
        )
        raw = self.browser.eval_js(js).strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = json.loads(raw)
        return json.loads(raw)

    def list_inbox(
        self, max_pages: int = 500, *, known: frozenset[str] = frozenset(),
    ) -> list[MailRef]:
        """Iterate /mail/list_async.json until empty/exhausted; return all MailRefs.

        The list is newest-first, so with `known` (already-saved uids) the walk
        stops at the first page made only of known mails (2026-10-06: a
        9366-mail inbox at ~2.3s/page outlived the 900s wrapper timeout).
        """
        assert self.folder_uid
        refs: list[MailRef] = []
        seen: set[str] = set()

        for page in range(1, max_pages + 1):
            try:
                data = self.fetch_list_page(page)
            except Exception as e:
                log.warning("list_async page %d failed: %s", page, e)
                break

            if not data.get("result"):
                log.warning("list_async returned result=false on page %d", page)
                break

            contents = data.get("contents") or []
            if not contents:
                log.info("no more mails after page %d", page - 1)
                break

            page_new = 0
            for item in contents:
                uid = str(item.get("mailUid") or "")
                if not uid or uid in seen:
                    continue
                seen.add(uid)
                refs.append(self._ref(uid, item))
                page_new += 1

            total = data.get("folder", {}).get("newMsgNum")
            log.info("list page %d: %d items (%d new; running total %d; unread badge %s)",
                     page, len(contents), page_new, len(refs), total)

            if page_new == 0:
                # Duplicates only means we've looped
                break
            if known and all(str(item.get("mailUid") or "") in known for item in contents):
                log.info("page %d holds only already-saved mails; stopping the walk", page)
                break
            if len(contents) < PAGE_SIZE:
                # Short page = last page
                log.info("last page reached (page %d, %d < %d)",
                         page, len(contents), PAGE_SIZE)
                break

        return refs

    def _ref(self, uid: str, item: dict) -> MailRef:
        # NOTE: isSeen is 0 for unread, 1 for read. Must use `!= None`
        # pattern, NOT `or 1` (which would treat 0 as "no value").
        is_seen_val = item.get("isSeen")
        is_seen = int(is_seen_val) if is_seen_val is not None else 1
        if is_seen == 0:
            self.unread_uids.add(uid)
        is_flag_val = item.get("isFlagged")
        is_flag = int(is_flag_val) if is_flag_val is not None else 0
        return MailRef(
            uid=uid,
            folder_uid=str(item.get("folderUid") or self.folder_uid),
            subject=str(item.get("subject") or ""),
            sender=str(item.get("adrFrom") or ""),
            to=str(item.get("adrTo") or ""),
            date=parse_millis(item.get("timeMillis")),
            size=int(item.get("msgSize") or 0),
            unread=(is_seen == 0),
            flagged=(is_flag != 0),
            attach_count=int(item.get("attachCount") or 0),
        )

    def list_recent_folder(
        self, folder_uid: str, since_millis: int, *, max_pages: int = USER_FOLDER_MAX_PAGES,
    ) -> tuple[list[MailRef], bool]:
        """Rows of one folder received at or after ``since_millis``, newest first.

        The folder's own list is sorted by time, so the walk ends at the first older row.
        It reads that folder only: the all-folder list is mostly inbox rows, so 25 pages of it
        never reached older user-folder mail (2026-11-16 live run). Returns the refs and
        whether ``max_pages`` cut the walk before the cutoff."""
        saved = (self.folder_uid, self.all_folders)
        self.folder_uid, self.all_folders = folder_uid, False
        refs: list[MailRef] = []
        seen: set[str] = set()
        try:
            for page in range(1, max_pages + 1):
                data = self.fetch_list_page(page)
                contents = (data.get("contents") or []) if data.get("result") else []
                for item in contents:
                    uid = str(item.get("mailUid") or "")
                    if int(item.get("timeMillis") or 0) < since_millis:
                        return refs, False
                    if uid and uid not in seen:
                        seen.add(uid)
                        refs.append(self._ref(uid, item))
                if len(contents) < PAGE_SIZE:
                    return refs, False
            return refs, True
        finally:
            self.folder_uid, self.all_folders = saved

    def list_whole_folder(self, folder_uid: str, *, max_pages: int = 25) -> tuple[list[MailRef], bool]:
        """Every row of one small folder (the drafts box), newest first, and whether the list is complete.

        Complete means every page answered ``result: true`` and the walk ended on a short page before
        ``max_pages``. A refused page or the cap makes it incomplete, so the caller removes nothing for absence."""
        saved = (self.folder_uid, self.all_folders)
        self.folder_uid, self.all_folders = folder_uid, False
        refs: list[MailRef] = []
        seen: set[str] = set()
        try:
            for page in range(1, max_pages + 1):
                data = self.fetch_list_page(page)
                if data.get("result") is not True:
                    return refs, False
                contents = data.get("contents") or []
                for item in contents:
                    uid = str(item.get("mailUid") or "")
                    if uid and uid not in seen:
                        seen.add(uid)
                        refs.append(self._ref(uid, item))
                if len(contents) < PAGE_SIZE:
                    return refs, True
            return refs, False
        finally:
            self.folder_uid, self.all_folders = saved

    def folder_info(self, uid: str) -> dict:
        """The list API's ``folder`` object for one folder (its name, when the server gives one)."""
        saved = (self.folder_uid, self.all_folders)
        self.folder_uid, self.all_folders = uid, False
        try:
            data = self.fetch_list_page(1)
        finally:
            self.folder_uid, self.all_folders = saved
        folder = data.get("folder") if data.get("result") else None
        return folder if isinstance(folder, dict) and str(folder.get("folderUid")) == uid else {}

    # ---------------------------------------------------- mail detail

    def fetch_mail_html(
        self, uid: str, folder_uid: str,
        *, attempts: int = MAX_MAIL_FETCH_ATTEMPTS,
    ) -> str:
        """Fetch /mail/view_async HTML for a single mail. Retries on transient errors."""
        last_err: Exception | None = None
        for attempt in range(1, attempts + 1):
            cache_bust = int(time.time() * 1000)
            url = f"{VIEW_ENDPOINT}?mailUid={uid}&folderUid={folder_uid}&_dc={cache_bust}"
            js = (
                "(async () => {"
                f"  const r = await fetch({json.dumps(url)}, {{credentials:'include'}});"
                "   if (!r.ok) throw new Error('HTTP ' + r.status);"
                "   return await r.text();"
                "})()"
            )
            try:
                raw = self.browser.eval_js(js).strip()
                if raw.startswith('"') and raw.endswith('"'):
                    raw = json.loads(raw)
                return raw
            except BrowserError as e:
                last_err = e
                if attempt < attempts:
                    log.info("view_async fetch attempt %d/%d failed for uid=%s: %s; retrying",
                             attempt, attempts, uid, str(e)[:120])
                    time.sleep(MAIL_FETCH_RETRY_DELAY_S * attempt)
                else:
                    log.warning("view_async fetch uid=%s exhausted %d attempts",
                                uid, attempts)
        assert last_err is not None
        raise last_err

    def _restore_unread(self, ref: MailRef) -> None:
        # MailOn's single-row toggle sends scalar IDs even though the keys are plural.
        body = urlencode({"mailUids": ref.uid, "folderUids": ref.folder_uid,
                          "seen": "0", "folderUid": ref.folder_uid})
        js = (
            "(async () => {"
            "  const r = await fetch('/mail/manage/seen.json', {"
            "    method:'POST', credentials:'include',"
            "    headers:{'Content-Type':'application/x-www-form-urlencoded'},"
            f"   body:{json.dumps(body)}"
            "  });"
            "  if (!r.ok) throw new Error('HTTP ' + r.status);"
            "  return await r.text();"
            "})()"
        )
        try:
            data = _unwrap_eval(self.browser.eval_js(js))
        except (BrowserError, OSError, ValueError) as error:
            # Neither the response nor a browser exception is safe to log.
            log.warning("could not restore unread flag (%s)", type(error).__name__)
            return
        changed = data.get("resultMail") if isinstance(data, dict) and data.get("result") is True else None
        if not isinstance(changed, list) or ref.uid not in map(str, changed):
            log.warning("webmail did not confirm the unread flag restoration")

    @contextmanager
    def collecting(
        self, ref: MailRef, state_db: StateDB | None, *, label: str = "",
    ) -> Generator[Mail | None, None, None]:
        """Keep the caller's Markdown and database writes inside the restoration window.

        A stopped run sends no restore: the wrapper kills the process soon after, and the run's
        record and the browser's close come first."""
        try:
            try:
                mail = self.read_mail(ref, state_db=state_db)
            except Exception as error:  # skip a failed read, not a failed write
                log.error("%sfailed uid=%s (%s: %s)", label, ref.uid, type(error).__name__, failure_reason(error))
                mail = None
            yield mail
        except SyncStop:
            self.stopping = True
            raise
        finally:
            if self.keep_unread and ref.unread and not self.stopping:
                self._restore_unread(ref)

    def read_mail(self, ref: MailRef, state_db: StateDB | None = None) -> Mail:
        """Fetch view_async HTML and parse it into a Mail object.

        If `state_db` is provided:
          - Attachments already downloaded (status='ok') are SKIPPED
          - Attachment outcomes are recorded (ok or fail + error_msg)
        """
        html = self.fetch_mail_html(ref.uid, ref.folder_uid)
        parsed = parse_view_async_html(html)

        # Prefer parsed fields; fall back to list-API fields
        subject = parsed["subject"] or ref.subject
        sender = parsed["from"] or ref.sender
        date = parsed["date"] or ref.date

        folder = self.folder_label
        if self.all_folders:
            folder = ("inbox" if ref.folder_uid == self.folder_uid
                      else "sent" if self.sent_uid and ref.folder_uid == self.sent_uid
                      else f"folder:{ref.folder_uid}")
        mail = Mail(
            uid=ref.uid,
            folder=folder,
            subject=subject.strip(),
            sender=sender.strip(),
            to=(parsed["to"] or ref.to).strip(),
            cc=parsed["cc"].strip(),
            bcc=parsed["bcc"].strip(),
            date=date,
            body_text=parsed["body_text"],
            body_html=parsed["body_html"],
        )

        for att in parsed["attachments"]:
            filename = att["filename"]
            href = att["href"]
            declared_size = att.get("declared_size")
            full_url = urljoin(MAILON_ORIGIN, href)

            # Skip already-downloaded attachments (duplicate prevention)
            if state_db is not None and state_db.has_attachment_ok(
                ref.uid, filename
            ):
                # Reattach to Mail from known local path
                target = (
                    self.attachments_dir / str(ref.uid)
                    / self._sanitize_filename(filename)
                )
                if target.exists():
                    mail.attachments.append(Attachment(
                        filename=filename, local_path=target,
                        size=target.stat().st_size,
                    ))
                    log.debug("attachment already saved uid=%s %s",
                              ref.uid, filename)
                    continue

            if state_db is not None and not retry_due(
                    state_db.attachment_record(ref.uid, filename)):
                log.info("attachment waits for its retry time: uid=%s %s", ref.uid, filename)
                continue

            try:
                saved = self.reuse_saved_large_link(
                    state_db, ref.uid, filename, full_url,
                ) or self._download_attachment(
                    ref.uid, filename, full_url, declared_size=declared_size,
                )
                mail.attachments.append(saved)
                if state_db is not None:
                    state_db.record_attachment(
                        ref.uid, filename=filename, href=full_url,
                        status="ok", size_bytes=saved.size,
                        local_path=str(saved.local_path),
                    )
            except Exception as e:
                err_msg = str(e)[:500]
                log.warning("attachment failed uid=%s name=%r: %s",
                            ref.uid, filename, err_msg)
                if state_db is not None:
                    state_db.record_attachment(
                        ref.uid, filename=filename, href=full_url,
                        status="fail", size_bytes=declared_size,
                        error_msg=err_msg,
                    )

        return mail

    # ---------------------------------------------------- attachments

    @staticmethod
    def _sanitize_filename(name: str) -> str:
        """Return a filesystem-safe version of an attachment filename."""
        safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip()
        return safe or "attachment.bin"

    def reuse_saved_large_link(
        self, state_db: StateDB | None, uid: str, filename: str, href: str,
    ) -> Attachment | None:
        """Copy a large-file link another mail already saved instead of downloading it again.

        A reply quotes the original mail's large-file box, so every copy of the thread carries the
        same link to the same file. 2026-12-16: the original's 32 MB copy was saved at 07:51 KST,
        and the reply fetched the same link from the link server at about 10 KB/s that afternoon;
        the sync (90 s), its retry (369 s) and five archive recoveries were all cut off.
        """
        if state_db is None or not is_large_file_link(href):
            return None
        target = self.attachments_dir / str(uid) / self._sanitize_filename(filename)
        for local in state_db.saved_paths_for_href(href, exclude_uid=uid):
            source = Path(local)
            tmp_path = target.with_name(f"{target.name}.{uuid.uuid4().hex[:12]}.part")
            try:
                if not source.is_file() or not source.stat().st_size or _is_html_page(source):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, tmp_path)
                size = tmp_path.stat().st_size
                tmp_path.replace(target)
            except OSError as e:
                tmp_path.unlink(missing_ok=True)
                log.warning("could not copy the saved large-file link for uid=%s %s: %s",
                            uid, filename, e)
                continue
            log.info("large-file link already saved for another mail; copied: uid=%s %s "
                     "(%d bytes)", uid, filename, size)
            return Attachment(filename=filename, local_path=target, size=size)
        return None

    def _download_attachment(
        self, uid: str, filename: str, href: str,
        *, declared_size: int | None = None,
    ) -> Attachment:
        """Save attachment using size-appropriate strategy.

        - declared_size <= SMALL_ATTACHMENT_MAX_BYTES (or unknown): in-browser
          fetch + base64 → Python decodes. Fast, simple. ~30MB memory ceiling.
          If that eval times out, the same file is streamed via urllib with cookies.
        - declared_size >  SMALL_ATTACHMENT_MAX_BYTES: extract cookies from the
          agent-browser session, stream via Python urllib to disk. No memory
          limit. Handles 1GB+ files.
        """
        target_dir = self.attachments_dir / str(uid)
        target_dir.mkdir(parents=True, exist_ok=True)
        safe_name = self._sanitize_filename(filename)
        target = target_dir / safe_name

        if is_large_file_link(href):
            log.info("large-file link; downloading directly: uid=%s %s", uid, filename)
            self._download_large_via_urllib(href, target, cookies=False)
        elif declared_size is not None and declared_size > SMALL_ATTACHMENT_MAX_BYTES:
            log.info("large attachment (%d bytes > %d); streaming via urllib: uid=%s %s",
                     declared_size, SMALL_ATTACHMENT_MAX_BYTES, uid, filename)
            self._download_large_via_urllib(href, target)
        else:
            try:
                self._download_small_via_browser(href, target)
            except BrowserError as e:
                # agent-browser ends every eval at a fixed 30 s CDP limit; the webmail sent one
                # 456 KiB xlsx at about 19 KB/s (2026-11-16), so a slow file is streamed instead.
                if "timed out" not in str(e) or not is_webmail_link(href):
                    raise
                log.info("in-page fetch timed out (%s); streaming via urllib: uid=%s %s",
                         str(e)[-120:], uid, filename)
                self._download_large_via_urllib(href, target)

        size = target.stat().st_size
        log.info("saved attachment uid=%s %s (%d bytes)",
                 uid, target.name, size)
        return Attachment(filename=filename, local_path=target, size=size)

    def _download_small_via_browser(self, href: str, target: Path) -> None:
        """In-browser fetch + base64 (small files only)."""
        js = (
            "(async () => { "
            "const r = await fetch(" + json.dumps(href) + ", "
                     "{credentials:'include'}); "
            "if (!r.ok) throw new Error('HTTP ' + r.status); "
            "const buf = await r.arrayBuffer(); "
            "const b = new Uint8Array(buf); "
            "const CHUNK = 8192; "
            "let s = ''; "
            "for (let i=0; i<b.length; i+=CHUNK) "
            "  s += String.fromCharCode.apply(null, b.subarray(i, i+CHUNK)); "
            "return btoa(s); "
            "})()"
        )
        raw = self.browser.eval_js(js).strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = json.loads(raw)
        target.write_bytes(base64.b64decode(raw))

    def _download_large_via_urllib(self, href: str, target: Path, *, cookies: bool = True) -> None:
        """Stream a download via Python urllib, with the webmail session cookies unless told not to."""
        cookie_header = self._get_cookie_header_from_browser() if cookies else ""
        # User-Agent from browser matters less, but we mimic Chrome for safety
        req = urllib.request.Request(
            href,
            headers={
                **({"Cookie": cookie_header} if cookie_header else {}),
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "*/*",
                "Referer": MAILON_ORIGIN + "/mail",
            },
        )

        # urllib.request.urlopen streams the response; copy to disk in chunks
        # One partial file per download: the sync tick and the archive recovery can fetch the same
        # attachment at once, and one giving up must not delete or overwrite the other's bytes.
        tmp_path = target.with_name(f"{target.name}.{uuid.uuid4().hex[:12]}.part")
        budget = self.large_download_budget_s
        if self.download_deadline is not None:
            left = max(1.0, self.download_deadline - time.monotonic())
            budget = left if budget is None else min(budget, left)
        deadline = None if budget is None else time.monotonic() + budget
        read_timeout = 300 if budget is None else min(300, BUDGETED_READ_TIMEOUT_S, budget)
        try:
            opener = urllib.request.build_opener(_WebmailOnlyCookieRedirect)
            with opener.open(req, timeout=read_timeout) as resp:
                if not cookies and resp.headers.get_content_type() == "text/html":
                    raise RuntimeError(EXPIRED_LARGE_LINK_ERROR)
                with tmp_path.open("wb") as f:
                    # read1 returns after one socket read, so the budget is checked often.
                    read = resp.read if deadline is None else resp.read1
                    while True:
                        chunk = read(URLLIB_CHUNK_SIZE)
                        if not chunk:
                            break
                        f.write(chunk)
                        if deadline is not None and time.monotonic() > deadline:
                            raise TimeoutError(
                                f"large download still unfinished after {budget:.0f}s "
                                f"({f.tell()} bytes); left for a later retry")
                    # read1 ends quietly when the server closes early; a cut file is not saved.
                    expected = resp.headers.get("Content-Length")
                    if expected and expected.isdigit() and f.tell() != int(expected):
                        raise RuntimeError(
                            f"download ended at {f.tell()} of {expected} bytes")
            tmp_path.replace(target)
        except BaseException as e:
            tmp_path.unlink(missing_ok=True)
            if isinstance(e, TimeoutError):
                raise RuntimeError(str(e)) from e
            if isinstance(e, (urllib.error.URLError, http.client.HTTPException)):
                raise RuntimeError(f"urllib download failed: {e}") from e
            raise

    def _get_cookie_header_from_browser(self) -> str:
        """Export cookies from the agent-browser session and format as
        a Cookie header for urllib requests to mailon.kr.

        agent-browser's `state save <path>` writes JSON with a `cookies` array.
        We filter to cookies whose domain matches mailon.kr.
        """
        import tempfile
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".state.json", delete=False, encoding="utf-8"
        ) as tf:
            state_path = Path(tf.name)
        try:
            self.browser.save_state(state_path)
            data = json.loads(state_path.read_text(encoding="utf-8"))
        finally:
            try:
                state_path.unlink()
            except OSError:
                pass

        cookies = data.get("cookies") or []
        pairs: list[str] = []
        for c in cookies:
            name = c.get("name")
            value = c.get("value")
            domain = (c.get("domain") or "").lstrip(".")
            if not name or value is None:
                continue
            # Match mailon.kr cookies (include subdomains)
            if domain and "mailon.kr" not in domain:
                continue
            pairs.append(f"{name}={value}")
        if not pairs:
            raise RuntimeError("no mailon.kr cookies found in browser state")
        return "; ".join(pairs)

    # ---------------------------------------------------- iteration

    def iter_new_mails(
        self, skip_uids: set[str], *, limit: int = 0,
        state_db: StateDB | None = None, full_scan: bool = False,
    ) -> Generator[Mail, None, None]:
        """Yield Mail records for every inbox message not in `skip_uids`.

        Duplicate prevention:
          - skip_uids: messages already fully saved (body + Markdown)
          - state_db: per-attachment tracking for partial-failure retry
        """
        refs = self.list_inbox(known=frozenset() if full_scan else frozenset(skip_uids))
        log.info("total inbox: %d mails (skipping %d already-saved)",
                 len(refs), len(skip_uids))
        new_refs = [r for r in refs if r.uid not in skip_uids]
        log.info("new mails to fetch: %d", len(new_refs))

        count = 0
        for ref in new_refs:
            if limit and count >= limit:
                log.info("reached limit=%d; stopping", limit)
                break
            with self.collecting(ref, state_db) as mail:
                if mail is not None:
                    yield mail
                    count += 1

    def retry_failed_attachments(
        self, state_db: StateDB, *, max_attempts: int = 5, deadline: float | None = None,
    ) -> tuple[int, int]:
        """Retry attachments previously marked 'fail'. Returns (succeeded, still_failing).

        With ``deadline`` (a time.monotonic() value) each file may stream for up to
        RETRY_LARGE_DOWNLOAD_BUDGET_S but never past the deadline, and the files left when less
        than RETRY_MIN_START_S remains are not tried this run (no attempt is recorded).
        """
        copied = self.copy_saved_large_links(state_db, deadline=deadline)
        failed = [
            rec for rec in state_db.all_failed_attachments(max_attempts=EXTERNAL_MAX_ATTEMPTS)
            if (rec["attempts"] < max_attempts or is_large_file_link(rec["href"]))
            and retry_due(rec)
        ]
        if not failed:
            return (copied, 0)
        log.info("retrying %d previously-failed attachment(s)", len(failed))

        succeeded = copied
        still_failing = 0
        saved_budget = (self.large_download_budget_s, self.download_deadline)
        try:
            for index, rec in enumerate(failed):
                if deadline is not None:
                    left = deadline - time.monotonic()
                    if left < RETRY_MIN_START_S:
                        log.info("retry phase has %.0fs left; %d attachment(s) wait for the "
                                 "next run", max(0.0, left), len(failed) - index)
                        break
                    self.large_download_budget_s = RETRY_LARGE_DOWNLOAD_BUDGET_S
                    self.download_deadline = deadline
                ok = self._retry_one(state_db, rec)
                succeeded += ok
                still_failing += not ok
        finally:
            self.large_download_budget_s, self.download_deadline = saved_budget
        return (succeeded, still_failing)

    def copy_saved_large_links(self, state_db: StateDB, *, deadline: float | None = None) -> int:
        """Copy every failed large-file link another mail saved, past the retry cap and backoff.

        The copy reads a local file and never asks the link server, so the cap that keeps a slow
        server from being fetched again does not apply to it. 2026-12-16: ten mails' rows had
        spent their 10 tries before the copy existed and stayed failed while the saved file sat
        on disk. A row without a usable saved copy is left untouched (no attempt recorded), and so
        are the rows left once ``deadline`` (a time.monotonic() value) has passed.
        """
        copied = 0
        for rec in state_db.failed_attachments_with_saved_copy():
            if deadline is not None and time.monotonic() >= deadline:
                break
            uid, filename, href = rec["uid"], rec["filename"], rec["href"]
            saved = self.reuse_saved_large_link(state_db, uid, filename, href)
            if saved is None:
                continue
            state_db.record_attachment(
                uid, filename=filename, href=href, status="ok",
                size_bytes=saved.size, local_path=str(saved.local_path),
            )
            copied += 1
        return copied

    def _retry_one(self, state_db: StateDB, rec: dict) -> bool:
        """Download one failed attachment again and record the outcome; True when saved."""
        uid = rec["uid"]
        filename = rec["filename"]
        href = rec["href"]
        declared_size = rec.get("size_bytes")
        try:
            full_url = urljoin(MAILON_ORIGIN, href) if href else href
            saved = self.reuse_saved_large_link(
                state_db, uid, filename, full_url,
            ) or self._download_attachment(
                uid, filename, full_url, declared_size=declared_size,
            )
            state_db.record_attachment(
                uid, filename=filename, href=full_url,
                status="ok", size_bytes=saved.size,
                local_path=str(saved.local_path),
            )
            log.info("retry OK: uid=%s %s", uid, filename)
            return True
        except Exception as e:
            state_db.record_attachment(
                uid, filename=filename, href=href,
                status="fail", size_bytes=declared_size,
                error_msg=str(e)[:500],
            )
            log.warning("retry STILL FAILED: uid=%s %s: %s",
                        uid, filename, str(e)[:200])
            return False

    # --------------------------------------------------------- probe

    def probe_and_dump(self, out_dir: Path) -> Path:
        """Dump current page AX + HTML for offline analysis."""
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        ax_path = out_dir / f"probe-{ts}-ax.txt"
        html_path = out_dir / f"probe-{ts}.html"
        url_path = out_dir / f"probe-{ts}-url.txt"

        ax_path.write_text(self.browser.snapshot(True), encoding="utf-8")
        raw = self.browser.eval_js("document.documentElement.outerHTML").strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = json.loads(raw)
        html_path.write_text(raw, encoding="utf-8")
        url_path.write_text(self.browser.current_url(), encoding="utf-8")
        log.info("probe dumped: %s", ax_path.name)
        return ax_path

    # ----------------------------------------- backward-compat alias

    def goto_inbox(self) -> None:
        """Alias for resolve_inbox_folder_uid() for backward compat."""
        self.resolve_inbox_folder_uid()
