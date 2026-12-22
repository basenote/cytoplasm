"""Fixed-environment card processes; no shell or effect execution."""
from __future__ import annotations

import hashlib
import io
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

# 2026-11-25 owner card: a 192 MiB build had to go out as a mail Drive share link and 64 MiB refused it.
# The node uploads a staged file itself in one multipart request (Drive takes files up to 5,120 GB).
MAX_STAGE_BYTES = 256 * 1024 * 1024
MAX_STAGE_TEXT = f"{MAX_STAGE_BYTES // (1024 * 1024)} MiB"


class Refused(Exception):
    pass


def stage_name(name: str) -> str:
    if not re.fullmatch(r"(?!\.)[A-Za-z0-9._-]{1,120}", name):
        raise Refused("stage name must be 1-120 plain characters, with no leading dot")
    return name


# Windows refuses these in a file name, so a recipient could not save the attachment.
_NAME_FORBIDDEN = frozenset('/\\:*?"<>|')


def display_name(name: str, staged: str) -> str:
    """The attachment name a recipient sees: Korean allowed, never a path, control or format character.

    Owner 2026-10-29: a submission rule asked for "과제_행정7_성명.pptx" while the staged
    name stays plain ASCII. The extension must be the staged file's own, so a name cannot relabel a type.
    """
    shown = unicodedata.normalize("NFC", name.strip())
    if (not 1 <= len(shown) <= 120 or len(shown.encode("utf-8")) > 240 or shown.startswith(".")
            or shown.endswith(".") or any(c in _NAME_FORBIDDEN for c in shown)
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Co", "Zl", "Zp"} for c in shown)):
        raise Refused("display name must be 1-120 characters with no path, control or format character")
    if Path(shown).suffix.lower() != Path(staged).suffix.lower() or not Path(shown).stem.strip():
        raise Refused("display name must keep the staged file's extension")
    return shown


def stage_named(root: Path, name: str, shown: str | None, source: BinaryIO) -> tuple[Path, str, int]:
    """Stage one upload; a display name rides beside it, and a re-upload without one drops the old."""
    shown = display_name(shown, stage_name(name)) if shown is not None else None
    staged = stage_file(root, name, source)
    sidecar = root / (name + ".name")
    if shown is None:
        if not sidecar.is_symlink() and sidecar.is_file():
            sidecar.unlink()
    else:
        stage_file(root, sidecar.name, io.BytesIO(shown.encode("utf-8")))
    return staged


def named_attachment(staging: Path, staged: str) -> str:
    """The staged file under its display name, as a hard link inside staging, or the path unchanged.

    Both mail transports name the attachment after the file (gws -a, the webmail's file upload),
    so the card, the approval digest and the recipient all see the display name.
    """
    path = Path(staged)
    try:
        shown = display_name(original_name(staging, staged), path.name)
    except Refused:
        return staged
    if shown == path.name:
        return staged
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(65536):
                digest.update(chunk)
        folder = staging / ".named" / digest.hexdigest()[:32]
        target = folder / shown
        if folder.is_symlink() or folder.parent.is_symlink():
            raise Refused("staging directory must not be a symlink")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if target.is_symlink() or (target.exists() and not target.samefile(path)):
            target.unlink()
        if not target.exists():
            os.link(path, target)
    except OSError:
        raise Refused("staging file unreadable") from None
    return str(target)


def stage_file(root: Path, name: str, source: BinaryIO) -> tuple[Path, str, int]:
    """Consume bounded SSH stdin, then atomically replace one private staged file."""
    destination = root / stage_name(name)
    if root.is_symlink():
        raise Refused("staging directory must not be a symlink")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    digest, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(mode="wb", dir=root, prefix=".upload-", delete=False) as output:
        temporary = Path(output.name)
        try:
            os.fchmod(output.fileno(), 0o600)
            while chunk := source.read(min(65536, MAX_STAGE_BYTES - size + 1)):
                size += len(chunk)
                if size > MAX_STAGE_BYTES:
                    raise Refused(f"stage file exceeds {MAX_STAGE_TEXT}")
                output.write(chunk)
                digest.update(chunk)
            output.flush()
            os.fsync(output.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination, digest.hexdigest(), size


def send_staged(root: Path, name: str, sink: BinaryIO) -> tuple[str, int]:
    """Copy one staged file's bytes to ``sink``: a regular file directly in staging, never a link.

    Issue #348 (owner-approved): a received hwpx form must be filled on YooDori's own host, and
    mail-attachment only stages it. Nothing here writes; the name rule is the one ``stage`` uses.
    """
    if root.is_symlink():
        raise Refused("staging directory must not be a symlink")
    try:
        # O_NONBLOCK: a FIFO planted in staging must not hang the gate before fstat refuses it.
        fd = os.open(root / stage_name(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise Refused("no such staged file") from None
    except OSError:
        raise Refused("staged file must be a plain file, not a link") from None
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_STAGE_BYTES:
        os.close(fd)
        raise Refused("staged file must be a plain file, not a link" if not stat.S_ISREG(info.st_mode)
                      else f"staged file exceeds {MAX_STAGE_TEXT}")
    with os.fdopen(fd, "rb") as handle:
        digest, size = hashlib.sha256(), 0
        while size < info.st_size and (chunk := handle.read(min(65536, info.st_size - size))):
            sink.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _attachment_rows(home: Path, uid: str) -> tuple[list[tuple[object, object]], list[str]]:
    """(saved rows as (filename, local_path), names recorded but not saved), each in order."""
    data = home / ".hermes/mailon-runtime/state/data"
    try:
        db = sqlite3.connect(f"file:{data / 'state.db'}?mode=ro", uri=True)
        try:
            rows = db.execute("SELECT filename, local_path, status FROM attachments WHERE uid = ? "
                              "ORDER BY rowid", (uid,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        raise Refused("mailbox index unreadable") from None
    saved = [(name, local) for name, local, status in rows if status == "ok"]
    names = {str(name) for name, _local in saved}
    unsaved = [str(name) for name, _local, status in rows if status != "ok" and str(name) not in names]
    return saved, list(dict.fromkeys(unsaved))


def saved_attachment_names(home: Path, uid: str) -> list[str]:
    """Every saved attachment name of one mail in the owner's mailbox, in order, each once."""
    return list(dict.fromkeys(str(row[0]) for row in _attachment_rows(home, uid)[0]))


def unsaved_attachment_names(home: Path, uid: str) -> list[str]:
    """Names mailon recorded for one mail but has not saved (still retried, failed or expired)."""
    return _attachment_rows(home, uid)[1]


def saved_attachment(home: Path, uid: str, filename: str) -> tuple[int, Path]:
    """The 1-based position and node path of one saved attachment of the owner's mail."""
    data = home / ".hermes/mailon-runtime/state/data"
    rows, unsaved = _attachment_rows(home, uid)
    names = [str(row[0]) for row in rows]
    if filename not in names:
        if filename in unsaved:
            # 2026-12-14 (owner Q956): a large-file link the slow webmail sends is cut by the
            # sync's budget and saved by a later retry, or it has expired; mail-get tells which.
            raise Refused("that attachment is not on the node yet; mail-get shows its status "
                          "(not_saved: the mail collector retries it, failed: its retries are used up, "
                          "expired: the sender must send it again)")
        raise Refused("no saved attachment by that name in that mail of the owner's mailbox")
    index = names.index(filename)
    local = rows[index][1]
    candidates = [Path(local) if Path(local).is_absolute() else home / local] if local else []
    candidates.append(data / "attachments" / uid / filename)
    runtime = (home / ".hermes/mailon-runtime").resolve()
    source = next((path for path in candidates if not path.is_symlink() and path.is_file()
                   and path.resolve().is_relative_to(runtime)), None)
    if source is None:
        raise Refused("that attachment is not saved on the node")
    if source.stat().st_size > MAX_STAGE_BYTES:
        raise Refused(f"attachment exceeds {MAX_STAGE_TEXT}")
    return index + 1, source


def _attachment_name(uid: str, position: int, filename: str) -> str:
    # Letter-first extensions only: a recorded name may still end in the page's size ("x.wrl 37.86 MB").
    extensions = re.findall(r"\.([A-Za-z][A-Za-z0-9]{0,9})\b", filename)
    return f"mail-{uid}-{position}" + (f".{extensions[-1]}" if extensions else "")


def stage_mail_attachment(home: Path, staging: Path, uid: str, filename: str) -> tuple[Path, str, int]:
    """Copy one saved attachment of a mail in the owner's mailbox into the private staging folder.

    Owner 2026-10-19 (live QA 2): a Drive share or a new mail may carry a file that arrived by mail,
    and only staged paths are accepted. The bytes stay on the node; YooDori gets path, digest, size.
    """
    position, source = saved_attachment(home, uid, filename)
    name = _attachment_name(uid, position, filename)
    with source.open("rb") as handle:
        staged = stage_file(staging, name, handle)
    # The staged name is plain ASCII; the original name rides beside it so a Drive share keeps it.
    stage_file(staging, name + ".name", io.BytesIO(filename.encode("utf-8")))
    return staged


ATTACHMENT_PREVIEW = 6000


def attachment_text(home: Path, uid: str, filename: str, out: Path) -> int:
    """Read one saved attachment of the owner's mail as text with the shared extractor.

    Owner Q335 (2026-10-21 "머지하고 다음 릴리스 때 켜기"): scanned pdf, legacy hwp and photos
    are read through OCR only when the release switch `document-ocr` is on. The full text lands in
    `out/<name>.md` (job-file); stdout carries one status line and a bounded preview.
    """
    position, source = saved_attachment(home, uid, filename)
    name = _attachment_name(uid, position, filename)
    from automation.document_text import OK, extract_document

    with tempfile.TemporaryDirectory(prefix="attachment-text-") as scratch:
        copy = Path(scratch) / name
        with source.open("rb") as handle, copy.open("wb") as target:
            while chunk := handle.read(65536):
                target.write(chunk)
        extracted = extract_document(copy)
    if extracted.status != OK:
        print(f"ATTACHMENT-TEXT status=refused name={name} reason={extracted.status}")
        return 3
    text = extracted.text
    result = out / f"{Path(name).stem}.md"
    stage_file(out, result.name, io.BytesIO(text.encode("utf-8")))
    print(f"ATTACHMENT-TEXT status=ok name={name} sections={extracted.sections} chars={len(text)} "
          f"file={result.name}")
    print(text if len(text) <= ATTACHMENT_PREVIEW else text[:ATTACHMENT_PREVIEW] + "\n…(뒷부분은 파일에)")
    return 0


def original_name(staging: Path, staged: str) -> str:
    """The received attachment's own name recorded beside a staged copy, or empty."""
    path = Path(staged)
    sidecar = path.with_name(path.name + ".name")
    try:
        if (path.parent.resolve() != staging.resolve() or sidecar.is_symlink()
                or not sidecar.is_file()):
            return ""
        return sidecar.read_text(encoding="utf-8").strip()[:240]
    except (OSError, UnicodeError):
        return ""


def stage_body(argv: list[str], root: Path) -> list[str]:
    """Translate the gate's validated inline body to the producer's existing file flag."""
    index = next((i for i in range(4, len(argv), 2) if argv[i] == "--body"), None)
    if index is None:
        return argv
    body = argv[index + 1].encode("utf-8")
    path, _digest, _size = stage_file(root, f"note-{hashlib.sha256(body).hexdigest()}.md", io.BytesIO(body))
    return [*argv[:index], "--body-file", str(path), *argv[index + 2:]]


def checked_value(value: str, kind: str, staging: Path) -> str:
    limit = 8000 if kind in {"body", "argv"} else 1000 if kind == "text" else 240
    if not value.strip() or len(value) > limit or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", value):
        raise Refused("invalid value length or control character")
    if kind not in {"body", "argv"} and ("\n" in value or "\r" in value or "\t" in value):
        raise Refused("single-line value required")
    if kind == "id" and (not re.fullmatch(r"[0-9]{1,20}", value) or int(value) == 0):
        raise Refused("numeric id required")
    if kind == "email" and not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+", value,
    ):
        raise Refused("one email address required")
    if kind == "date":
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError
        except ValueError:
            raise Refused("RFC3339 due date required") from None
    if kind == "file":
        if "/" not in value:
            # The STAGED name alone means that file in the staging folder (2026-10-19: a bare name
            # was refused and YooDori could not tell which path to give).
            value = str(staging / stage_name(value))
        path = Path(value)
        try:
            if (not path.is_absolute() or ".." in path.parts or path.is_symlink()
                    or not path.resolve().is_relative_to(staging.resolve())
                    or not path.is_file() or path.stat().st_size > MAX_STAGE_BYTES):
                raise Refused(f"file must be a staged regular file of at most {MAX_STAGE_TEXT}")
        except OSError:
            raise Refused("staging file unreadable") from None
    if kind == "relpath":
        parts = value.split("/")
        if (parts[0] not in {"000_PARA", "001_KIMM_PARA"} or len(parts) < 2
                or not value.endswith(".md") or any(not p or p.startswith(".") for p in parts)
                or re.search(r'[*"\\<>:|?#^\[\]]', value)):
            raise Refused("safe PARA-relative markdown path required")
    return value


def card_env(home: Path, release: Path, baseline: dict[str, str]) -> dict[str, str]:
    """Load only what a card producer needs, never SSH configuration overrides.

    The Drive outputs root travels too: a share folder is frozen into the card and checked
    against this same setting at send time (2026-10-31: ec6197 was frozen under the default root).
    """
    values = dict(baseline)
    for line in (home / ".env.secrets").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().removeprefix("export ").partition("=")
        if sep and key in {"DISCORD_BOT_TOKEN", "AUTOPHAGY_OWNER_ID", "DRIVE_OUTPUTS_ROOT", "DRIVE_LAYOUT"}:
            values[key] = value.strip().strip("\"'")
    values.update(PYTHONPATH=str(release), AUTOPHAGY_REPO_ROOT=str(release),
                  AUTOPHAGY_RUNTIME_ROOT=str(release))
    return values


_ENV_KEY = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
_KEEP = frozenset({"HOME", "USER", "LOGNAME", "PATH", "LANG"})


def job_env(home: Path, release: Path, baseline: dict[str, str]) -> dict[str, str]:
    """Skill jobs get the account's own settings files, as Hermes gave them; they stay on the node."""
    values = dict(baseline)
    for source in (home / ".hermes/.env", home / ".env.secrets"):
        try:
            lines = source.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            key, sep, value = line.strip().removeprefix("export ").partition("=")
            key = key.strip()
            if sep and _ENV_KEY.fullmatch(key) and key not in _KEEP:
                values[key] = value.split(" #", 1)[0].strip().strip("\"'")
    values.update(PYTHONPATH=str(release), AUTOPHAGY_REPO_ROOT=str(release),
                  AUTOPHAGY_RUNTIME_ROOT=str(release))
    return values


def calendar_card(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> int:
    """Create one draft, then post that exact id with the existing card producer."""
    draft = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           timeout=timeout, check=False, capture_output=True, text=True)
    if draft.returncode:
        sys.stderr.write("YOODORI-GATE-DRAFT-FAILED calendar-request\n")
        return draft.returncode
    ids = re.findall(r"^DRAFT-CREATED id=([0-9a-f]{6}) ", draft.stdout, re.MULTILINE)
    if len(ids) != 1:
        raise Refused("calendar did not return exactly one draft id")
    return subprocess.run([*argv[:2], "post-confirm", "--draft", ids[0]], cwd=cwd,
                          env=env, stdin=subprocess.DEVNULL, timeout=timeout, check=False).returncode


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "attachment-text":
        sys.exit(2)
    try:
        sys.exit(attachment_text(Path.home(), sys.argv[2], sys.argv[3], Path(sys.argv[4])))
    except Refused as exc:
        sys.stderr.write(f"ATTACHMENT-TEXT-REFUSED {exc}\n")
        sys.exit(2)
