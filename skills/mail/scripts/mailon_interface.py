"""Cached, source-grounded mailon interface contract for the read-only wrapper."""

from __future__ import annotations

WRAPPER_VERSION = "mail-wrapper-v1"

# Cached from docs/guide/기관메일-인터페이스.md (W0-7a/b/c).
MAILON_INTERFACE = {
    "module": "mailon.main",
    "commands": ("totp", "login", "probe", "sync", "status", "send", "resolve"),
    "read_only_commands": ("status", "sync", "resolve"),
    "json_capable_commands": ("send", "resolve"),
    "exit_codes": {
        0: "ok",
        1: "config_error",
        2: "auth_or_browser_error",
        3: "sync_crash",
        10: "win_launcher_no_venv",
        11: "win_launcher_no_agent_browser",
    },
    "collection": {"page_size": 20, "max_pages": 500},
    "stdout_patterns": {
        "sync_ok": r"^OK: (?P<new>\d+) new mail\(s\)",
        "login_ok": r"^OK: (?P<url>\S+)",
        "status_saved": r"^Saved mails: (?P<count>\d+)$",
        "status_no_db": r"^No database yet\.",
        "status_last_run": (
            r"^Last run #(?P<run_id>\d+): status=(?P<status>\S+) "
            r"new=(?P<new>\d+) started=(?P<started>\S+)"
        ),
    },
    "send_json_keys": (
        "attachment_count", "attachment_manifest_sha256", "csrf_present",
        "network_post_count", "status", "verified",
    ),
    "resolve_json_keys": ("candidates", "post_count", "query", "status"),
    "send_error_json_keys": (
        "error_code", "message", "retryable", "stage", "status",
    ),
    "send_error_codes": (
        "attachment_invalid",
        "attachment_unsupported",
        "attachment_upload_failed",
        "auth_error",
        "confirmation_required",
        "external_service_error",
        "send_failed",
        "send_unverified",
        "validation_error",
    ),    "failure_signatures": {
        # Checked in this order, first match wins. agent-browser's own error for a page too busy
        # to answer comes first (2026-11-30 on): its fixed 30 s CDP limit on an eval, its 30 s
        # socket read giving up on an open, its 25 s action limit. mailon's FAIL line names no
        # exception class, so these read `unclassified` before (follow-up 2026-10-24), and a
        # timed-out `fill input[name="ipt-id"]` read as the login DOM signature. Each marker is
        # BrowserError's "stderr=" quote of the CLI's "✗ " error line, so page text quoted in
        # a LoginError can never pass for one.
        "cdp_timeout": "stderr=✗ CDP command timed out",
        "browser_daemon_busy": "stderr=✗ Failed to read: Resource temporarily unavailable",
        "operation_timeout": "stderr=✗ Operation timed out",
        # mailon's own limit on one agent-browser call (browser.py kills it and says so), and the
        # page's own script failing on an element it has not built yet (`Cannot read properties
        # of null`). Both are the page, never a credential: on 2026-12-14 the webmail was slow for
        # hours, logins with the same credentials worked between them, and each read
        # `unclassified` so two in a row opened a fault without the slow-site hour.
        "command_timeout": "agent-browser timed out after ",
        "page_script_error": "stderr=✗ Evaluation error",
        # login._wait_for_form gave up before anything was typed: a page too slow to show its
        # login fields, never a rejected credential (2026-12-13 node: the webmail stalled its
        # login page body for hours and this read `unclassified`). Ahead of login_error so a
        # FAIL line that does name LoginError still reads as the page. Only the opening words, so
        # a reworded parenthetical keeps matching: #325 changed it to "(fields, jQuery and its
        # ready handler)" and the 2026-12-15 node read `unclassified` again and opened a fault on
        # the second tick instead of waiting the slow-site hour.
        "login_form_not_ready": "login form (fields",
        "inbox_folder_uid_selector": "folderUid",
        "login_dom_ipt_id": "ipt-id",
        "timeout": "Timeout",
        "login_error": "LoginError",
        # login.py: the submitted form never left the login page. A rejected code or a locked
        # account looks the same (the page's own text follows in `snippet=`, stripped before
        # matching), so it stays undecided and a slow page earlier in the run never turns it into
        # one (classify_exit_two).
        "login_not_left": "login did not leave",
        "browser_error": "BrowserError",
        # folders.finish_page_boot gave up: the mail page never built itself after login.
        "page_not_booted": "mail page did not build itself",
        # main.SyncRetryDeadline: the one retry mailon takes only after a slow-page failure ran
        # out of its time (an exit 3 crash). The page again, never a credential.
        "retry_deadline": "sync retry deadline reached",
        # Last, so every named signature above (a rejected login above all) still wins: any other
        # error line agent-browser printed itself (BrowserError's "stderr=✗ " quote, page text in
        # `snippet=` stripped first). It is the browser tool failing, never the webmail judging the
        # credentials. 2026-12-18 04:42Z: opening the login page died in 40 s on "Navigation failed:
        # net::ERR_TIMED_OUT" before any field was typed, read `unclassified` and opened a fault on
        # the third tick of a slow spell - the fifth new last line after #322, #324, #332 and #340.
        "agent_browser_error": "stderr=✗ ",
    },
    # A run that met a slow page before it failed (2026-12-18). Whatever its last FAIL line says,
    # the webmail was slow in that run: mailon's own lines when it judged an attempt a slow-page
    # failure (main.cmd_sync, logged to stdout), and agent-browser's own timeout errors anywhere
    # in the run. Read on stdout and stderr together, page text (`snippet=`) stripped first.
    "slow_page_markers": (
        "failed on a slow page after ",
        ", no time left for a second one ",
        "stderr=✗ CDP command timed out",
        "stderr=✗ Failed to read: Resource temporarily unavailable",
        "stderr=✗ Operation timed out",
        "agent-browser timed out after ",
    ),
}

WRAPPER_EXIT = {
    "ok": 0,
    "config_error": 1,
    "auth_error": 2,
    # Same process exit code as auth_error on purpose: exit 2 is mailon's own
    # `auth_or_browser_error`, so callers keep switching on 2 while the JSON error_code
    # and the guidance say which half it was. See mailon_failure.classify_exit_two.
    "browser_error": 2,
    "auth_or_browser_error": 2,
    "read_path_error": 3,
    "usage_error": 4,
    "not_found": 5,
    "environment_error": 6,
    "timeout": 7,
}

REAUTH_GUIDANCE = (
    "기관메일 인증 실패(mailon exit 2 = auth_or_browser_error). 재인증 절차: "
    "① ~agent/.env.secrets의 MAILON_ID/MAILON_PW/MAILON_TOTP_SECRET 존재·길이 확인 "
    "② 잔여 브라우저를 원인으로 보지 말 것 — 2026-09-07 부터 실행마다 세션이 달라 "
    "다음 실행이 남은 브라우저를 물려받지 않는다(실제 원인은 동시 실행의 세션 공유였다) "
    "③ 수동 검증: cd ~/.hermes/mailon-runtime/current && set -a; . ~/.env.secrets; set +a; "
    ".venv/bin/python -m mailon.main login "
    "④ 반복 실패 시 자동 재시도 금지 — cha 에스컬레이션 및 mail-mode 재판정(W4-2 규칙)."
)
CONFIG_GUIDANCE = (
    "mailon 설정 오류(exit 1): ~agent/.env.secrets에 MAILON_ID/MAILON_PW/"
    "MAILON_TOTP_SECRET가 있는지, 래퍼가 그 파일을 읽을 수 있는지 확인."
)
SYNC_FALLBACK_NOTE = (
    "mailon sync 구조 실패(exit 3) — 로컬 state.db 읽기로 폴백함. "
    "W0-7a의 folderUid selector 실패가 재발한 경우 정확한 시그니처를 "
    "docs/qa에 기록하고 selector 수정 전 재시도하지 말 것."
)

MAILON_ENV_ALLOWLIST = (
    "MAILON_ID", "MAILON_PW", "MAILON_TOTP_SECRET",
    "MAILON_LOGIN_URL", "HEADLESS", "MAX_MAILS_PER_RUN", "MAILON_KEEP_UNREAD",
    # Sync waits a node may tune without a code change (seconds; see mailon.main.cmd_sync).
    "MAILON_INBOX_WAIT_S", "MAILON_SYNC_RETRY_PAUSE_S", "MAILON_SYNC_RETRY_WITHIN_S",
    "MAILON_SYNC_RETRY_DEADLINE_S", "MAILON_LOGIN_LEAVE_S",
)
SYSTEM_ENV_KEEP = (
    "HOME", "PATH", "LANG", "LC_ALL", "TZ", "TERM", "USER", "LOGNAME",
    "SHELL", "TMPDIR", "XDG_RUNTIME_DIR",
)

#: `resolve` 후보 순서를 결정론으로 둔다 — 실측으로 한 사람에 후보 3건·주소 2종이 순위 없이
#: 돌아왔고, 호출자가 임의로 고르면 되돌릴 수 없는 오발송이 된다. 목록에 없는 group 은 맨 뒤.
RESOLVE_GROUP_PRIORITY = ("organization", "contacts", "history")

# Cached from vendor/mailon/scraper.py (MAILON_LARGE_FILE_PATH, LARGE_FILE_HOSTS,
# EXPIRED_LARGE_LINK_ERROR, and the retry phase's attempt limits: max_attempts for a file,
# EXTERNAL_MAX_ATTEMPTS for a large-file link): which attachment rows are "대용량 첨부" links, the
# error an expired one leaves on its row, and after how many attempts a row is no longer retried.
# The webmail writes the box's "다운로드 : ~" time in its own zone.
LARGE_FILE_LINKS = {
    "path": "/bigfileDownload/",
    "hosts": ("filefree.mailplug.com",),
    "expired_error": "large-file link returned an HTML page (expired link)",
    "retry_attempts": {"file": 5, "large-link": 10},
    "zone": "Asia/Seoul",
}
