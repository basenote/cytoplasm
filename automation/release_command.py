"""The owner's own Discord message is the release approval basis (no card, no ✅).

Owner 2026-11-02 21:35 KST (voice, Q447): "릴리즈도 승인 필요 없을 것 같아. 내라고 하면 네가
해서 릴리즈하고 배포까지 하는 걸로 하자." A release therefore starts from a link to the
owner's message that asked for it. The node agent account checks that message once when
the record is written (the owner's own non-bot message in the release server, at most 24
hours old, naming a release or a deploy, never used for another HEAD) and again, without
the age limit, every time a deploy step asks the record to authorize a surface.

Owner 2026-11-12 (#soodori): "봇 카드 버튼 답도 받게 해." His press on a release-ask card counts too (lead
decisions 2026-12-09: card words cannot tell a release ask from a mention, or "go" from "no", so each option carries a
meaning; and, after the owner's "답을 이렇게 반복하는건 하지마", no visible message may prove the press).
The egress gate's bot posts the card (``/_gate/ask`` with meanings), sees the press on its own gateway session, checks
the presser is the owner and keeps a receipt it signs with its Ed25519 key. The link must name such a card from a bot in
``card_bot_ids``, posted in the release server at most 24 hours ago, and the plan must carry the gate's signed receipt
for exactly that card: signature valid under the interop ``gate_receipt_public_key``, presser the owner, meaning
``go``. One card authorizes one HEAD and one HEAD takes one card. The record keeps the card text's sha256, the bot's
id, the signed receipt and the picked option; every later check re-verifies the receipt and refuses a card edited since.

Nothing else about the release changes: the record still binds version, HEAD and every
surface digest in its action hash, the tag is still signed on the workstation, and the
node still converges only to a verified signed tag. Stored card records keep their ✅
replay unchanged.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from automation.interop.approval_lifecycle import Probe
from automation.release_spec import RELEASE_ACTION, ReleaseSpec

BASIS: Final = "owner-command"
#: Words that name a release. Short verbs such as "내" are deliberately absent: they turn up
#: in unrelated owner messages, and a stray match here would cut and deploy a release.
KEYWORD: Final = re.compile(r"릴리스|릴리즈|release|배포|deploy", re.IGNORECASE)
#: A release-ask card (lead decision 2026-12-09, hc:t7m, after the owner's "답을 이렇게 반복하는건 하지마"):
#: the egress gate's own bot posts it through ``/_gate/ask`` with one meaning (go/later/no) per option and, on the owner's
#: press, only folds it; no message is posted as proof. The gate saw the press on its own Discord gateway session, checked
#: the presser is the owner and wrote a receipt; ``release.sh`` fetches that receipt signed with the gate's Ed25519 key
#: (``GET /_gate/ask-receipt``, fork orientpine/omo-dori-mode-experimental#619) and the node checks the signature with
#: the gate's public key from its interop config (``gate_receipt_public_key``). No word of the card is read.
RECEIPT_KIND: Final = "dori-gate/release-ask"
RECEIPT_FIELDS: Final = ("app", "card", "channel", "guild", "index", "interaction", "kind", "meaning", "presser", "qid",
                         "ts", "v")
CARD_MAX_AGE_S: Final = 24 * 3600
_DISCORD_EPOCH_MS: Final = 1420070400000
_SNOWFLAKE: Final = re.compile(r"[1-9][0-9]{0,19}")
_PUBLIC_KEY: Final = re.compile(r"-----BEGIN PUBLIC KEY-----\n[A-Za-z0-9+/=\n]+-----END PUBLIC KEY-----\n?")
OPENSSL: Final = "/usr/bin/openssl"


@dataclass(frozen=True, slots=True)
class GateReceipt:
    """The owner's press on a release-ask card as the egress gate signed it."""

    card: str
    channel: str
    guild: str
    app: str
    qid: str
    option: int
    meaning: str
    presser: str
    interaction: str


def receipt_key(config: Path) -> str:
    """The gate's receipt public key (PEM) in an interop config; missing or malformed is none (no card release)."""
    try:
        value = json.loads(config.read_text(encoding="utf-8")).get("gate_receipt_public_key")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if isinstance(value, str) and _PUBLIC_KEY.fullmatch(value) else ""


def signature_valid(data: bytes, signature: bytes, public_key: str) -> bool:
    """Whether ``signature`` is the Ed25519 signature of ``data`` by ``public_key`` (``OPENSSL`` exit 0; any failure is no).

    Needs OpenSSL 3 or newer at ``OPENSSL`` (Ed25519 ``pkeyutl -rawin``); ``openssl_ed25519_error`` says whether it has it.
    """
    if len(signature) != 64 or not _PUBLIC_KEY.fullmatch(public_key):
        return False
    with tempfile.TemporaryDirectory(prefix="release-receipt-") as scratch:
        key, message, signed = (Path(scratch) / name for name in ("key.pem", "receipt", "signature"))
        _ = key.write_text(public_key, encoding="ascii")
        _ = message.write_bytes(data)
        _ = signed.write_bytes(signature)
        try:
            result = subprocess.run(
                [OPENSSL, "pkeyutl", "-verify", "-pubin", "-inkey", str(key), "-rawin", "-in", str(message),
                 "-sigfile", str(signed)], capture_output=True, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
    return result.returncode == 0


def openssl_ed25519_error() -> str:
    """Empty when ``OPENSSL`` makes, signs and verifies an Ed25519 key with ``-rawin``; else why not (doctor, tests)."""
    with tempfile.TemporaryDirectory(prefix="release-receipt-probe-") as scratch:
        key, message, signed = (Path(scratch) / name for name in ("key.pem", "message", "signature"))
        _ = message.write_bytes(b"release-receipt-probe")
        steps = (["genpkey", "-algorithm", "ed25519", "-out", str(key)],
                 ["pkeyutl", "-sign", "-rawin", "-inkey", str(key), "-in", str(message), "-out", str(signed)])
        try:
            for step in steps:
                if subprocess.run([OPENSSL, *step], capture_output=True, timeout=10, check=False).returncode:
                    return f"{OPENSSL} cannot {step[0]} an Ed25519 key with -rawin (OpenSSL 3 or newer is needed)"
            public = subprocess.run([OPENSSL, "pkey", "-in", str(key), "-pubout"], capture_output=True, text=True,
                                    timeout=10, check=False).stdout
        except (OSError, subprocess.SubprocessError) as error:
            return f"{OPENSSL} could not run ({type(error).__name__})"
        if not signature_valid(message.read_bytes(), signed.read_bytes(), public):
            return f"{OPENSSL} does not verify its own Ed25519 signature with -rawin"
    return ""


def gate_receipt(receipt: object, signature: object, public_key: str) -> GateReceipt:
    """The fields of a gate receipt whose signature holds, or CommandRefused (release-card-unverified)."""
    try:
        signed = base64.b64decode(str(signature), validate=True)
    except ValueError:
        signed = b""
    if not isinstance(receipt, str) or not signature_valid(receipt.encode(), signed, public_key):
        raise CommandRefused("release-card-unverified: the gate receipt's signature does not hold")
    try:
        data = json.loads(receipt)
    except json.JSONDecodeError:
        data = None
    if (not isinstance(data, dict) or tuple(sorted(data)) != RECEIPT_FIELDS or data["v"] != 1
            or data["kind"] != RECEIPT_KIND or data["meaning"] not in ("go", "later", "no")
            or type(data["index"]) is not int or data["index"] < 0 or not isinstance(data["qid"], str)
            or not all(isinstance(data[name], str) and _SNOWFLAKE.fullmatch(data[name])
                       for name in ("app", "card", "channel", "guild", "interaction", "presser"))):
        raise CommandRefused("release-card-unverified: the gate receipt is not a release-ask receipt")
    return GateReceipt(data["card"], data["channel"], data["guild"], data["app"], data["qid"], data["index"] + 1,
                       data["meaning"], data["presser"], data["interaction"])


def _posted(snowflake: str) -> float:
    return ((int(snowflake) >> 22) + _DISCORD_EPOCH_MS) / 1000


_LINK: Final = re.compile(
    r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/channels/([0-9]{1,20})/([0-9]{1,20})/([0-9]{1,20})/?\Z"
)
_VOICE_FLAG: Final = 1 << 13
_AUDIO_LIMIT: Final = 25 * 1024 * 1024
_COMMANDS_DIRNAME: Final = "release-commands"

Fetch = Callable[[str], Mapping[str, object]]
Download = Callable[[str], bytes]


class CommandRefused(ValueError):
    """The linked message cannot authorize a release; nothing is tagged or deployed."""


@dataclass(frozen=True, slots=True)
class Link:
    guild_id: str
    channel_id: str
    message_id: str


def parse_link(url: str) -> Link:
    match = _LINK.fullmatch(url.strip())
    if match is None:
        raise CommandRefused("owner command must be a Discord message link")
    return Link(*match.groups())


def is_command(record: Mapping[str, str]) -> bool:
    return record.get("approval_basis", "") == BASIS


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _voice_attachment(message: Mapping[str, object]) -> Mapping[str, object] | None:
    attachments = message.get("attachments")
    if not isinstance(attachments, list):
        return None
    flags = message.get("flags")
    voice = isinstance(flags, int) and bool(flags & _VOICE_FLAG)
    for item in attachments:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("content_type") or "")
        if voice or kind.startswith("audio/") or str(item.get("filename") or "").startswith("voice-message"):
            return item
    return None


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "cytoplasm-release-command"})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(_AUDIO_LIMIT + 1)
    if len(data) > _AUDIO_LIMIT:
        raise CommandRefused("owner voice message is larger than the release command limit")
    return data


def verify(
    url: str, *, owner_id: str, guild_id: str, token: str, transcript: str | None,
    fetch: Fetch, download: Download | None = None, now: float | None = None,
    card_bots: frozenset[str] = frozenset(), receipt: Mapping[str, object] | None = None, receipt_key: str = "",
) -> dict[str, str]:
    """Check the linked owner message and return the basis fields the record keeps.

    A voice message has no text, so its words come from the receiver's transcript of it
    (the inbox row the caller looked up); the record then keeps the audio and transcript
    digests so the words that authorized the release can be traced to that recording.

    A bot's message counts only as a release-ask card from a bot in ``card_bots`` with the egress gate's signed receipt
    (``receipt``: ``{"receipt", "signature"}`` from ``GET /_gate/ask-receipt``, checked with ``receipt_key``) of the
    owner's press on exactly that card picking an option that means ``go``; its question and option words are not read.
    """
    from automation.owner_origin import OriginRefused, verify_owner_origin

    link = parse_link(url)
    if link.guild_id != guild_id:
        raise CommandRefused("owner command is not in the release server")
    seen: dict[str, Mapping[str, object]] = {}

    def cached(path: str, _token: str) -> dict:
        if path not in seen:
            seen[path] = fetch(path)
        return dict(seen[path])

    fields = {
        "approval_basis": BASIS,
        "owner_command_guild_id": guild_id,
        "owner_command_verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
    }
    try:
        message = cached(f"/channels/{link.channel_id}/messages/{link.message_id}", token)
    except (OSError, ValueError, urllib.error.URLError):
        raise CommandRefused("origin message could not be read; nothing was run") from None
    author = message.get("author")
    if isinstance(author, dict) and author.get("bot") is True:
        return fields | _card_basis(link, message, cached, owner_id=owner_id, card_bots=card_bots, receipt=receipt,
                                    receipt_key=receipt_key, now=time.time() if now is None else now)
    try:
        origin = verify_owner_origin(link.channel_id, link.message_id, owner_id, token, now=now, fetch=cached)
    except OriginRefused as error:
        raise CommandRefused(str(error)) from None
    channel = seen[f"/channels/{link.channel_id}"]
    if str(channel.get("guild_id") or "") != guild_id:
        raise CommandRefused("owner command is not in the release server")
    content = str(message.get("content") or "").strip()
    fields["owner_command_url"] = origin.link
    if content:
        words = content
        fields |= {"owner_command_kind": "text", "owner_command_text_sha256": _sha256(content.encode())}
    else:
        voice = _voice_attachment(message)
        if voice is None:
            raise CommandRefused("owner command has neither text nor a voice message")
        words = (transcript or "").strip()
        if not words:
            raise CommandRefused("owner voice command has no transcript; pass the receiver inbox")
        try:
            audio = (download or _download)(str(voice.get("url") or ""))
        except (OSError, ValueError, urllib.error.URLError):
            raise CommandRefused("owner voice message could not be read") from None
        fields |= {
            "owner_command_kind": "voice",
            "owner_command_audio_sha256": _sha256(audio),
            "owner_command_transcript_sha256": _sha256(words.encode()),
        }
    if KEYWORD.search(words) is None:
        raise CommandRefused("owner command does not ask for a release or a deploy")
    return fields


def _card_basis(
    link: Link, message: Mapping[str, object], cached: Callable[[str, str], dict], *, owner_id: str,
    card_bots: frozenset[str], receipt: Mapping[str, object] | None, receipt_key: str, now: float,
) -> dict[str, str]:
    """The basis fields of a release-ask card the gate's signed receipt shows the owner pressed go on."""
    from automation.interop.owner_message import discord_link
    from automation.owner_origin import card_text

    author = message.get("author")
    bot = str(author.get("id")) if isinstance(author, dict) else ""
    card = card_text(dict(message))
    if (bot not in card_bots or message.get("webhook_id") or str(message.get("id")) != link.message_id
            or str(message.get("channel_id")) != link.channel_id or card is None):
        raise CommandRefused("owner command is a bot message but not a card of a listed card bot")
    try:
        channel = cached(f"/channels/{link.channel_id}", "")
    except (OSError, ValueError, urllib.error.URLError):
        raise CommandRefused("origin message could not be read; nothing was run") from None
    if str(channel.get("guild_id") or "") != link.guild_id:
        raise CommandRefused("owner command is not in the release server")
    posted = _posted(link.message_id)
    if not 0 <= now - posted <= CARD_MAX_AGE_S:
        raise CommandRefused("owner card is older than 24 hours; ask the owner again")
    if receipt is None:
        raise CommandRefused("release-card-unverified: no gate receipt of the owner's press came with the card")
    if not receipt_key:
        raise CommandRefused("release-card-unverified: no gate_receipt_public_key in the interop config")
    found = gate_receipt(receipt.get("receipt"), receipt.get("signature"), receipt_key)
    if (found.card, found.channel, found.guild, found.app) != (link.message_id, link.channel_id, link.guild_id, bot):
        raise CommandRefused("release-card-unverified: the gate receipt is for another card")
    if found.presser != owner_id:
        raise CommandRefused("owner card answer is not the owner's own button press")
    if found.meaning != "go":
        raise CommandRefused(f"owner picked a release-ask option meaning {found.meaning}, not go")
    if not posted <= _posted(found.interaction) <= now + 60:
        raise CommandRefused("release-card-unverified: the gate receipt's press is not after the card")
    url = discord_link(space="guild", guild_id=link.guild_id, channel_id=link.channel_id, message_id=link.message_id).url
    return {
        "owner_command_url": url,
        "owner_command_kind": "card",
        "owner_command_card_sha256": _sha256(card.encode()),
        "owner_command_card_bot_id": bot,
        "owner_command_card_receipt": str(receipt["receipt"]),
        "owner_command_card_receipt_signature": str(receipt["signature"]),
        "owner_command_card_option": str(found.option),
        "owner_command_card_meaning": found.meaning,
    }


def _ledger(gate_dir: Path, message_id: str) -> Path:
    return gate_dir / _COMMANDS_DIRNAME / message_id


def _head_card(gate_dir: Path, head: str) -> Path:
    return gate_dir / _COMMANDS_DIRNAME / "card-heads" / head


def check_card_head(gate_dir: Path, head: str, message_id: str) -> None:
    """Read only: refuse when ``head`` already took another release-ask card (see ``claim_card_head``)."""
    try:
        used = _head_card(gate_dir, head).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return
    if used != message_id:
        raise CommandRefused(f"{head[:12]} already has the release-ask card {used}")


def check_claim(gate_dir: Path, message_id: str, head: str) -> None:
    """Read only: refuse when the owner message already authorized another HEAD (see ``claim``)."""
    try:
        used = _ledger(gate_dir, message_id).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return
    if used != head:
        raise CommandRefused(f"owner command was already used for {used[:12]}")


def claim_card_head(gate_dir: Path, head: str, message_id: str) -> None:
    """One release-ask card per release HEAD: a second card for the same HEAD is refused; the same card resumes.

    Written only next to the record it guards (inside the release lease), so a refused or interrupted run leaves no
    claim that would lock the HEAD against every later card."""
    path = _head_card(gate_dir, head)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        used = path.read_text(encoding="utf-8").strip()
        if used != message_id:
            raise CommandRefused(f"{head[:12]} already has the release-ask card {used}") from None
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        _ = stream.write(message_id + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def claim(gate_dir: Path, message_id: str, head: str) -> None:
    """One owner message authorizes one HEAD. Re-running the same release is a resume."""
    path = _ledger(gate_dir, message_id)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        used = path.read_text(encoding="utf-8").strip()
        if used != head:
            raise CommandRefused(f"owner command was already used for {used[:12]}") from None
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        _ = stream.write(head + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def new_record(spec: ReleaseSpec, link: Link, basis: Mapping[str, str]) -> dict[str, str]:
    """The same record fields a card record replays, with the owner message instead of a card."""
    return {
        "version": spec.version,
        "head_sha": spec.head_sha,
        "release_nonce": spec.release_nonce,
        "surface_digests": json.dumps(spec.surface_digests, separators=(",", ":"), ensure_ascii=True),
        "patch_notes": spec.patch_notes,
        "render_version": str(spec.render_version),
        "major_note": spec.major_note,
        "card_summary": spec.card_summary,
        "previous_surfaces": json.dumps(spec.previous_surfaces, separators=(",", ":")),
        "message_id": link.message_id,
        "channel_id": link.channel_id,
        "action_hash": spec.action_hash(),
        "approval_action": RELEASE_ACTION,
        "approval_destination": f"release:{spec.version}",
        **basis,
    }


def write_record(path: Path, record: Mapping[str, str]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=".release.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            _ = stream.write(json.dumps(dict(record), sort_keys=True))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def probe(
    record: Mapping[str, str], spec: ReleaseSpec, *, gate_dir: Path, owner_id: str, fetch: Fetch, receipt_key: str = "",
) -> Probe:
    """Approved iff the record is intact, its command was claimed for this HEAD, and the
    linked message is still the owner's own (a card: unedited, with its gate receipt still verifying).
    A read failure is unverifiable, never approved."""
    if record.get("action_hash", "") != spec.action_hash():
        return Probe.BINDING_MISMATCH
    channel_id, message_id = record.get("channel_id", ""), record.get("message_id", "")
    try:
        link = parse_link(record.get("owner_command_url", ""))
    except CommandRefused:
        return Probe.BINDING_MISMATCH
    if (link.channel_id, link.message_id, link.guild_id) != (
        channel_id, message_id, record.get("owner_command_guild_id", ""),
    ):
        return Probe.BINDING_MISMATCH
    try:
        used = _ledger(gate_dir, message_id).read_text(encoding="utf-8").strip()
    except OSError:
        return Probe.BINDING_MISMATCH
    if used != spec.head_sha:
        return Probe.BINDING_MISMATCH
    try:
        message = fetch(f"/channels/{channel_id}/messages/{message_id}")
    except (OSError, ValueError, urllib.error.URLError):
        return Probe.UNVERIFIABLE
    author = message.get("author")
    if not isinstance(author, dict) or str(message.get("id")) != message_id:
        return Probe.BINDING_MISMATCH
    if record.get("owner_command_kind") == "card":
        from automation.owner_origin import card_text

        card = card_text(dict(message))
        if (author.get("bot") is not True or message.get("webhook_id")
                or str(author.get("id")) != record.get("owner_command_card_bot_id")
                or card is None or _sha256(card.encode()) != record.get("owner_command_card_sha256")):
            return Probe.BINDING_MISMATCH
        try:
            found = gate_receipt(record.get("owner_command_card_receipt"),
                                 record.get("owner_command_card_receipt_signature"), receipt_key)
            claimed = _head_card(gate_dir, spec.head_sha).read_text(encoding="utf-8").strip()
        except (CommandRefused, OSError):
            return Probe.BINDING_MISMATCH
        if ((found.card, found.channel, found.guild, found.app, found.presser, found.meaning, claimed)
                != (message_id, channel_id, record.get("owner_command_guild_id", ""), str(author.get("id")), owner_id,
                    "go", message_id)):
            return Probe.BINDING_MISMATCH
    elif str(author.get("id")) != owner_id or author.get("bot"):
        return Probe.BINDING_MISMATCH
    return Probe.APPROVED


def node_probe(record: Mapping[str, str], spec: ReleaseSpec) -> Probe:
    """`probe` with the node gate's own credential, owner and state directory."""
    from automation import skill_gate

    def fetch(path: str) -> Mapping[str, object]:
        value = skill_gate._api("GET", path)  # noqa: SLF001 - the gate owns its Discord seam
        if not isinstance(value, dict):
            raise ValueError("unexpected Discord response")
        return value

    try:
        owner_id = skill_gate._owner_id()  # noqa: SLF001
    except SystemExit:
        return Probe.UNVERIFIABLE
    return probe(record, spec, gate_dir=skill_gate.GATE_DIR, owner_id=owner_id, fetch=fetch,
                 receipt_key=receipt_key(skill_gate.INTEROP_CONFIG))


def inbox_transcript(inbox: Path, message_id: str) -> str | None:
    """The receiver's transcript of one owner message, from its JSON-lines inbox.

    The fork's inbox keeps it in ``transcript``; the dori-tools owner log keeps a voice message's words in ``content``.
    The node uses it only when the message it reads back from Discord has no text of its own."""
    try:
        lines = inbox.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and str(row.get("id", "")) == message_id:
            text = row.get("transcript") or row.get("content")
            return text if isinstance(text, str) and text.strip() else None
    return None


def cmd_attach(args: argparse.Namespace) -> int:
    """Workstation half: put the command link (and a voice transcript) into the plan file."""
    path = Path(args.plan_file)
    payload = json.loads(path.read_text(encoding="utf-8"))
    try:
        link = parse_link(args.url)
    except CommandRefused as error:
        print(f"RELEASE-COMMAND-REFUSED: {error}", file=sys.stderr)
        return 4
    payload["owner_command_url"] = args.url.strip()
    transcript = inbox_transcript(Path(args.inbox), link.message_id) if args.inbox else None
    if transcript is not None:
        payload["owner_command_transcript"] = transcript
    receipt = fetch_gate_receipt(args.gate_receipt_url, link.message_id) if args.gate_receipt_url else None
    if receipt is not None:
        payload["owner_command_card_receipt"] = receipt
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return 0


def fetch_gate_receipt(base: str, message_id: str) -> dict[str, str] | None:
    """The egress gate's signed receipt of the owner's press on a release-ask card (``GET /_gate/ask-receipt``), or None.

    A message the gate holds no receipt for (an owner's own message, another card) is 404 and carries none; any other
    answer is noted on stderr and carries none either, so the node refuses a card without its receipt."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{base.rstrip('/')}/_gate/ask-receipt?message={message_id}", timeout=10) as response:
            value = json.loads(response.read(65536).decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            print(f"RELEASE-COMMAND: the gate gave no card receipt (HTTP {error.code})", file=sys.stderr)
        return None
    except (OSError, ValueError) as error:
        print(f"RELEASE-COMMAND: the gate could not be asked for a card receipt ({type(error).__name__})", file=sys.stderr)
        return None
    if not isinstance(value, dict) or not all(isinstance(value.get(name), str) for name in ("receipt", "signature")):
        print("RELEASE-COMMAND: the gate's card receipt answer is malformed", file=sys.stderr)
        return None
    return {"receipt": value["receipt"], "signature": value["signature"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="release-command")
    commands = parser.add_subparsers(dest="command", required=True)
    attach = commands.add_parser("attach")
    _ = attach.add_argument("--plan-file", required=True)
    _ = attach.add_argument("--url", required=True)
    _ = attach.add_argument("--inbox", default="")
    _ = attach.add_argument("--gate-receipt-url", default="")
    args = parser.parse_args(argv)
    return cmd_attach(args)


if __name__ == "__main__":
    raise SystemExit(main())
