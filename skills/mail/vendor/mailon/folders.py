"""Folder-uid resolution for non-inbox folders (보낸메일함 sync).

Resolve Sent by its language-independent system type in the page's mailbox
tree first. If the tree is unavailable, keep the two older strategies:

  a. cross-frame DOM harvest — scan the main document AND every same-origin
     iframe contentDocument for the folder name, then take the folderUid
     digits nearest to that text.

  b. allFolder inference (Sent only) — POST /mail/list_async.json with
     allFolder=true returns rows across ALL folders (proven by the send
     verification pipeline); rows authored by the account owner and addressed
     to someone else live in 보낸메일함, so the dominant non-inbox folderUid
     among them is the Sent folder. 내게쓴메일함 rows (self→self) are excluded.

All strategies failing returns None — callers fail open (sync continues
with the folders it can reach).
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Callable, Protocol
from urllib.parse import urlencode

log = logging.getLogger(__name__)

LIST_ENDPOINT = "/mail/list_async.json"
PAGE_SIZE = 20
_MAX_INFERENCE_PAGES = 3
_MIN_HITS = 2
# 2026-10-12 live probe: after a reload rows came back in 1.1-10.7 s (15 of 15),
# so two reloads with a 30 s wait each bound the extra time near one minute.
RELOAD_ATTEMPTS = 2
RELOAD_WAIT_S = 30.0

ROW_HARVEST_JS = r"""
(() => {
  const a = document.querySelector('a.mail-metadata[onclick*="folderUid"]');
  if (!a) return null;
  const m = (a.getAttribute('onclick')||'').match(/folderUid:'(\d+)'/);
  return m ? m[1] : null;
})()
"""

_RELOAD_JS = "setTimeout(() => location.reload(), 50); 'reload-scheduled'"

# 2026-10-13: the mail page builds itself (_page.init: tab panel, mail list) from
# callbacks queued with cr.onLoad, which its own window 'load' handler
# (cr.ev.processOnLoad) drains. In slow windows 'load' never fires: readyState stays
# 'interactive' for minutes, after a reload too, so the list stays empty and compose
# throws "tabPanel._getMenuById is not a function". Measured live the same day:
# running that handler ourselves built the page within 3 s (20 rows, compose opened).
# The handler empties its queue, so a late real 'load' finds nothing left to run.
BOOT_WAIT_S = 15.0
_BOOT_STATE_JS = r"""
JSON.stringify({ready: document.readyState,
  init: !!(window._page && _page.config && _page.config.init),
  runner: !!(window.cr && cr.ev && typeof cr.ev.processOnLoad === 'function')})
"""
_RUN_ONLOAD_JS = "cr.ev.processOnLoad(); 'onload-ran'"
# 2026-12-01: on a slower webmail the document was still parsing right after login
# (readyState 'loading', no load handler yet) when BOOT_WAIT_S ran out, so boot gave up
# and every name lookup failed with exit 2 after a good login. Sync never saw it: it
# reaches this step only after two minutes of waiting for list rows. Measured live the
# same day: 'interactive' with the handler after 30 s, and running it opened compose.
# A still-parsing page gets this much more time, bounded so the read gate's 150 s for
# a whole lookup (login included) still holds.
LOADING_GRACE_S = 45.0


class FolderBrowser(Protocol):
    def eval_js(self, script: str) -> str: ...
    def wait_ms(self, milliseconds: int) -> None: ...


def _unwrap(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = json.loads(raw)
    return raw


_FRAME_HARVEST_TEMPLATE = r"""
(() => {
  const NAME = __NAME__;
  const RX = /folderUid[^0-9]{0,8}(\d{3,})/g;
  const docs = [document];
  for (const f of document.querySelectorAll('iframe')) {
    try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) {}
  }
  for (const doc of docs) {
    let nodes = [];
    try { nodes = Array.from(doc.querySelectorAll('a,li,span,div')); } catch (e) { continue; }
    for (const el of nodes) {
      const t = (el.textContent || '').trim();
      if (!(t === NAME || (t.startsWith(NAME) && t.length <= 30))) continue;
      let cur = el;
      for (let depth = 0; cur && depth < 5; depth++) {
        const html = cur.outerHTML || '';
        const anchor = html.indexOf(NAME);
        let best = null, bestDist = Infinity, m;
        RX.lastIndex = 0;
        while ((m = RX.exec(html)) !== null) {
          const d = anchor >= 0 ? Math.abs(m.index - anchor) : m.index;
          if (d < bestDist) { bestDist = d; best = m[1]; }
        }
        if (best) return best;
        cur = cur.parentElement;
      }
    }
  }
  return null;
})()
"""


def _harvest_from_frames(browser: FolderBrowser, folder_name: str) -> str | None:
    script = _FRAME_HARVEST_TEMPLATE.replace("__NAME__", json.dumps(folder_name))
    try:
        uid = _unwrap(browser.eval_js(script))
    except Exception as error:  # harvest is best-effort; inference may still work
        log.warning("folder harvest failed for %s: %s", folder_name, str(error)[:150])
        return None
    if uid and uid != "null":
        return uid
    return None


def _row_uid(browser: FolderBrowser) -> str | None:
    try:
        uid = _unwrap(browser.eval_js(ROW_HARVEST_JS))
    except Exception:  # the page is mid-reload; the next poll asks again
        return None
    return uid if uid and uid != "null" else None


def _boot_state(browser: FolderBrowser) -> dict | None:
    try:
        state = json.loads(_unwrap(browser.eval_js(_BOOT_STATE_JS)))
    except Exception:  # unreadable page: nothing to decide on
        return None
    return state if isinstance(state, dict) else None


def finish_page_boot(
    browser: FolderBrowser, *, wait_s: float = BOOT_WAIT_S, poll_s: float = 1.0,
    loading_grace_s: float = LOADING_GRACE_S,
) -> str:
    """Make sure the mail page has built itself, and say how.

    ``booted`` when the page initialised on its own, ``onload-run`` when its load
    handler had to be run for it, ``not-booted`` when neither worked, ``unknown``
    when the page state cannot be read (the caller carries on as before)."""
    polls = max(1, int(wait_s // poll_s)) if poll_s > 0 else 1
    state = _boot_state(browser)
    if state is None:
        return "unknown"
    for _ in range(polls):
        if state.get("init"):
            return "booted"
        browser.wait_ms(int(poll_s * 1000))
        state = _boot_state(browser) or {}
    grace_polls = int(loading_grace_s // poll_s) if poll_s > 0 else 0
    for _ in range(grace_polls):
        if state.get("init") or state.get("ready") != "loading":
            break
        browser.wait_ms(int(poll_s * 1000))
        state = _boot_state(browser) or {}
    if state.get("init"):
        return "booted"
    if state.get("ready") != "interactive" or not state.get("runner"):
        log.warning("mail page did not build itself (state %s)", state)
        return "not-booted"
    log.warning("page 'load' never fired after %.0fs; running the page's load handler",
                wait_s)
    try:
        browser.eval_js(_RUN_ONLOAD_JS)
    except Exception as error:
        log.warning("page load handler failed: %s", str(error)[:150])
        return "not-booted"
    for _ in range(polls):
        browser.wait_ms(int(poll_s * 1000))
        if (_boot_state(browser) or {}).get("init"):
            return "onload-run"
    return "not-booted"


def recover_inbox_uid(
    browser: FolderBrowser,
    confirms: Callable[[str], bool],
    *,
    reloads: int = RELOAD_ATTEMPTS,
    wait_s: float = RELOAD_WAIT_S,
    poll_s: float = 3.0,
) -> tuple[str, str] | None:
    """Inbox folderUid and the path that found it, once the mail list did not
    render after login (2026-10-06 sync, 2026-10-12 send). Sync and send share
    this one recovery. First reload the page up to ``reloads`` times and read
    the uid from the rows (path ``reload-N``); only then take the sidebar label,
    whose uid counts once the caller's list API check confirms it (path
    ``sidebar``). None when neither works."""
    polls = max(1, int(wait_s // poll_s)) if poll_s > 0 else 1
    if finish_page_boot(browser) == "onload-run":
        uid = _row_uid(browser)
        if uid:
            log.warning("mail list rendered after the page load handler ran: "
                        "folderUid %s", uid)
            return uid, "onload"
    for attempt in range(1, reloads + 1):
        try:
            browser.eval_js(_RELOAD_JS)
        except Exception as error:
            log.warning("mail list reload %d/%d could not start: %s",
                        attempt, reloads, str(error)[:150])
            break
        browser.wait_ms(int(poll_s * 1000))
        finish_page_boot(browser)
        for _ in range(polls):
            browser.wait_ms(int(poll_s * 1000))
            uid = _row_uid(browser)
            if uid:
                log.warning("mail list rendered after reload %d/%d: folderUid %s",
                            attempt, reloads, uid)
                return uid, f"reload-{attempt}"
        log.warning("mail list still empty after reload %d/%d (%d poll(s))",
                    attempt, reloads, polls)
    for name in ("받은메일함", "Inbox"):
        uid = _harvest_from_frames(browser, name)
        if uid and confirms(uid):
            return uid, "sidebar"
    return None


def _fetch_all_folder_page(
    browser: FolderBrowser, inbox_uid: str, page: int,
) -> list[dict]:
    body = urlencode({
        "tenant": "", "value": "0", "longValue": "0",
        "listCountPerPage": str(PAGE_SIZE), "currentPage": str(page),
        "sortField": "timeMillis", "sortDir": "DESC",
        "folderUid": inbox_uid, "allFolder": "true",
        "includeContent": "false", "page": str(page),
        "start": str((page - 1) * PAGE_SIZE), "limit": str(PAGE_SIZE),
        "sort": "timeMillis", "dir": "DESC",
    })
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
    data = json.loads(_unwrap(browser.eval_js(js)))
    if not data.get("result"):
        return []
    return list(data.get("contents") or [])


def _sent_candidate(uid: str, inbox_uid: str) -> bool:
    return (uid.isascii() and uid.isdecimal() and bool(uid.lstrip("0"))
            and uid.lstrip("0") != inbox_uid.lstrip("0"))


def _infer_sent_uid(
    browser: FolderBrowser, *, inbox_uid: str, account_email: str,
) -> str | None:
    me = account_email.lower()
    counts: Counter[str] = Counter()
    sampled = 0
    for page in range(1, _MAX_INFERENCE_PAGES + 1):
        try:
            contents = _fetch_all_folder_page(browser, inbox_uid, page)
        except Exception as error:
            log.warning("allFolder inference fetch failed (page %d): %s",
                        page, str(error)[:150])
            break
        if not contents:
            break
        sampled += len(contents)
        for item in contents:
            folder_uid = str(item.get("folderUid") or "")
            adr_from = str(item.get("adrFrom") or "").lower()
            adr_to = str(item.get("adrTo") or "").lower()
            if not _sent_candidate(folder_uid, inbox_uid):
                continue
            if me not in adr_from or me in adr_to:
                continue  # not an outgoing-to-others row (excludes 내게쓴메일함)
            counts[folder_uid] += 1
        if len(contents) < PAGE_SIZE:
            break
    if not counts:
        log.warning("sent-folder inference found no candidate rows "
                    "(sampled=%d rows)", sampled)
        return None
    ranked = counts.most_common()
    top_uid, top_hits = ranked[0]
    if top_hits < _MIN_HITS or (len(ranked) > 1 and ranked[1][1] == top_hits):
        log.warning("sent-folder inference inconclusive: %s (sampled=%d)",
                    dict(counts), sampled)
        return None
    return top_uid


# --------------------------------------------------- user folders (issue #251)

#: Folder names (case-folded) never collected, even on a user folder: trash, spam, drafts, inbox, sent.
EXCLUDED_FOLDER_NAMES = frozenset({
    "휴지통", "스팸메일함", "스팸편지함", "스팸함", "스팸", "임시보관함", "임시보관", "임시저장함",
    "받은메일함", "보낸메일함", "trash", "deleted items", "spam", "junk", "junk e-mail",
    "drafts", "draft", "inbox", "sent", "sent items",
})
#: Folder-tree node kinds (2026-11-16 live tree). The list API's ``folder`` object carries
#: no name (``nameFolder`` is empty for every folder) and the sidebar markup carries no
#: folderUid, so names come from the page's own tree. Under the "my mailboxes" group a user
#: folder is ``actionType`` 20 with ``folderType`` 0; a tag is 20 with ``folderType`` 1, and
#: the system folders have their own types (inbox 1, sent 4, drafts 5, trash 7, spam 91, ...).
USER_FOLDER_ACTION_TYPE = 20
MAIL_FOLDER_TYPE = 0
SENT_ACTION_TYPE = 4
#: The drafts (임시보관함) system folder's ``actionType`` in the same tree.
DRAFTS_ACTION_TYPE = 5

_TREE_NODES_JS = r"""
(() => {
  const tree = window.mailboxTree;
  if (!tree || !tree.objNodes) return 'null';
  return JSON.stringify(Object.values(tree.objNodes).map(n => {
    const d = n.objNodeRawData || {};
    return {nodeId: d.nodeId ?? n.nodeId, text: d.text,
            actionType: d.actionType ?? n.objNodeData?.actionType, folderType: d.folderType};
  }));
})()
"""


def select_user_folders(browser: FolderBrowser, *, exclude_uids: set[str]) -> dict[str, str]:
    """folderUid -> name of every user folder in the page's folder tree.

    A folder is collected only when the tree marks it a user mail folder (not a system
    folder or a tag), its name is known and is not a trash/spam/drafts/inbox/sent name,
    and its uid is not one of ``exclude_uids``. An unreadable tree or a nameless folder
    collects nothing: it might be the trash (fail-closed)."""
    try:
        nodes = json.loads(_unwrap(browser.eval_js(_TREE_NODES_JS)))
    except Exception as error:
        log.warning("folder tree read failed: %s; no user folder collected", str(error)[:150])
        return {}
    if not isinstance(nodes, list):
        log.warning("folder tree not found on the mail page; no user folder collected")
        return {}
    chosen: dict[str, str] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        uid = str(node.get("nodeId") or "")
        if (node.get("actionType") != USER_FOLDER_ACTION_TYPE or node.get("folderType") != MAIL_FOLDER_TYPE
                or not uid.isdigit() or uid in exclude_uids):
            continue
        name = str(node.get("text") or "").strip()  # the node text carries no unread count
        if not name:
            log.warning("folder %s has no readable name; not collected", uid)
        elif name.casefold() in EXCLUDED_FOLDER_NAMES:
            log.info("folder %s (%s) is named like a system folder; not collected", uid, name)
        else:
            chosen[uid] = name
    return chosen


def select_drafts_folder(browser: FolderBrowser) -> str | None:
    """folderUid of the drafts system folder (2026-12-09, read-only collection), or None.

    Exactly one tree node must be the drafts system folder (``actionType`` 5, mail folder type, numeric
    uid); an unreadable tree, none or more than one collects nothing (fail-closed)."""
    try:
        nodes = json.loads(_unwrap(browser.eval_js(_TREE_NODES_JS)))
    except Exception as error:
        log.warning("folder tree read failed: %s; drafts not collected", str(error)[:150])
        return None
    found = [str(node.get("nodeId") or "") for node in nodes if isinstance(node, dict)
             and node.get("actionType") == DRAFTS_ACTION_TYPE and node.get("folderType") == MAIL_FOLDER_TYPE
             and str(node.get("nodeId") or "").isdigit()] if isinstance(nodes, list) else []
    if len(found) != 1:
        log.warning("drafts folder not found exactly once in the folder tree (%d); drafts not collected", len(found))
        return None
    return found[0]


def _sent_from_tree(browser: FolderBrowser) -> str | None:
    """A unique system Sent node, regardless of the sidebar language."""
    try:
        nodes = json.loads(_unwrap(browser.eval_js(_TREE_NODES_JS)))
    except (RuntimeError, OSError, ValueError):
        log.warning("could not read the folder tree for Sent")
        return None
    if not isinstance(nodes, list):
        return None
    found = [str(node.get("nodeId") or "") for node in nodes if isinstance(node, dict)
             and str(node.get("actionType")) == str(SENT_ACTION_TYPE)]
    return found[0] if len(found) == 1 else None


def resolve_folder_uid(
    browser: FolderBrowser,
    folder_name: str,
    *,
    inbox_uid: str,
    account_email: str,
) -> str | None:
    """Resolve a folder's uid; None = unresolvable (caller must fail open)."""
    sent = folder_name.startswith("보낸") or folder_name.casefold() == "sent"
    if sent:
        uid = _sent_from_tree(browser)
        if uid and _sent_candidate(uid, inbox_uid):
            log.info("folder %s resolved via mailbox tree: %s", folder_name, uid)
            return uid
    uid = _harvest_from_frames(browser, folder_name)
    if uid and (not sent or _sent_candidate(uid, inbox_uid)):
        log.info("folder %s resolved via frame harvest: %s", folder_name, uid)
        return uid
    if sent:
        uid = _infer_sent_uid(browser, inbox_uid=inbox_uid,
                              account_email=account_email)
        if uid:
            log.info("folder %s resolved via allFolder inference: %s",
                     folder_name, uid)
            return uid
    log.warning("folder %s unresolvable: harvest AND inference both failed — "
                "skipping this folder (fail-open)", folder_name)
    return None
