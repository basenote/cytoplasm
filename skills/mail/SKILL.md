---
name: mail
description: "메일을 읽거나 찾거나 회신·작성·전달·발송하라고 할 때 사용. 기관메일(mailon.kr) 스킬. 메일 작성·발송 지시에서 수신자가 이메일 주소가 아니라 사람 이름이면(예: '홍길동 박사님께 메일') 반드시 먼저 resolve로 이름→이메일 해석(기관 웹메일 자동완성 기반, READ-ONLY) — 메일함 검색만으로 포기하거나 주소를 추측·유추하는 것은 금지. 읽기: list/get/classify/status/resolve 래퍼(W4-1, 저장본 조회는 읽기 전용, 수집 시 읽음 표시 복원은 선택). 파이프라인(W4-2): 수신메일 중요도·업무 분류(계정 모델 체인)→다이제스트(08:00 KST)→소유자 지시 기반 회신 초안(Codex OAuth)→현재 승인 표면의 소유자 게이트→mailon 발송→approvals.jsonl. 새 메일 작성(compose)도 동일 watch·해시 바인딩 게이트를 경유한다. 발송은 반드시 승인 게이트 경유 — 직접 send 금지. 회신은 승인 메시지 한 건에 전문과 sha256을 함께 표시한다. 승인 표면은 `approval_surface.py` 정책과 draft의 저장된 바인딩으로 결정되며, 폐지 표면의 미결정 초안은 승인 없이 만료된다. 회신·후속메일은 메일 클라이언트의 회신처럼 원문(헤더+본문)을 발송 본문 하단에 인용한다(draft 기본, --reply-all 로 전체회신, compose --in-reply-to <uid> 로 후속메일). 전달(FW·포워드·'Gmail로 보내줘')은 compose --forward <uid>(기관메일) / --forward-gmail <message-id>(Gmail) — 원문 인용 + 원 첨부 바이트 그대로, 같은 승인 카드."
version: 1.25.3
author: autophagy-agents
license: Apache-2.0
platforms: [linux]
metadata:
  hermes:
    tags: [Mail, Institutional, Triage, Approval-Gated, Autophagy]
prerequisites:
  commands: [python3]
---

# 기관메일 스킬 (mail) — W4-1 읽기 래퍼 + W4-2 triage 파이프라인

`~agent/emailAutomation`의 mailon CLI를 감싸는 스킬. mailon의 명령 형태·stdout
계약·종료코드는 전부 `scripts/mail_wrapper.py` 한 파일에 상수로 캐싱되어 있다
(단일 인터페이스 파일). W4-2 파이프라인은 그 위에 승인 게이트 발송을 얹는다.

## 실행 경로 규칙 — 관리자 배포본에서만 (2026-09-01, 소유자 지시)

이 스킬의 스크립트는 **`/srv/autophagy-skills/live/mail/scripts/` 에서만** 실행한다. 그 심링크가 소유자 ✅ 로 마운트된 유일한 배포본이고, 판정은 `readlink /srv/autophagy-skills/live/mail` 이다.

- **`/srv/autophagy-agents/skills/mail/...` 을 실행하지 않는다.** 그 체크아웃은 관측용 미러이지 런타임이 아니다 — 2026-09-01 실측: 원문 인용 릴리스가 04:22Z 에 마운트됐는데 87분 뒤의 회신 초안이 미러(121커밋 뒤처짐, 08-29부터 dirty 로 동결)에서 만들어져 인용 없이 나갔다. 커밋됨 ≠ 배포됨 ≠ **실행됨**.
- **`~/.hermes/skills/mail/...` 은 존재하지 않는다**(SS-1 반전 이후 그 루트는 자가 스킬 전용). 없는 경로를 찾아 다른 사본을 뒤지지 말고 위 live 경로를 쓴다.
- 코드가 강제한다: `mail_runtime.governed_copy_refusal` — 이 호스트에 배포본 마운트가 있으면 다른 사본의 mutating 서브커맨드(`draft`·`reply-request`·`compose`·`process`·`digest`·`watch`·`confirm`·`discard`·`sign`)는 `GATE-REFUSED STALE-SKILL-COPY-BLOCK …`(exit 3)으로 멈추고 올바른 경로를 알려 준다. 읽기 전용(`mode`·`list-drafts`·`digest-items`·`evidence`)은 막지 않는다. 이 메시지를 보면 경로를 고쳐 다시 실행하면 된다 — 우회 옵션은 없다.

## 장문 승인 카드

새 승인 카드가 Discord 2,000자 한도를 넘으면 제목·수신자·첨부 정보·공유 대상과 ✅/⛔ 안내를 담은 요약 카드로 게시합니다. 같은 메시지에 본문과 원문 인용 전체를 UTF-8 텍스트 파일 하나로 첨부합니다. 초안 id와 해시는 레코드에만 남깁니다.

승인 재사용 검사와 리액션 처리 모두 저장된 첨부 이름·바이트 수·SHA256, 메시지의 첨부 선언, 내려받은 실제 바이트를 대조합니다. 첨부 누락·변조·다운로드 실패 시 ✅를 실행하지 않습니다. 첨부 검증 정보는 기존 승인 해시 밖에 보관하며, 짧은 카드와 이미 게시된 카드의 렌더링은 바꾸지 않습니다. 제목·수신자 등 때문에 요약 카드마저 한도를 넘으면 승인 스레드 생성과 posting journal 예약 전에 거부합니다.

## 읽기 명령 (W4-1)

저장본 조회는 읽기 전용이다. `list --sync`와 정기·즉시 수집은 웹메일 본문을 열어 읽음 표시가 바뀔 수 있다.
기본값은 복원하지 않는다. 수집 계정의 `~/.env.secrets`에 `MAILON_KEEP_UNREAD=1`을 넣으면
목록에서 안 읽은 메일만 본문·첨부 저장 뒤 안 읽음으로 되돌린다. 저장이 실패해도 복원을 시도한다.
복원 실패는 경고만 남기며, 수집 중 직접 읽은 메일도 안 읽음으로 돌아갈 수 있다. [설정과 한계](../../docs/기능소개/기관메일-10분-수집과-지금-수집.md)

```bash
# 최근 5건 (라이브 수집 후 state.db 읽기; 필드를 명시적으로 가릴 때는 --masked)
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py list --limit 5 --sync --masked

# 로컬 읽기만 (브라우저/네트워크 0)
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py list --limit 5

# 받은편지함 외 사용자 폴더까지 명시적으로 수집·조회
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py list --limit 20 --sync --all-folders

# 받은편지함 + 사용자 폴더(휴지통·스팸·임시보관 제외, 최근 7일 또는 --since-days 1~31)를 수집·조회
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py list --limit 20 --sync --user-folders [--since-days 3]

# --sync 는 한 번에 하나만 저장소에 쓴다: 10분 수집이 돌고 있으면 끝날 때까지(최대 25분) 기다리고,
# 그래도 안 끝나면 error_code=timeout(다른 수집 진행 중)으로 돌아온다.

# 단건 조회 (--body는 agent 홈 안에서만; 마스킹 시 본문 대신 sha256+bytes)
# mail.to·cc·bcc 는 저장된 받는 사람 그대로(형 Q393: 메일 한 통을 열 때만). bcc 는 보낸 메일만, null 이면
# 2026-10-30 전에 저장돼 아직 수집이 안 채운 보낸 메일(10분 수집이 한 번에 25통씩 채운다).
# list·search 에는 받는 사람이 없고, search 는 숨은참조 줄로 찾거나 인용하지 않는다.
# mail.attachments 는 첨부마다 name·kind(file|large-link)·status(saved|not_saved|failed|expired)·bytes,
# 대용량 첨부 링크는 expires(본문 상자의 "다운로드 : ~" 시각, 메일 호스트 현지 시각)도 준다. 링크 주소는 싣지 않는다.
# not_saved 는 수집이 다시 받는 중(느린 대용량 서버), failed 는 재시도를 다 써 더 받지 않음,
# expired 는 상자의 기한이 지나(기한이 없으면 서버가 만료 안내 페이지로 답해) 보낸 사람이 다시 보내야 한다.
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py get <uid> --body

# 메타데이터 분류 (제목/발신자 문자열만 사용, LLM 무경유)
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py classify --uid <uid>

# 수신자 이름→이메일 해석 (기관 웹메일 자동완성 기반, READ-ONLY; 필드를 명시적으로 가릴 때는 --masked)
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py resolve --name "<이름>"

# 저장된 기관메일 검색 (모든 폴더, 제목·보낸 사람·저장된 본문; 낱말은 모두 맞아야 함, 대소문자 무시, READ-ONLY)
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py search --query "<낱말 ...>" --limit 20

# mailon 상태를 JSON으로
python3 /srv/autophagy-skills/live/mail/scripts/mail_wrapper.py status
```

stdout은 항상 **정확히 하나의 JSON 객체**다 (`"wrapper": "mail-wrapper-v1"`).
기본 `list`는 받은편지함만 조회한다. `--all-folders`를 명시한 경우에만 vendor
sync에 `--folders all`을 전달하고 DB의 모든 폴더를 조회하며, JSON에
`"scope":"all-folders"`가 추가된다(보낸메일은 이때도 `folder=sent`).
보낸메일함은 화면 언어와 무관하게 폴더 트리의 `actionType=4`로 먼저 찾는다. 없으면 기존 이름·발신 기록으로 찾되,
받은메일함과 같은 번호는 쓰지 않는다. 찾지 못해도 나머지 폴더는 수집한다.
`--user-folders`는 vendor sync에 `--folders inbox,sent,user --since-days N`(기본 7)을 넘겨 받은메일함·보낸메일함과
함께 최근 N일 사용자 폴더 메일을 수집한다. 휴지통·스팸·임시보관과 이름을 읽을 수 없는 폴더는 가져오지 않고, N일보다 오래된
메일은 목록을 더 읽지 않는다(과거 메일을 한꺼번에 채우지 않음). 조회는 받은편지함과 수집된 사용자 폴더만(보낸메일 제외)이고, 사용자
폴더 메일에는 `folder:<id>`와 함께 `folder_name`(폴더 이름, `state.db`의 `folders` 표)이 붙으며 JSON에 `"scope":"user-folders"`가 추가된다.
`search`는 수집 없이 `state.db`와 저장된 Markdown만 읽는다. 제목·보낸 사람만으로 맞은 메일이 먼저, 본문에서만
맞은 메일이 뒤에 오고(각각 최신순), 본문 일치에는 앞뒤 60자 `snippet`이 붙는다(`--masked`면 빠짐).
`searched`는 찾아본 메일 수, `without_body`는 본문 파일이 없어 제목·보낸 사람으로만 찾은 메일 수다.

### 수신자 이름→이메일 해석 (resolve)

- compose/발송 지시에서 수신자가 이메일 주소가 아니라 **사람 이름**이면, 주소를 추측하지 말고 반드시 `resolve --name`으로 먼저 해석한다.
- 출력은 wrapper JSON 1객체: `candidates[]` 항목 = `{group, name, email, org}`, group은 `organization`(조직도)/`contacts`(개인 주소록)/`history`(수발신 이력)/`unknown`. 래퍼가 **`organization` > `contacts` > `history` > 목록에 없는 group** 순으로 정렬해 돌려주며, 서로 다른 주소의 개수를 `distinct_address_count` 와 `ambiguous` 로 함께 알려준다.
- 후보 판정 규칙 (fail-closed): **0건 → 주소를 지어내지 않고 cha에게 해석 실패를 보고**한다. **`ambiguous=false`(주소 1종) → 그 주소를 사용**한다 — 후보가 여럿이어도 주소가 하나면 선택할 것이 없다. **`ambiguous=true` → 정렬된 순서 그대로 후보를 cha에게 보여주고 선택을 기다린다** (자동 선택 금지).
- 최종 안전장치는 기존 compose owner-✅ 게이트다 — 현재 승인 스레드에 실제 주소가 그대로 표시되므로 소유자가 최종 확인한다.
- resolve는 읽기 전용이다: 브라우저 자동완성 조회만 수행하며 발송 트리거를 절대 호출하지 않는다.
- 웹메일 페이지가 load 이벤트를 못 받는 느린 구간에도 resolve는 발송과 같은 페이지 부팅 보정을 먼저 한다(2026-10-21). 로그인은 되는데 resolve만 exit 2(`auth_or_browser_error`)면 낡은 mailon 런타임인지부터 본다.

### 발송 모드 상태 보고 규칙 (추측 금지)

cha에게 메일 상태를 보고할 때, **발송 모드(full-go / read-go / no-go)는 절대 추측하지 말고 반드시 아래 권위 명령의 `effective=` 값으로만 보고**한다:

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py mode
```

출력 예: `MODE effective=full-go runtime=… repo=… consecutive_send_failures=0`.
- `effective=full-go` → 발송 가능.
- `effective=no-go` → 차단(승인 실발송 연속 2회 실패 또는 수동 강등; `mode-switch.jsonl`에 사유). 복구는 사람/오케스트레이터가 런타임 파일 삭제·재작성.
- `effective=read-go` → 읽기만.

mode 머신러리 설명("2회 실패→no-go", "둘 다 없으면 no-go 폴백")만 보고 상태를 단정하지 말 것 — 반드시 위 명령을 실행해 실제 `effective=`를 확인하고 그 값을 그대로 보고한다.


### 종료코드 (mailon → 래퍼 매핑)

| mailon | 의미 | 래퍼 동작 | 래퍼 exit |
|---:|---|---|---:|
| 0 | 성공 | 정상 payload | 0 |
| 1 | 설정 오류(env 누락) | `config_error` + 안내 | 1 |
| 2 | 로그인 오류(stderr 시그니처 `login_error`/`login_dom_ipt_id`) | `auth_error` + **재인증 안내** | 2 |
| 2 | 브라우저·페이지 오류(`browser_error`/`timeout`/`inbox_folder_uid_selector`/`cdp_timeout`/`browser_daemon_busy`/`operation_timeout`/`login_form_not_ready`/`command_timeout`/`page_script_error`/`retry_deadline`, 그리고 위 이름이 안 잡은 agent-browser 자신의 오류 줄 `agent_browser_error`(`stderr=✗ …`, 예: `Navigation failed: net::ERR_TIMED_OUT`)) | `browser_error` + 브라우저 점검 안내(재인증·비밀번호 경로 금지) | 2 |
| 2 | 가릴 시그니처 없음(`login_not_left` 포함). 단 `list --sync` 가 그 실행에서 느린 페이지를 본 뒤(`slow_page_seen`)라면 `login_not_left` 밖은 `browser_error` | `auth_or_browser_error` + **둘 중 하나로 단정하지 않는** 안내 | 2 |
| 3 | sync 구조 실패 | state.db 로컬 폴백(가능 시 exit 0 + 폴백 표기, 불가 시 3). `sync.failure_signature` 는 exit 2 와 같은 분류로 읽어 `mail-sync-watch` 가 브라우저 쪽(받은메일함 folderUid 못 찾음·느린 페이지 재시도 시간 초과 등)이면 `error_code=browser_error` 를 싣는다(느린 사이트 한 시간 유예) | 0/3 |
| 10/11 | Windows 런처 사전점검(리눅스 미발생) | `environment_error` | 6 |
| — | uid 없음/DB 비어있음 | `not_found` | 5 |
| — | 서브프로세스 타임아웃 | `timeout` + 잔여 chrome 정리 안내 | 7 |

주의: **20은 종료코드가 아니라 수집 계약의 페이지 크기**(20건/page, 최대
500 page — mailon/scraper.py PAGE_SIZE)다.

## 본문 보여주기

소유자가 "본문 보여줘"라고 하면 요약 대신 다음 읽기 전용 명령을 사용한다.

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py get <uid> --body
```

- 출력된 렌더 청크를 **순서대로 그대로 붙여 넣는다. 다시 요약하거나 문장을 고치지 않는다.** 여러 청크이면 각 `(i/n)` 접미까지 한 Discord 메시지로 보낸다(접미 포함 최대 1,900자). 청크 사이의 빈 줄은 구분용이며 재결합해 한 메시지로 보내지 않는다.
- 제목·보낸 사람·받는 사람/참조·날짜·첨부 건수는 불릿 헤더, 본문은 빈 줄 한 줄로 정돈된다. 목록·표·링크 Markdown은 유지하고, 한 메시지보다 긴 문단만 줄/낱말/글자 순으로 나눈다.
- 인용 원문은 기본적으로 마지막 한 줄의 생략 줄 수로 접는다. 소유자가 인용까지 요청하면 `--full`을 붙인다. 서명 구분자(`--`)와 영문·국문 면책문은 한 줄로 줄인다. 서명까지 가공 없는 원문이 필요하면 `--raw`로 wrapper가 공개한 본문 문자열을 그대로 받는다(청크 분할 없음).
- **노출 범위는 기존 wrapper와 같다.** 공개·QA 표면에서는 기존처럼 `--masked`를 사용한다. 이 경우 `--raw`·`--full`도 마스킹을 풀지 않으며 기존 해시·바이트 수 JSON이 그대로 나온다. 본문 파일이 없으면 렌더에는 그 안내가 표시되고, 조회 실패는 기존 오류·종료코드를 유지한다.
- `mail_wrapper.py get`의 JSON 계약은 그대로다. 사람이 읽을 본문에는 위 triage 명령을 쓰고, 기계가 소비하는 조회에는 기존 wrapper 명령을 유지한다. `get`은 읽기 전용으로 배포 사본의 변경 명령 가드 대상이 아니다.

## W4-2 triage 파이프라인 (`scripts/triage_cli.py`)

두 개의 루프와 현재 정책의 승인 스레드에서 확정하는 소유자 지시 기반 회신·compose 초안 플로우로 운영된다.

### 1. 승인 및 발송 루프 (watch cron 주기)
사용자 타이머 `mail-triage-watch`(no_agent, 2026-10-18 P2 바로 전환으로 Hermes cron 에서 옮김 — Hermes 잡은 일시정지로 남는다)가 `watch`를 돌린다. 이 루프는 **자동으로 초안을 생성하지 않으며**, 오직 다음 작업만 수행한다:
- 아직 게시되지 않은 대기 중인 초안을 draft 레코드에 바인딩된 채널에 게시한다. 새 회신·compose 초안은 `approval_surface.py`가 정한 표면에 **요청 하나당 스레드 하나**를 열어 게시한다 — 스레드 이름은 `메일 회신 · <제목>` / `메일 발신 · <제목>`이고, 지시가 승인 채널에서 왔고 `--origin-message-id`가 전달됐으면 그 지시 메시지에 스레드를 단다. 그 스레드 id는 draft 레코드의 `approval_thread_id`(승인 해시 밖)로 남아 결과 통지가 같은 자리로 돌아온다.
- 게시된 승인 메시지의 ✅(확정) / ⛔(취소) 리액션을 확인하고 처리한다. ⛔ 는 초안을 지우지 않고 `status=cancelled`(누른 사람·시각)로 남기며 카드 글을 「⛔ 취소됨」으로 고친다 — 그 뒤 `card-withdraw` 는 「상태=cancelled (형이 ⛔로 이미 취소한 카드, 거둘 것 없음)」으로 답하고, 같은 메일의 새 초안은 막지 않는다(2026-12-11). 현재 정책에서 폐지된 표면에 남은 미결정 초안은 옛 메시지를 삭제한 뒤 `expired`로 종결하며, 승인·발송으로 간주하지 않는다. 그 카드의 스레드에는 「💤 카드 만료 … 승인 방식이 바뀌어 만료, 다시 올려 달라고 해 주세요」 결과 한 줄이 남는다(조용한 만료 없음, 2026-11-27). 이미 누른 소유자 결정은 항상 먼저 처리한다.
- 승인된 초안의 실제 메일 발송.

### 1b. 10분마다 수집 (매일 07:00~24:00 KST)
cron `mail-sync-watch`(`*/10 7-23 * * *`, no_agent, 2026-10-19 — 형 "매 분마다 갱신" 요청에 리드가 10분으로 정함: 한 번에 중앙값 61초·매번 새 로그인이라 1분은 하루 1,440번 로그인)가 `mail_wrapper.py list --sync --limit 50` 을 실행해 새 기관메일을 `state.db` 에 저장한다(발송 없음, 읽음 표시 복원은 선택). 릴리스 스위치 `mail-user-folders`(기본 꺼짐, 노드 표식 `~/.hermes/mail-user-folders.mode`)가 켜지면 `--user-folders`를 붙여 웹메일 규칙으로 바로 사용자 폴더에 들어간 최근 7일 메일도 수집하고, 다이제스트·분류도 그 메일을 받은편지함 메일처럼 읽는다(꺼져 있으면 지금 그대로 받은편지함만). 유돌 게이트 `mail-sync --all-folders [--since-days 1~31]`은 같은 범위·제외 규칙으로 지금 한 번 수집한다([소개](../../docs/기능소개/기관메일-사용자-폴더-수집.md)). 수집은 한 번에 하나만 돈다(`~/.local/state/autophagy/mail-sync.lock`, 바쁘면 그 틱은 건너뜀). 실패한 틱은 다음 틱이 다시 시도한다. 수집이 3회 연속 실패하거나(`MAIL_SYNC_ALERT_AFTER`) 성공했는데 **평일 09~20시 틱에서** 새 메일 0건이 36회(약 6시간) 이어지면(`MAIL_SYNC_QUIET_AFTER`, 저녁·주말 틱은 세지 않음) 한 번 알리고, 회복 시 한 번 더 알린다. 형이 "메일 왔어?"처럼 지금 확인을 원하면 유돌이 게이트 `mail-sync`(형 메시지 근거 필수, 돌고 있는 수집이 있으면 기다림)로 한 번 수집한 뒤 `mail-list` 로 읽는다. 사용자가 "메일이 안 들어온다"고 하면 이 알림 상태(`~/.hermes/watch-failure/mail-sync-watch.json`)와 `mail_wrapper.py status` 의 마지막 run 을 먼저 본다. 상세: [소개](../../docs/기능소개/기관메일-10분-수집과-지금-수집.md)

### 1c. 다이제스트 실패 → 수리 티켓 (매일 09:10 KST, 사용자 타이머)
`mail-triage-repair-daily`(`40 9,13,19 * * *` — 다이제스트마다 40분 뒤, no_agent, `runner=systemd`)가 `mail_digest_repair_watch.py` 를 돌린다. 지난번 이후의 분류 실패(`classification_failed`)·`(요약 실패)`·`DIGEST-FAIL stage=… code=…`·트리아지 워처 실패를 종류마다 수리 티켓 하나로 올린다(`repair_cli.py manual`, 메일 제목·주소·본문 비노출, 자동 수리 없음). 같은 종류의 재발은 같은 카드의 재발로 센다. 실패하면 `MAIL-DIGEST-REPAIR-FAIL` 줄에 `repair_cli` 가 가려 남긴 이유(예: 수리 기록을 읽지 못함)를 함께 싣는다. 2026-10-02 노드에 손으로 넣은 에이전트 모드 잡을 대신하며, 그 Hermes 잡은 지우지 않고 일시정지된다. 상세: [소개](../../docs/기능소개/정기-작업-사용자-타이머-이전.md)

### 2. 다이제스트 루프 (매일 09:00·13:00·19:00 KST)
사용자 타이머 `mail-daily-digest`(`0 9,13,19 * * *` KST, no_agent, 출력은 예전처럼 Discord 홈 채널)가 `digest`를 실행한다(2026-10-30 소유자 지시 "9시, 1시, 7시 총 3번"). 한 번에 보는 메일은 앞선 어느 다이제스트에도 없던 메일뿐이라(`digest_items` uid 기준) 13:00 은 09:00 뒤에 온 메일만, 19:00 은 13:00 뒤에 온 메일만 보이고, 일정 초안도 그 메일에서만 나온다. 그날 첫 실행만 「신규 메일 없음」을 알리고, 뒤 실행이 비면 기록만 남기고 조용하다. 뒤 실행이 이미 열린 그날 스레드에 메일을 하나 이상 덧붙이면 채널에 `📬 다이제스트에 N건 추가됨 (스레드 링크)` 한 줄을 올린다(2026-11-12 소유자 Q40 "한 줄 올리게 해"). 이 줄은 기록 뒤에 올리므로, 못 올려도 `DIGEST-ADDED-LINE-FAIL` 한 줄만 남고 메일은 다시 나오지 않는다.
- **하루 한 승인 스레드 (2026-10-16, 소유자 결정 Q187)**: 다이제스트는 그날의 **표준 승인 스레드**다. 채널에는 다른 승인과 같은 큰 제목의 다이제스트 안내(`## 📬 기관메일 · 다이제스트 MM-DD` + 기다리는 카드마다 제목·링크, 없으면 `승인 대기 없음` — 카드가 바뀌면 감시 틱이 그 글을 고침, 2026-12-20 형 "앞으로 링크도 같이 줘")가 서고, 스레드 이름도 같은 규칙(`🔔 📬 다이제스트 MM-DD`)이다. 그날 세 번의 실행이 모두 이 스레드에 이어지며, 실행마다 소개 한 통(맨 위 `## 📬 HH:MM 다이제스트 · 신규 N건`, 회신 필요·일정·예산 수와 사용법) 뒤에 메일 카드가 이어진다. 그 메일의 **일정 카드**가 다른 스레드를 열지 않고 **그 메일 카드 아래 답글**로 같은 스레드에 서므로 형은 그 자리에서 ✅/⛔ 한다. 결과도 그 카드 아래 답글이고 스레드는 항목별로 닫히지 않는다(초안이 다이제스트 것인지는 상태 파일이 아니라 "지시 채널 = 승인 스레드" 구조로 판정하므로, 상태 파일을 못 읽어도 결과가 스레드를 닫지 않는다). 단, 그 메일 카드의 📄·✍️ 나 카드 답장으로 회신 초안을 만들면 그 메일은 **자기 스레드**로 간다(아래 「다이제스트 반응 📄·✍️」, 2026-11-16) — 그 뒤의 전문·초안·승인 카드·결과는 그 메일 스레드에 있고, 메일 카드 아래엔 그 스레드 링크 한 줄만 남는다. 같은 스레드에 120초 안에 도착하는 리마인더는 메일·캘린더 어느 쪽이 보냈든 **한 메시지**에 줄로 붙는다(`digest_thread.post_reminder` — 먼저 올린 메시지를 편집, 편집 실패면 새 메시지). 결정이 남아 있으면 스레드 이름 앞에 `🔔 ` 가 붙고, 남은 결정이 0이고 다음 다이제스트가 열렸으면 `✅ ` + 아카이브(`mail-triage-watch` 틱마다 mail-mode 와 무관하게 `triage_digest_thread.settle`, 캘린더 미결 수를 모르면 아무것도 바꾸지 않는다, 닫을 때 이름은 저장된 원래 이름에 `✅ 완료 · ` 만 붙는다). 날짜별 바인딩은 `~/.hermes/digest-threads/<날짜>.json`(0600, `automation/interop/digest_thread.py`)이고 메일·캘린더가 같은 파일을 잠금 아래 쓴다. 다이제스트 밖에서 시킨 회신·일정은 예전처럼 요청별 스레드다. 승인 카드 본문·해시·리액션 판정은 바뀌지 않는다.
- **스레드를 열 수 없을 때(옛 배치)**: 마지막 다이제스트 이후 수신된 메일을 채널에는 머리글 메시지(건수·회신 방법) **하나만** 올리고, 메일별 카드는 그 머리글에 단 스레드 안에 **메일 1건 = Discord 메시지 1건**으로 보낸다(2026-10-08 소유자 지시 — 글자 수 청크가 카드를 중간에서 자르던 문제). 스레드는 공용 `origin_notice.resolve_thread_id` 로 열며, 열 수 없으면(DM 폴백 등) `DIGEST-THREAD-FAIL` 마커 후 같은 채널에 이어 올린다. 머리글은 ✅ 를 요청하지 않는다 — 초안의 승인은 그 초안의 정식 승인 카드로만 받는다(「승인 경로 완결 규칙」). 카드는 `### N. 제목` → `-# 📄 누르면 전문 · ✍️ 누르면 회신 초안 · ↩️ 답장하면 지시대로 초안 · 회신 키 \`MMDD-HHMM-N\``(봇이 카드마다 📄·✍️ 반응을 미리 단다 — §3 「다이제스트 반응」) → 배지 → 인용문 요약 → `수신 시각 · 발신 <이름>` → `참조 A, B, C 외 N명` 순서다. 이름은 헤더의 따옴표·역슬래시 이스케이프와 RFC 2047 인코딩을 한 번만 풀어 보여 주고(`scripts/mail_contacts.py`), 이름이 없을 때만 주소를 쓴다. 참조에서 소유자 자신은 빠진다. UID·발신 해시는 화면에 없고 `digest_items`(회신 키·Discord 메시지 id 포함)에만 있다. 실제 발신자·Cc는 소유자 DM projection에만 포함되고 저장 row에는 남지 않는다. 배지는 중요도와 속성에 따라 한글·이모지(🔴 중요/🔵 일반/🗑️ 스팸, ↩️ 회신 필요, 📅 일정, 💳 예산, 👀 참조(CC))로 표시된다.
- **DM 전송**: 메시지마다 `dm_owner` 를 한 번씩 부른다(제목 200자·요약 1,200자에서 잘라 메시지가 2,000자를 넘지 않는다). 공유 interop 전송기(DiscordTransport)가 순서를 보장하고 429 Retry-After 에 대응한다. 다이제스트 등 `dm_owner`를 쓰는 모든 표면에 동일 적용. 발송/취소 **결과 통지**는 그 요청의 승인 스레드(`approval_thread_id`)로 게시되며, 없으면 origin 바인딩의 원 채널 스레드로 간다(§4).
- **동기화 폴백**: mailon 동기화(`list --sync`) 실패 시 로컬 `state.db` 기준으로 폴백 발송하며, DM 최상단에 "⚠️ mailon 동기화 실패 — 로컬 DB 기준 (재인증 필요할 수 있음)" 경고를 부착한다. `--no-sync` 명시 실행의 실패는 폴백 없이 fail-closed.
- **실패 처리**: 모든 digest 실패(빌드 단계 LLM 실패, DM 전송 실패)는 기록 없이 단일 행·레닥션된 구조화 마커 `DIGEST-FAIL stage=<build|deliver|runner> retry_safe=<true|false> code=<...>`로 종료하며(주소·본문·토큰 미포함), 다음 tick에 재시도한다(DM-first/record-after 불변식 유지 — cursor는 전달 성공 후에만 기록). 워처는 `retry_safe=true` 마커만 인틱 재시도한다(전달 실패는 일부 청크가 이미 나갔을 수 있어 `retry_safe=false`). cron은 `--deliver discord`로 등록되어, no-agent 스크립트의 **stdout**(성공=빈 stdout=무음, 실패=마커 1행+exit 1)이 소유자 DM으로 전달된다 — `--deliver local`(전달 대상 0개)이었던 2026-07-31에는 실패가 소유자에게 도달하지 못했다.
- **항목 단위 fail-open (분류)**: 한 메일의 분류 LLM 호출이 실패(모델 timeout 또는 파싱 불가한 비-JSON 응답)해도 다이제스트 전체가 중단되지 않는다. 해당 항목은 보수적으로 `🔴 중요` + `⚠️ 분류 실패` 배지로 표면화되고(플래그는 모두 미부여 — 조작된 판정으로 캘린더 초안을 위임하지 않음), 나머지 메일은 정상 전달·기록된다. 요약 실패가 `(요약 실패)` fallback으로 항목을 유지하는 것과 동일한 취지이며, 요약도 분류와 같이 **1회 재시도**한 뒤에야 fallback으로 내려간다 — 재시도까지 실패한 건은 `llm-calls.jsonl`에 `purpose=digest_summary_failed` 한 줄로 예외 클래스와 레닥션·클립된 메시지, 불투명 uid만 남겨(제목·발신자·본문·주소 등 메일 내용은 절대 기록하지 않음) no-agent cron이 stderr를 버려도 원인을 추적할 수 있게 한다. 분류도 재시도 소진 시 `purpose=classify_failed`로 같은 방식으로 기록한다. (분류가 파싱은 되나 bool을 문자열로 준 경우 `"false"`가 참으로 새는 버그도 함께 차단 — `_json_bool` 엄격 파싱.)
- **티어 불가 = fail closed (2026-09-04 공급자 이관)**: 모델 경로는 공유 Codex OAuth 클라이언트(`automation/codex_llm.py`, provider `openai-codex`) 하나뿐이다. 자격 증명 없음·쿼터·전송 실패는 `LlmUnavailableError`로 구분되며, **강등할 티어가 없으므로 강등하지 않는다** — 그 단계는 재시도하지 않고(사고 당시 재시도 폭주 방지) 틱 전체가 `DIGEST-FAIL stage=build retry_safe=false code=codex_unavailable` 마커 한 줄로 종료한다. DM도 저장도 하지 않으므로 메일은 다음 틱에 그대로 남고, 원인은 `llm-calls.jsonl`의 `purpose=classify_failed`(마스킹) 한 줄로 남는다. 개별 요청 실패(1회성 rc≠0·파싱 불가)는 기존 항목 단위 fail-open 그대로다. 2026-09-03 은퇴한 2차 티어로의 강등 폴백(`fallback_from` 표식과 `⚠️ 티어 사용 불가` 알림 줄)은 그 티어와 함께 제거되었다.
- 일정 예약이 필요한 메일은 이 단계에서 캘린더 스킬에 `--digest-day`를 전달해 초안 생성과 승인 카드 게시까지 위임된다. 릴리스로 배치된 `~/.hermes/mail-schedule-all-day.mode`가 `on`이면 분류기가 날짜만 있는 일정(평가일·제출 마감)도 일정 문장으로 돌려주고, 캘린더에 `CALENDAR_ALL_DAY_UNDATED=1`을 넘겨 종일 초안으로 만든다(줄: `11/18(수) 종일` — 캘린더가 `DIGEST-CARD`에 날짜형 `start=YYYY-MM-DD`를 줄 때만). 표식 부재·`off`는 지금과 같고 깨진 표식은 꺼짐으로 다룬다([소개](../../docs/기능소개/메일-날짜만-일정-종일-초안.md)). **위임 실패는 원인별로 구분해 보고한다** — 내부 노트(저장·로그용 코드)가 `calendar-unavailable`(배포본 없음) · `calendar-refused`(rc=1 게이트 거부) · `calendar-unparsed`(rc=2 일정 문장 해석 불가) · `calendar-misconfigured`(rc=3 설정·피어 레지스트리 등) · `calendar-routing`(rc=4 단독 일정이 아님 — coordination/되묻기) · `calendar-ambiguous`(rc=5 되묻기) · `calendar-exec-failed`(rc=6) · `calendar-timeout` · `calendar-spawn-failed` · 계약 밖 종료코드는 `calendar-failed-rc<N>` 중 하나가 된다. **카드에는 이 코드가 아니라 한국어 안내가 보인다(2026-10-17 소유자 지시, 1.16.1)**: 날짜가 아직 정해지지 않은 메일(`calendar-ambiguous`·`calendar-unparsed`)은 `🗓️ 일정 예정 · 날짜 미정 — 날짜가 정해지면 그때 등록`, 조율 일정(`calendar-routing`)은 `🗓️ 일정 예정 · 다른 사람과 조율할 일정이라 초안을 만들지 않음`, 나머지 실패는 `🗓️ 일정 초안을 만들지 못함 · <한국어 이유>`(모르는 코드는 `알 수 없는 오류`)다. 날짜 미정 메일에 후보 날짜나 일정 카드를 미리 만들지 않는다 — 날짜가 나오는 다음 메일이 그때 일정을 등록한다. 매핑은 `triage_digest._SCHEDULE_CAUSE_KO` 하나다. 자식 CLI의 stderr는 카드가 아니라 운영 로그 한 줄(`CAL-FAIL uid=<마스킹> rc=… cause=… stderr=…`, 개행 제거·200자 클립)로만 나가고, 캘린더 CLI가 느리거나(timeout) 실행되지 않아도 그 항목만 잃고 다이제스트는 계속된다(항목 단위 fail-open).
- **일정 줄은 승인 카드로 바로 간다(2026-10-16 소유자 지시)**: 위임이 성공하면 카드의 줄은 해시 대신 `🗓️ 일정 초안 → [승인 카드](<카드 메시지 링크>) · 10/19(월) 13:30–14:30 제목` 이다. 2026-10-16(Q187)부터는 메일 카드를 먼저 올리고 캘린더 CLI 가 그 카드 아래 답글로 일정 카드를 게시한 뒤(`CALENDAR_DIGEST_REPLY_TO`·`_CHANNEL` 환경변수, 옛 캘린더는 무시) `DIGEST-CARD draft=… url=… start=… end=… summary=…` 한 줄을 내고, 다이제스트가 메일 카드를 **편집**해 이 줄을 싣는다(편집 실패는 `DIGEST-CARD-EDIT-FAIL`, 카드는 남는다). 링크 좌표가 없거나(옛 캘린더 배포본, 좌표 결손) 형식이 맞지 않으면 링크를 지어내지 않고 `승인 카드는 그날 「캘린더 · 다이제스트」 스레드` 로 스레드를 가리킨다. 위 실패 원인 노트(`calendar-refused` 등)는 그대로 원인을 보인다.
- 다이제스트 게시일(KST)마다 승인 스레드 하나에 일정별 카드를 묶는다. 미결 중복·정정은 최신 카드로 교체하고 이미 결정한 일정은 다시 묻지 않는다. 게시 실패는 소유자 통지를 시도하고 다음 감시 틱에 재시도하며, 실행·취소 결과는 원래 카드 아래 답글로 남긴다.
- **참조(CC) 수신 메일**: cha가 To가 아닌 Cc로만 수신한 메일은 회신 대상이 아니다
  (frontmatter `to:`/`cc:`를 `MAILON_ID`와 대조 — `scripts/triage_recipient.py`).
  파이프라인은 `reply_needed`를 자동 억제하고 flags에 `cc`를 표기하며
  자동 회신 초안을 만들지 않는다(`cc-no-reply`). 판별 불가 시에는 기존 동작 유지(fail-open).
  **대화형 요약/보고에서도** `cc` 플래그 메일은 '회신 필요'가 아닌 '참조(CC)' 항목으로 묶어 제시한다.
- **대량 공지**: To 수신 메일이라도 no-reply 계열 발신자와 뉴스레터/대량배포/수신거부 신호가 함께 있으면 `reply_needed`를 억제한다. 이 판정은 Cc-only 판정과 독립적이며 Cc 배지를 덮어쓰지 않는다.
- **이미 회신한 메일 (2026-10-15 소유자 지시)**: 다이제스트는 `회신 필요`를 달기 전에 `state.db` 의 보낸메일함(`mail_wrapper.py list --all-folders` 중 `folder=sent`, 최근 300행)을 본다. 받은 뒤에 보낸 메일 가운데 제목이 같고(`Re:`·`FW:`·`[RE]`·`회신:` 접두어 제외) 그 메일 발신자 주소가 To/Cc 에 있는 것이 있으면 `회신 필요` 대신 `📤 회신함 · MM-DD HH:MM`(KST, 가장 이른 회신)을 단다(`triage_recipient.reply_candidates`·`addressed_to`, `triage_digest._owner_replied_at`). 그 카드 제목 앞에는 `✅ 회신 완료(MM-DD HH:MM)`(시각을 못 읽으면 `✅ 회신 완료`)를 붙이고, 다이제스트 머리 줄은 `신규 N건` 대신 `할 일 N건 / 회신 완료 M건`으로 나눈다(2026-11-14 형 지시, `triage_digest._replied_mark`·`_work_counts`). 새 메일이 없는 다이제스트는 예전처럼 `신규 0건`·`신규 메일 없음`이다. 보낸메일 조회가 실패하거나 후보 본문을 못 읽으면 `회신 필요`를 그대로 둔다(fail-open, stderr `DIGEST-SENT-LOOKUP-FAIL`). 보낸메일함은 평일 매시 수집과 다이제스트 동기화가 함께 채운다.
- **나중에 한 회신·처리 (2026-12-11)**: 다이제스트는 실행마다(09·13·19시) 최근 7일 카드 가운데 아직 `회신 필요`인 것을 같은 판정으로 보낸메일함과 다시 대조해, 그 뒤에 답한 메일의 카드를 그 자리에서 `✅ 회신 완료(MM-DD HH:MM)`·`📤 회신함 · MM-DD HH:MM` 으로 고친다(`triage_digest.recheck_replies`, 카드를 고친 뒤에 장부 `digest_items.replied_at` 기록 — 고치기가 실패하면 다음 실행이 다시 한다, stderr `DIGEST-RECHECK-FAIL`). 자기 회신 없이 처리한 메일(첨부를 다른 회신에 쓰는 등)은 보낸메일 판정이 못 보므로, 에이전트가 카드의 회신 키로 `python3 triage_cli.py digest-handled --key <회신 키> --by <행위자>` 를 부르면 카드 제목이 `✅ 처리됨` 으로 바뀌고 장부에 `handled_at`·`handled_by` 가 남는다(이미 회신 완료·처리됨이거나 회신 필요가 아닌 카드는 `status=unchanged`, 게시된 카드가 없어 장부만 적었으면 `status=ledger-only`, 없는 키는 exit 3, 빈 `--by` 는 exit 2, mail-mode no-go 는 exit 3). 다이제스트 실행과 이 명령은 카드 하나마다 같은 잠금(장부 옆 `<db>.card-mark.lock`) 안에서 표시를 다시 읽고 고친다. 지난 날 스레드가 보관돼 있으면 잠깐 열어 고친 뒤 다시 보관한다(`triage_confirm.edit_card`). 짱돌은 유돌 게이트 `digest-handled <회신 키>`(행위자 짱돌 고정)로 부르고 장부는 `digest-items [--run <n>]`로 읽는다. 카드 ✅ 반응은 승인 표시라 쓰지 않는다. 새 글은 올리지 않고 카드만 고친다.
- **카드의 시각 (2026-12-09)**: 카드의 `수신 MM-DD HH:MM`·`📤 회신함 · MM-DD HH:MM`·`✅ 회신 완료(MM-DD HH:MM)` 는 한국 시각이다. MailOn 이 시간대 없이 메일 호스트의 현지 시각으로 저장한 `recv_date`(보낸메일함 행 포함)는 그 호스트 시각으로 읽고, 시간대가 적힌 값은 적힌 대로 읽는다(`triage_digest._kst_stamp`, 인용 머리말 `mail_quote` 와 같은 규칙). 그 전에는 시간대 없는 값을 UTC 로 읽어 한국 시간대 노드에서 두 시각이 9시간 늦게 보였다.
- `scripts/mail_search.py`는 제목·발신자·본문·스레드·첨부파일의 순수 읽기 점수와 To/Cc 역할, `mass_notice`/`direct_inquiry` 접촉 유형을 계산하며 외부효과나 저장을 수행하지 않는다.

### 3. 소유자 지시 기반 초안 생성
게이트웨이가 없어도 `mail-digest-reactions` 사용자 타이머(`every 20s`)가
`mail_triage_watch.py --digest-reactions-only`와 같은 반응 전용 경로를 실행한다.
최근 3일 카드 최대 20장씩 순환하고 429는 다음 틱을 미룬다. 2분 전체 틱과 동일 claim을 쓴다.
**메일별 답장 (2026-10-08, 소유자 지시)**: cha 가 다이제스트 스레드의 메일 메시지에 Discord **답장(Reply)** 을 달면 메시지 앞에 `[Replying to: "### N. … 회신 키 MMDD-HHMM-N …"]` 가 붙어 온다. 그러면 번호 변환 없이 그 회신 키로 바로 실행한다:

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py reply-request --key <회신 키> --author-id <답장한 사용자 id> --instruction "<답장 본문>" [--reply-all]
```

- 답장 본문이 곳 회신 요지다. 내부에서 아래 `draft` 와 **같은 초안·승인 카드 경로**를 타므로 발송은 여전히 승인 스레드 카드의 ✅ 뒤 `watch` 가 한다. 답장에는 출력의 `APPROVAL-THREAD … url=` 링크를 싣는다.
- 소유자가 아닌 사람의 답장은 `REPLY-REQUEST-IGNORED not-owner`(exit 2)로 무시된다. 모르는 키는 `REPLY-REQUEST-UNKNOWN`(exit 3) — 키를 지어내지 말고 아래 번호 경로로 간다.
- 같은 메일에 초안이 이미 있으면 `초안이 이미 있음`(exit 2)으로 막히고, 두 답장이 동시에 와도 잠금 아래에서 하나만 초안이 된다. 다시 쓰는 절차는 `draft` 의 중복 거부와 같다(이전 초안 폐기 후 재요청).

**다이제스트 반응 📄·✍️ (2026-10-16, 소유자 지시)**: 다이제스트가 메일 카드를 올릴 때 봇이 카드마다 📄·✍️ 를 미리 단다. cha 가 누르면 게이트웨이가 기존 Discord 연결에서 그 반응을 바로 듣고(`automation/interop/digest_reaction_listener.py`, 2026-10-17) `triage_cli digest-react --message-id <카드>` 로 그 카드만 몇 초 안에 처리한다. 기존 `mail-triage-watch` 틱(`watch`, 2분)은 게이트웨이가 놓친 반응(재시작 중 등)의 안전망이다. 둘 다 그 카드의 **소유자(비봇) 반응만** 다시 읽어 카드·동작당 한 번 실행한다(`scripts/digest_reaction_actions.py`, 상태 `digest_actions` 표 — 같은 claim 이라 둘이 겹쳐도 한 번). 에이전트가 할 일은 없다 — 반응은 게이트웨이 리스너와 워처만 읽는다.
- **메일마다 자기 스레드 (2026-11-16, 소유자 지시 "다이제스트에서 전문 확인 및 초안 작성 누르면 별도 스레드로 진행되게 해")**: 한 메일에서 처음 📄 나 ✍️ 를 누르면 그 메일 하나만의 스레드(`🔄 ✉️ <제목>`, 첫 줄 `## ✉️ 메일 · <제목>`)를 다이제스트 스레드의 부모 채널에 공용 `origin_notice.resolve_thread_id` 로 열고(`triage_digest_thread.mail_thread`, 상태 `digest_mail_threads` 표 — 메일 uid 하나에 스레드 하나), 메일 카드 아래엔 `🧵 전문·회신 초안은 이 메일 스레드에서 이어집니다.` 링크 한 줄만 단다. 그 메일의 전문·쓰는 중 안내·초안 미리보기·질문·⚠️ 안내·**회신 승인 카드**(`triage_binding` 이 그 메일의 회신을 이 스레드에 묶는다)·결과가 모두 그 스레드에 간다. 같은 메일을 다시 누르면(어느 반응이든) 새로 열지 않고 링크 한 줄을 다시 단다. 📄·✍️ 를 누르기 전에 형이 그 메일 카드에 답장으로 초안을 요청해도 같은 메일 스레드가 열리고 승인 카드가 거기 올라간다(카드는 처음부터 제자리라 나중에 옮기지 않는다). 이전 판이 다이제스트에 이미 올린 카드는 닫거나 고치지 않고, 메일 스레드의 미리보기가 그 카드를 가리킨다. 승인 카드가 올라오면 스레드 이름이 🔔, 결과가 나면 ✅/⛔ 로 바뀐다(이름 바꾸기가 429 면 카드는 그대로 올라가고 다음 틱이 이름을 맞춘다).
- 📄 → 그 메일 스레드에 전문과 첨부 이름을 2,000자 아래로 나눠 올린다. 기존 단계 기록과 claim은 중복·부분 전송 재시도를 막는다(이전 판이 카드 답글로 올린 기록은 그대로 재생). 읽기만 하며 외부 발송은 없다.
- ✍️ → 먼저 `✍️ 회신 초안을 쓰고 있습니다…` 한 줄을 그 메일 스레드에 올리고(첫 시도만), 위 `draft` 와 같은 경로로 회신 초안을 만들어 정식 승인 카드를 같은 스레드에 올린 뒤 초안 미리보기와 승인 카드 링크를 남긴다. **보내지 않는다** — 발송은 그 승인 카드의 ✅ 뒤 `watch` 가 한다. 이미 초안이 있으면 새로 쓰지 않고 그 초안을 다시 보여 준다. 형이 정해야 할 값이 있으면 카드 대신 질문 한 통을 그 메일 스레드에 올린다(위 3, 그 질문에 답장하면 다음 지시가 된다). 지시를 담고 싶으면 반응 대신 답장(위)을 쓴다.
- 실패는 `DIGEST-REACTION-FAIL`(stderr) 후 다음 틱에 최대 3회 재시도하고(3번째 실패는 ⚠️ 한 줄 — 메일 스레드가 열렸으면 거기, 아니면 카드 아래), 전문 일부가 이미 올라간 뒤의 실패는 되풀이하지 않는다. 최근 3일 다이제스트 카드만 본다. 이 기능 이전에 올라간 카드에는 반응이 없다.

번호로 지시하면(예: "3번 메일, 참석 가능하다고 회신해줘"), 에이전트는 다음 절차를 따른다:
1. `digest-items` 명령으로 번호(N)를 실제 `uid`로 변환한다.
2. `draft --uid <uid> --instruction "<지시문>" [--reply-all]` 명령을 실행하여 초안을 생성하고 현재 mail-reply 승인 스레드에 게시한다. 답장에는 출력의 `APPROVAL-THREAD … url=` 링크를 그대로 싣는다(§4-2).
3. 초안은 `prompts/reply-draft-v3.md`를 사용하며, 항상 승인된 Codex OAuth 티어에서 생성된다. **빈칸 없는 초안 (2026-11-11, 소유자 지시)**: 자기소개·맺음의 이름은 노드의 `MAIL_OWNER_NAME`(없으면 `~/.env.secrets`), 바깥 상대 인사의 소속은 `MAIL_OWNER_EMPLOYER`로 채운다(소속이 없으면 이름만, 이름이 없으면 자기소개·이름 줄 없이). 모델이 형만 정할 수 있는 값(참석 여부 등)을 `questions`로 돌려주거나 본문에 `[… 확인 필요]`·`[이름]`·`<owner-…>` 같은 빈칸이 남으면(`triage_core.unfilled_blanks`) 초안·승인 카드를 만들지 않는다. 다이제스트 카드에서 온 요청이면 그 메일 스레드(없으면 그 카드 답글)에 질문(회신 키 포함)을 올리고, 그 밖에서는 출력의 `DRAFT-QUESTION`·`QUESTION <질문>` 줄을 보고 에이전트가 형에게 물는다(exit 0, 처리 기록 없음). 형의 답은 다음 `reply-request`/`draft --instruction`의 지시가 된다. `compose`·Gmail 답장도 본문에 빈칸이 있으면 `MAIL-BODY-BLANK`(exit 2)로 카드를 올리지 않는다 — 값을 형에게 먼저 물어 채운 본문으로 다시 요청한다([소개](../../docs/기능소개/메일-회신-빈칸-대신-질문.md)). 릴리스로 배치된 `~/.hermes/mail-reply-closing.mode`가 `omit`이면 맺음말(`감사합니다.`·`<owner-name> 올림`) 없이 요청 문장에서 끝나는 초안을 만든다(서명은 발송 계정이 붙인다). 표식 부재·`keep`은 기존 맺음, 깨진 표식은 초안 거부([소개](../../docs/기능소개/메일-회신-맺음말-빼기.md)).
4. **원문 인용 (2026-09-01, 소유자 지시)**: 발송 본문은 메일 클라이언트의 회신처럼 `<회신문>` + 빈 줄 + `-----원본 메시지-----` 헤더(보낸 사람·보낸 날짜·받는 사람·참조·제목) + 원문 본문이다(`scripts/mail_quote.py`, 원문은 20,000자에서 절단 마커). vendor mailon 에는 답장 명령이 없어 새 메일 compose 로 나가므로, 인용이 없으면 상대는 무엇에 대한 답인지 알 수 없다. draft 레코드의 `body` 는 소유자가 검토하는 회신문만이고 인용은 `quote` 필드·동결 argv 에 들어가 승인 해시에 함께 바인딩된다. 승인 메시지는 인용을 덤프하지 않고 `- 원문 인용: 포함` 한 줄로만 알린다(Discord 2,000자 한도). 엔티티 프리플라이트는 회신문만 정규화해 되돌려주므로 인용은 발송 직전 실행 경계(`scripts/mail_preflight.py`)에서 회신문 아래에 다시 붙인다 — 2026-09-03 전달 메일이 원문 없이 회신문만 발송된 사고가 그 이유다.
   **서식 (2026-10-19, #119 · v2.6.6 기본 꺼짐)**: 릴리스로 배치된 `~/.hermes/mail-html-reply.mode`가 `on`일 때만 새 초안에 `--body-html`을 함께 동결한다. 꺼짐·표식 부재에서는 기존 평문 `--body`만 쓴다. **형이 자기 메일함에서 시험 회신을 확인하고 릴리스 스위치를 켜기 전에는 다른 사람에게 새 서식을 사용하지 않는다.** 켜짐에서는 회신문을 `맑은 고딕` 10.5pt·줄 간격 160%로 감싸고 원문 HTML의 표·색·글꼴을 아래에 인용한다. `mail_quote.sanitize_html`이 스크립트·이벤트·원격/`cid:` 이미지·위험 CSS를 제거하고 100,000바이트 상한을 지킨다. HTML이 없으면 평문 인용을 HTML로 감싼다. HTML 없이 저장된 옛 메일(10-19 전 수집)의 글자는 덩어리마다 줄이 끊겨 있어 `mail_quote.rejoin_runs`가 문장 단위로 잇고, `보낸 날짜`는 시간대 없는 저장값을 호스트 현지 시각으로 읽어 한국 시각으로 한 번 바꾼다(2026-10-29, [소개](../../docs/기능소개/기관메일-옛-메일-인용-줄과-날짜.md)). 서식·본문·인용은 승인 해시에 묶이고 프리플라이트와 Drive 링크 치환에도 유지된다. 발송 시 표식을 다시 읽어 이미 검토한 초안의 서식을 바꾸지 않는다.
   **유돌의 시험 회신 절차:** 기존 `triage_recipient.owner_address()`가 읽는 `MAILON_ID`(없으면 `~/.env.secrets`)에서 형 기관주소를 확인하고, 원문 UID를 골라 아래 명령으로 **한 건만** 초안을 올린다. 주소를 추측하지 않는다. 답장에는 출력된 `APPROVAL-THREAD … url=`을 그대로 싣는다. 카드의 **새 서식 시험 회신(형 주소에만)** 줄을 형이 확인하고 ✅ 해야 발송된다. To·Cc·Bcc는 전부 형 주소여야 하고 다른 주소가 하나라도 있으면 exit 2로 거부한다. `draft --format-test html`은 원 발신자가 형일 때만 가능하다(다른 사람 원문을 형에게 시험하려면 `compose --to <형 기관주소> --in-reply-to <uid>`).

   ```bash
   python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --to <형 기관주소> --subject "Re: <원 제목>" --body "<시험 회신문>" --in-reply-to <uid> --format-test html
   ```

   전체 켜짐은 릴리스 호스트 `~/.hermes/release-flags/mail-html-reply`의 정확한 `on`과 **같은 HEAD의 릴리스 카드 ✅**로만 배치한다(개행 등 다른 바이트는 exit 4). 노드 표식을 직접 쓰지 않는다. **되돌리기:** 호스트 스위치 파일 삭제 후 다시 릴리스하면 새 초안부터 평문으로 복귀한다. 이미 만들어진 HTML 초안도 평문으로 바꾸려면 폐기 후 다시 만든다.
5. **전체회신**: cha 가 "전체회신"·"모두에게"·"참조 그대로" 라고 하면 `--reply-all` 을 붙인다 — 원문 frontmatter 의 To∪Cc 에서 소유자(`MAILON_ID`)와 발신자를 뺀 주소가 Cc 로 들어가 argv·해시에 바인딩되고 승인 메시지에 `- Cc:` 로 표시된다. 지시가 없으면 기본은 발신자 단독 회신이다. 원문에 다른 수신자가 없으면 `--reply-all` 도 단독 회신과 같다.

### 4. 새 메일 작성 (compose — 요청별 승인 스레드 확정)

**숨은참조 일괄 안내**: 신청자들에게 한 통을 보낼 때는 소유자 본인 주소를
`--to`에, 신청자 주소를 `--bcc`에 넣는다. `--bcc ADDR`는 반복하거나 쉼표로
여러 주소를 지정할 수 있다. `--bcc-file PATH`만 쓰면 비어 있지 않은 줄마다
주소 하나를 읽고, CSV이면 `--bcc-file PATH --bcc-column EMAIL`로 헤더의 열을
지정한다. 열 이름만 지정하거나 잘못된·빈 주소를 읽으면 주소를 출력하지 않고
행 번호와 함께 exit 2로 거부한다. 대소문자만 다른 중복은 첫 순서를 유지하고,
To·Cc에 이미 있는 주소는 숨은참조에서 뺀다.

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose \
  --to "<소유자 이메일>" --bcc-file /private/applicants.csv --bcc-column email \
  --subject "세미나 안내" --body "<검토할 안내문>" \
  --origin-channel-id <채널ID> --origin-message-id <메시지ID>
```

카드는 총 인원·받는 사람/참조/숨은참조 인원·숨은참조 도메인별 인원과
제목·본문을 보여 주며 BCC 주소 목록은 표시하지 않는다. 수신자는 다른
BCC 주소를 볼 수 없지만 To·Cc 주소는 볼 수 있으므로 신청자를 To·Cc에 넣지 않는다.
초안의 BCC 목록과 실제 발송 argv가 승인 해시에 묶이고, 기존 카드의
소유자 승인 뒤 같은 watch가 발송한다. compose 출력에는
`BCC draft=<id> count=<인원>`만 추가된다. 발송 전 폼의 BCC가 한 명이라도
빠지거나 늘거나 잘리면 한 통 전체가 중단되고 단계와 전원 미발송을 알린다.
발송 트리거 뒤 검증 실패는 미발송으로 단정하지 않고 결과 미확인으로 알린다.
Gmail canonical send도 기존 `bcc` 옵션을 그대로 승인 argv와 초안에 보존한다.
cha가 새 메일 발송을 지시하면, 이중 승인 없이 그 요청 전용 스레드 `메일 발신 · <제목>`에서 한 번만 확정한다:
1. `compose --to <주소> [--to <주소> ...] [--cc <주소> ...] --subject "<제목>" --body "<본문>" [--attachment <경로> ...] [--in-reply-to <uid>] [--origin-channel-id <채널ID>] [--origin-message-id <메시지ID>]` — 초안 생성 + 현재 승인 스레드 게시(✅·⛔ 미리 부착). `--to`·`--cc`는 여러 번 지정할 수 있고 함께 승인 해시에 바인딩된다. 받는 사람이 여럿이면 주소마다 `--to` 를 하나씩 준다 — 순서대로 받는 사람 칸 하나(`a, b, …`)에 들어가 카드에 모두 보이고, 같은 주소(대소문자 무시)는 한 번만 들어간다(2026-11-03, 받는 사람 다섯 명 메일). 첨부는 최대 10개·개별/전체 25 MiB이며 반복 옵션 순서대로 파일명·크기·MIME·내용 해시가 승인에 바인딩된다. 승인 후 수신자·본문·첨부가 바뀌거나 일부 업로드만 성공하면 최종 발송을 거부한다.
   - **후속 메일은 원문을 인용한다 (2026-09-01, 소유자 지시)**: 이전 메일(받은 메일이든 내가 보낸 메일이든 — `list --all-folders` 로 보낸메일함 uid 도 찾을 수 있다)에 이어지는 안내·확정·변경 메일은 **반드시 `--in-reply-to <uid>`** 를 붙여 그 메일의 원문(헤더+본문)을 발송 본문 하단에 인용하고, 제목은 원문 제목에 `Re:` 를 붙인다. 회신 대상 uid 를 모르면 `--in-reply-to` 를 지어내지 말고 먼저 `list`/`get` 으로 찾는다.
   - **수신자 연속성 규칙 (2026-07-20, 소유자 지시)**: 후속·확정·변경 안내 메일은 **직전 관련 발송 메일의 전체 수신자 집합에서 시작**한다. 수신자를 제외할 때는 compose 요청에 제외 사유를 명시한다. 게이트는 최근 24시간 내 제목 토큰이 겹치는 발송 compose와 비교해 빠진 수신자를 승인 메시지에 ⚠️ 경고로 표시한다(발송 차단은 아님 — 최종 판단은 소유자 ✅). 이 결정론적 가드는 **compose 발송분만** 인식한다 — 게이트 밖 발송·회신(reply)은 비교 대상에 없으므로 LLM이 이 규칙을 1차 방어선으로 지켜야 한다.
   - **카드 모양·수정본 (2026-10-19, 소유자 지시)**: 승인 카드에는 받는 사람·제목·본문·✅/⛔ 만 보인다(draft id·sha256·취소/다음/되돌리기 줄 없음 — 승인은 레코드에 저장된 게시 글 해시로 묶인다). 형이 같은 스레드에서 같은 메일을 고쳐 다시 `compose` 하면 옛 미결 카드는 「🔁 새 판으로 대체됨」으로 바뀌고 실행되지 않으니, 답장에는 새 카드 링크만 싣는다. 같은 메일(받는 사람과 RE:/FW: 를 뗀 제목이 같음)을 고친 카드일 때만 대체되고, 같은 스레드라도 다른 메일 카드는 둘 다 대기로 남는다(2026-11-27). 이때 옛 카드만 만료시키고 스레드에 「🔁 앞 카드 대체」 한 줄을 남기되, 새 카드가 있는 스레드의 이름·보관 상태를 바꾸거나 종결 통지를 올리지 않는다. 형이 이미 ✅/⛔ 한 옛 카드는 건드리지 않는다. 닫힌 옛 카드 레코드에는 새 카드 id 가 `superseded_by` 로 남아, 옛 카드를 `withdraw` 하면 「새 판으로 대체되어 닫힘 … 새 카드는 <id>」로 거부된다(2026-11-27).
   - **기존 스레드에서 만든 compose 결과**: 지시 스레드와 승인 스레드가 같아도 다이제스트 회신으로 취급하지 않는다. 새 compose의 완료·취소·만료 결과를 게시한 뒤 그 요청 스레드를 종결한다. 다이제스트의 회신 카드 결과는 기존대로 자기 카드 답글로 남기며 다른 카드가 든 공유 스레드를 닫지 않는다.
   - **승인 스레드 재사용**: 기존 스레드에 새 카드를 게시한 직후 완료·취소·만료·실패 접두어를 제거해 진행 중 제목으로 되돌리고, 스레드의 길드 좌표를 `approval_guild_id`에 보존해 승인 카드 링크가 유지되게 한다.
   - **결과 통지 라우팅 (2026-09-01, 소유자 지시)**: 채널에서 발신 지시를 받았으면 **반드시 `--origin-channel-id`를 전달**하고, 지시 메시지 id를 알면 `--origin-message-id`도 함께 전달한다 — 지시가 승인 채널에서 왔으면 승인 스레드가 바로 그 메시지에 달린다. 발송 완료/취소 **결과**는 승인을 받은 그 요청별 스레드에 게시되고(문구에 제목·수신자·draft id·사유), 스레드 이름 앞에 `✅ 완료` / `⛔ 취소` / `⌛ 만료` 가 붙으며 스레드는 아카이브된다 — 승인 채널의 활성 스레드 목록이 곧 진행 중 요청 목록이다(이름 변경·아카이브 실패는 `THREAD-CLOSE-FAIL` 마커, 통지 자체는 유효). 승인 스레드가 없는 옛 초안은 origin 바인딩의 원 채널 스레드로, 그마저 없으면 기존 소유자 통지 경로로 간다. 결과는 `OwnerMessage`의 대상·사실·위치·인계·되돌리기 5필드로 전달한다. 대상은 제목과 draft id, 사실은 기존 수신자 표시·사유를 유지하며 본문·원문 인용·Cc를 새로 노출하지 않는다. 발송 성공 뒤에만 실행 완료와 **되돌릴 수 없음**(`irreversible`, 발송 회수 불가)을 표시하고, 취소·만료는 미발송 결과와 되돌리기 해당 없음으로 표시한다. 같은 스레드에서는 자기 링크를 생략한다. 스레드 게시 실패는 `NOTIFY-THREAD-FAIL` 마커 후 DM 폴백하며 **폴백 목적지로 다시 렌더**하여 승인 카드 URL을 싣는다. 길드 좌표가 없는 옛 레코드는 링크를 추측하지 않고 draft id 검색 키를 싣는다. 구현은 공유 `automation.interop.origin_notice`이며 봉투 모듈 부재·옛 함수 시그니처는 기존 문자열 그대로 배달한다. 헬퍼 자체를 import할 수 없으면 `NOTIFY-HELPER-MISSING` 마커 후 기존 DM 경로로 폴백한다.
2. cha가 승인 스레드 메시지에 ✅ 리액션 → 같은 `watch` cron이 다음 tick에 감지하여 발송(⛔ = 폐기).
   - **요청한 쪽이 카드를 거둔다 (2026-10-26, 소유자 Q367)**: 필요 없어진 자기 카드(시험 메일 등)는 형에게 ⛔ 를 부탁하지 않고 `withdraw --draft <id> --reason "<사유>" --by <이름>` 으로 닫는다. 대기 중(pending)이고 형이 ✅/⛔ 하지 않았고 지금 발송 처리 중이 아닌 카드만 만료(`expired_reason=withdrawn-by-requester`, `withdrawn_by`·`withdraw_reason`·`withdrawn_at` 기록)되고, 카드 글은 `⛔ 발송 취소 (<이름> 거둠)` 으로 바뀌며 같은 스레드에 ⛔ 발송 취소 통지가 붙고 스레드는 💤 가 된다. 같은 스레드에 고친 카드가 다시 오면 카드가 걸린 뒤 이름이 🔔 로 돌아온다. Discord 는 스레드 이름을 10분에 두 번까지만 바꾸게 해서, 거두기 직후 새 카드의 🔔 가 거절(429)되면 compose 는 기다리지 않고 카드·✅⛔·`APPROVAL-THREAD` 줄을 그대로 내고, 다음 `watch` tick 이 카드가 아직 결정 전일 때 🔔 를 다시 붙인다(2026-11-04). 카드를 올린 뒤 compose 가 끊겨 초안에 카드 id 가 없으면 다음 tick 이 그 스레드에서 같은 카드 글을 찾아 묶고 빠진 ✅⛔ 를 단다(`APPROVAL-ADOPTED`, 못 찾으면 `APPROVAL-ADOPT-MISS` 로 예전처럼 거부). 카드가 이미 닫혀 보관된 스레드 안에 있으면 Discord 가 글 수정을 막으므로(400, code 50083) 그 스레드의 보관만 풀고 표시를 단다(2026-10-26 28fe93). 발송·승인 길은 없다. 유돌은 이 명령을 직접 부르지 않고 게이트 `card-withdraw <draft id> <사유>` 로만 부르며, 게이트는 자기가 올린 카드가 아니면 거부한다([소개](../../docs/기능소개/유돌-카드-거두기.md)).
   - **대기 카드에 첨부 더하기 (2026-12-09, 형 "불필요한 제약 걸지마")**: 형이 대기 카드에 파일을 더하라고 하면 `attach --draft <id> --attachment <path>`(반복 가능). 옛 카드는 승인 잠금 아래 먼저 닫히고(`expired_reason=amended-with-attachments`, `superseded_by`) 같은 메일에 기존 첨부+새 파일을 담은 새 카드가 같은 스레드에 올라온다. 형이 이미 결정했거나 발송 중인 카드, Gmail 답장 카드는 거절. 발송은 새 카드 ✅ 로만. [소개](../../docs/기능소개/메일-카드-첨부-더하기.md)
   - **임시보관함 읽기 (2026-12-09, 형 "불필요한 제약 걸지마")**: `mail_wrapper.py list --drafts [--sync]` 가 기관메일 임시보관함만 읽는다(`folder='drafts'`, 읽기 전용). `--all-folders` 는 이제 임시보관함을 뺀 전부라, 분류·다이제스트·내 회신 찾기·Drive 첨부 보관에 초안이 들어가지 않는다. [소개](../../docs/기능소개/기관메일-임시보관함-읽기.md) 모을 때마다 저장본을 임시보관함에 맞춘다(새 초안·제목·날짜가 바뀐 초안은 읽고, 목록을 끝까지 읽은 뒤에만 사라진 초안을 지움). 같은 uid 가 다른 폴더에서 보이면 그 폴더가 이긴다. `search` 는 `--drafts` 일 때만 임시보관함을 찾는다.
   - **답장에 승인 스레드 링크를 싣는다 (2026-09-23, 소유자 지시)**: `compose`·`draft` 는 게시에 성공하면 `COMPOSED`/`DRAFTED` 바로 다음 줄에 `APPROVAL-THREAD draft=<id> url=<링크>` 를 낸다. 소유자에게 "승인 스레드에 게시했다"고 답할 때는 **그 `url=` 값을 그대로 붙여** 어느 스레드인지 바로 열 수 있게 한다 — "승인 스레드에서 ✅" 만 쓰면 소유자가 스레드를 직접 찾아야 한다. `url=unavailable search=<id>` 이면 링크를 지어내지 말고 "draft `<id>` 로 검색" 이라고 적는다. 줄이 없으면(`posted=0`) 게시되지 않은 것이므로 게시했다고 말하지 않는다.
3. 회신 초안과 완전히 동일한 게이트를 재사용한다(동결 argv·sha256 해시 바인딩·소유자 전용·⛔ 우선). 승인 채널은 draft 레코드의 검증된 `channel_id`로 바인딩되며, 해석 실패 시 다른 채널로 폴백하지 않는다(fail-closed — 전문 유출 방지).

### 4-1. 메일 전달 (FW — compose 의 한 형태, 2026-10-12 소유자 지시)

cha 가 "전달해줘"·"FW"·"포워드"·"내 Gmail 로 보내줘" 처럼 **이미 받은(또는 보낸) 메일을 원문·첨부 그대로** 누군가에게 보내라고 하면 새 메일을 쓰지 말고 전달 경로를 쓴다. 새 승인 경로가 아니라 위 compose 와 같은 초안·같은 승인 카드·같은 watch 발송이다:

```bash
# 기관메일 uid 를 전달 (list/get 으로 uid 를 먼저 찾는다 — 지어내지 않는다)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --forward <uid> --to <주소> [--body "<메모>"] [--subject "<제목>"] --origin-channel-id <채널ID> --origin-message-id <메시지ID>
# Gmail 메시지를 전달 (message id 는 gws gmail +triage / users messages list 로 찾는다)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --forward-gmail <message-id> --to <주소> [--body "<메모>"]
```

- **무엇이 나가나**: 발송 본문 = `--body` 메모(생략 가능) + 빈 줄 + `-----원본 메시지-----` 헤더(보낸 사람·날짜·받는 사람·참조·제목) + 원문 본문(회신 인용과 같은 `mail_quote`, 20,000자 상한). 제목을 주지 않으면 `FW: <원 제목>`. 원 첨부는 비공개 폴더(`~/.hermes/mail-triage/forward/`, 0700)에 **바이트 그대로 복사**되어 기존 첨부 manifest(파일명·크기·MIME·sha256)로 승인에 묶이고, 승인 뒤 한 바이트라도 바뀌면 발송이 거부된다. 발송은 지금과 같이 기관메일(mailon) 계정에서 나간다 — Gmail 원본도 기관메일 계정이 전달한다.
- **승인 카드**: 제목 줄이 `메일 전달(FW) 발송 승인 요청` 이고 To·Cc·제목·메모, `전달 원문: <기관메일|Gmail> 원문(헤더+본문) … 원 첨부 N개가 바이트 그대로`, 첨부마다 `이름 · 바이트 · MIME` 이 표시된다. ✅/⛔ 규칙·`APPROVAL-THREAD` 링크 답장은 compose 와 같다. 게시 성공 시 `COMPOSED` 다음에 `FORWARD draft=<id> source=<kimm|gmail> attachments=<N>` 이 나온다.
- **수신자는 새 메일과 똑같이 엄격하다**: 받는 사람은 `--to`/`--cc` 로 cha 가 지시한 주소뿐이다. 원문의 보낸 사람·받는 사람·참조는 **인용만 되고 수신자로 들어가지 않는다**. 첨부 10개·25 MiB 한도도 새 메일과 같아서 넘으면 `ATTACHMENT-REFUSED`(exit 2).
- **원 첨부가 하나라도 온전하지 않으면 전달하지 않는다**: 기관메일 첨부가 아직 내려받아지지 않았거나(`status≠ok`) 파일이 없거나, Gmail 첨부 크기가 선언과 다르거나 gws 읽기가 실패하면 `GATE-REFUSED FORWARD-REFUSED reason=<attachment-incomplete|attachment-missing|attachment-size-mismatch|gmail-read-failed|…>`(exit 2), 초안·복사본을 남기지 않는다. 첨부 빠진 전달을 대신 보내지 말고 사유를 그대로 보고한다(기관메일은 `list --sync` 후 재시도).
- **대리 요청(`[도리 대리 · 소유자 요청 <link>]`)도 같다**: 대리 봇의 글은 승인이 아니므로 위 명령으로 카드만 올리고, 대리 요청 본문이 알려 준 id 를 `--origin-channel-id`/`--origin-message-id` 에 넘긴다. 승인은 카드의 cha ✅ 뿐이다.
- `--forward`·`--forward-gmail`·`--in-reply-to` 는 함께 쓸 수 없다. 추가 파일은 `--attachment` 로 원 첨부 뒤에 붙일 수 있다.

#### 세미나 출장 신청 안내 표준 (cha 실제 발송본 기준)

cha가 세미나/워크샵 **출장 신청 안내** 또는 그에 딸린 정산·배차 안내를 요청하면 **가장 최근의 유사한 cha 보낸메일을 먼저 조회**하고 아래 형식을 기본값으로 사용한다. 일반 증빙 안내에는 이 템플릿을 적용하지 않는다. 2026-07-27 실제 발송본 `재난농업건설 필드AI 워크샵 출장 신청 및 배차 안내`가 대표 표본이다.

1. **제목:** 행사명을 먼저 쓰고 실제 행위를 붙인다. 예: `<행사명> 출장 신청 및 배차 안내`. `식비 N회 차감` 같은 단일 세부사항만 제목으로 삼지 않는다.
2. **도입:** `안녕하세요. <owner-name>입니다.` 한 줄 다음에 `출장 신청을 위한 <행사명> 안내사항을 아래와 같이 전달드립니다.`처럼 목적을 바로 밝힌다.
3. **행정 핵심 목록:** `출장명 → 기간 → 장소 → 세미나 구성 → 식비 차감 → 숙박비 결제·정산 방식 → 출장 계정(과제코드 포함)` 순서로 쓴다.
4. **비용·집결·배차:** 건별로 제공된 경우 `납부액·입금계좌·기한 → 집결 시각·장소 → 차량/운전자/동승자 배차표` 순서로 이어 쓴다. 같은 차량 구성원에게 일정 조율을 요청한다.
5. **첨부:** 세부 일정은 Markdown 일정표로 첨부하고 본문 끝에서 확인을 요청한다. 최종 발송본 파일명에는 `초안`을 남기지 않는다. 출장 신청 화면·예시가 있으면 `추신: 아래와 같이 출장 신청하시면 됩니다.` 뒤에 제공한다.
6. **종결:** `감사합니다.` 다음 `<owner-name> 올림`으로 끝낸다. 단, `~/.hermes/mail-reply-closing.mode`가 `omit`이면 두 줄을 쓰지 않고 확인을 청하는 마지막 문장에서 끝낸다(발송 계정 서명이 맺음말과 이름을 붙인다).
7. **값 재검증:** 계좌번호·금액·납부기한·과제코드·수신자·배차·식비 차감 횟수는 이전 행사에서 재사용하지 말고, 이번 요청·보낸메일·첨부의 최신값으로 검증한다. 값이 없으면 추측하지 않는다.

### 4-2. Drive 공유 링크 메일 (compose 의 한 형태, 2026-10-14 소유자 지시)

메일 첨부로 보낼 수 없는 큰 파일(첨부 한도 25 MiB 초과 등)을 "Drive 에 올려서 ○○에게만 공유하고 링크를 메일로 보내" 라는 지시는 **이 명령 하나**로 처리한다. 업로드·공유·발송이 **승인 카드 하나의 ✅** 로 함께 실행된다. Drive 업로드나 공유를 따로 하지 않는다 — `gws drive permissions create` 는 외부효과 규칙 `gws_drive_permission_grant` 로 막혀 있다.

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --to <주소> [--cc <주소> ...] \
  --subject "<제목>" --body "<본문 — 링크 자리에 <Drive 링크> 를 정확히 한 번>" \
  --drive-share <파일 경로> --share-with <볼 사람 이메일> [--share-with ...] [--drive-folder <폴더명>] \
  [--attachment <함께 첨부할 작은 파일>] [--in-reply-to <uid>] --origin-channel-id <채널ID> --origin-message-id <메시지ID>
```

- **본문에 `<Drive 링크>` 를 정확히 한 번** 쓴다. ✅ 뒤 그 자리가 실제 Drive 링크로 바뀜다. 없거나 두 번 이상이면 exit 2 로 초안을 만들지 않는다.
- 반대로 `--drive-share` 없이 본문에 `<Drive 링크>` 를 쓰면 카드를 올리지 않고 exit 2 로 거절된다. 공유할 파일이 있으면 `--drive-share` 로 주고, 없으면 그 자리를 지운다.
- **공유는 사람별 보기 권한(reader)뿐**이다. 링크 공개(anyone)·도메인 공유·편집 권한을 만드는 옵션은 없고, 파일에 소유자와 `--share-with` 사람 말고 다른 권한이 보이면 메일을 보내지 않는다. 링크는 우리 메일이 전하므로 Drive 에는 조용히 공유하라고 먼저 요청한다. 받는 사람에게 구글 계정이 없으면 Drive 가 조용한 공유를 거절하므로, 그때는 구글이 보내는 초대 알림 메일을 켜고 다시 공유한다(형 결정 Q273, 2026-10-19 12:31 KST). 카드에 「받는 분에게 구글 계정이 없으면 구글이 초대 알림 메일도 보냅니다」 줄이 있다.
- **올리는 곳**은 `<산출물 루트>/공유/<연도>/<날짜>_<파일명>`, `--drive-folder <이름>` 을 주면 `<산출물 루트>/공유/<이름>/<연도>/` 다. 루트는 `DRIVE_OUTPUTS_ROOT`(기본 `autophagy`)이고, 유돌 게이트도 같은 값을 compose 에 넘긴다. `DRIVE_LAYOUT=para` 노드는 `4_Archive/공유한-파일/[<이름>/]<연도>/` 에 올린다(게이트가 이 값도 넘긴다). 폴더는 요청 시점에 정해져 승인에 묶인다. 카드가 대기 중일 때 그 폴더가 지금 공유 루트 밖이 되면(예: 루트 이름 변경) `watch` 가 ✅ 전에 카드를 닫고(`expired`, `drive-share-folder-moved`) 같은 스레드에 알린다. 이미 ✅ 된 카드는 건드리지 않고, 발송 단계가 `drive_folder_refused` 로 멈춘다. 어느 쪽이든 메일은 나가지 않으니 새 카드를 올린다.
- **승인에 묶이는 것**: 파일 sha256·크기, Drive 폴더·파일명, 공유받는 사람, 역할 reader, 본문(자리 포함). 파일은 요청 때 비공개 폴더(`~/.hermes/mail-triage/drive-share/`, 0700)에 복사되고, ✅ 뒤 복사본이 한 바이트라도 다르면 올리지 않는다.
- **승인 카드**: v5 카드(2026-10-19)는 `보낼 때 <파일>(<크기>) 공유 링크가 채워짐(공유 대상: <사람>, 보기)` 한 줄과 「받는 분에게 구글 계정이 없으면 구글이 초대 알림 메일도 보냅니다」 줄을 싣는다. 본문이 길어 텍스트 파일로 옮겨진 카드에도 같은 두 줄과 첨부 이름·크기가 보인다(v4 는 공유도 첨부도 빠져 형이 무엇이 누구에게 가는지 카드에서 볼 수 없었다). 저장된 v4 카드는 예전 그대로 다시 그린다. 게시 성공 시 `COMPOSED` 다음에 `DRIVE-SHARE draft=<id> file=<Drive 파일명> people=<N> role=reader` 와 `APPROVAL-THREAD … url=` 이 나온다 — 답장에는 그 url 을 싣는다.
- **✅ 뒤 순서**(같은 watch tick): 업로드 → Drive 의 sha256·크기 대조 → 권한 확인 → 사람별 reader 부여 → 권한 재확인 → 링크를 넣어 발송. 어느 단계든 실패하면 **메일은 나가지 않고** 같은 승인 스레드에 `⚠️ 발송 실패 … 멈춘 단계: drive_share · 원인: <drive_upload_failed|drive_checksum_mismatch|drive_folder_refused|drive_permission_refused|drive_grant_refused|local_copy_changed>` 가 남는다. 업로드 전송 실패는 메일 재시도와 같은 간격으로 다시 시도하고, 체크섬·권한 이상과 공유 거절(`drive_grant_refused`)은 다시 시도하지 않는다. 초안 레코드의 `last_error.detail` 에 실패한 호출과 Drive 의 원문 오류가 남는다(카드·통지에는 나오지 않음). 같은 폴더에 같은 바이트의 파일이 이미 있으면(앞선 시도가 올린 것) 다시 올리지 않고 그 파일을 쓴다.
- **대리 요청(`[도리 대리 · 소유자 요청 <link>]`)도 같다**: 위 명령으로 카드만 올리고 승인은 카드의 cha ✅ 뿐이다.

### 5. 수동 Triage (Legacy)
`process` 명령은 수동으로 전체 파이프라인(수집→분류→초안 생성→게시)을 실행할 때 사용하며, cron에서는 더 이상 호출되지 않는다.
### 6. 승인 게이트 규칙
- **현재 승인 표면 게이트**: 완성된 회신 전문은 소유자 전용 승인 스레드에 표시하며 게시 글 해시는 레코드에서 대조한다.
- **이모지 리액션**: 봇이 승인 메시지에 ✅(확정)와 ⛔(취소)를 미리 추가한다.
- **소유자 전용**: cha 본인의 리액션만 인정하며, 봇이나 타인의 리액션은 무시한다.
- **⛔ 우선**: ✅와 ⛔가 함께 있으면 취소로 처리한다.
- **Hash 바인딩**: 모든 승인은 초안의 해시와 바인딩되어 fail-closed로 작동한다.
- **텍스트 fallback**: `실행/취소 <id>` 텍스트는 대체 수단일 뿐이며, 에이전트는 소유자에게 텍스트 확인 지시를 보내지 않는다.
- **승인 채널 바인딩**: 승인 채널은 draft 레코드의 `channel_id`·`surface`·`policy_version`으로 결정된다 — 새 회신·compose 초안은 그 요청 전용으로 열린 승인 스레드이고, 같은 id가 `approval_thread_id`로도 남아 결과 통지가 되돌아온다. 폐지 표면의 미결정 초안은 승인 키 lease 안에서 리액션을 먼저 확인하고, 결정이 없을 때만 메시지 삭제 후 `expired`로 종결한다. 병렬 confirm 경로 없이 같은 watch cron·리액션 규칙·해시 바인딩을 공유한다.
- 리액션 사전 부착 실패에 `APPROVAL-REACTION-FAIL` 마커가 나타나면 소유자가 수동으로 반응한다.
- **키당 라이브 승인 메시지 1건**: 게시는 공유 승인 생명주기(`triage_approval` → `automation/interop/approval_lifecycle.py`)를 거친다. 승인 키는 `mail:{kind}:{uid}`이며 (a) 같은 초안·같은 해시의 재요청은 아무것도 게시하지 않고 기존 메시지를 재사용, (b) 내용이 바뀌면 옛 메시지를 **먼저 삭제한 뒤** 그 레코드를 unbind하고 새로 1건만 게시, (c) 승인 메시지가 사라졌으면 재게시, (d) cha가 이미 ✅/⛔ 한 요청은 파괴하지 않고 워처가 소비하도록 연기한다. 초안 레코드의 `message_id`(= Discord 승인 메시지 id)는 오직 이 게이트의 commit만 기록한다. 초안을 읽지 못하면 "미결 없음"이 아니라 **거부**다(fail-closed).
  - **수정 초안 교체 검증**: `discard --draft`는 초안 상태만 폐기하고 기존 Discord 승인 메시지를 남길 수 있다. 수정 요청에서는 구 초안의 `message_id`를 조회해 실제 메시지 삭제를 확인한 뒤 새 초안을 게시하고, 동일 UID에 라이브 승인 메시지가 정확히 1건인지 재조회한다.
- **producer/watcher lease**: 같은 키에 대한 에이전트 턴과 2분 `watch` cron tick은 `~/.hermes/mail-triage/approval-leases/`의 flock으로 직렬화된다(cron 래퍼에 단일 인스턴스 flock이 없어 실제로 겹친다). 레이스에서 진 쪽은 아무것도 바꾸지 않고 `deferred:lease-held`로 물러난다.


SQLite claim-before-draft로 중복 초안/발송을 방지하며, 승인된 실발송 연속 2회 실패 시 mail-mode를 no-go로 강등한다.

```bash
# 다이제스트 (09:00·13:00·19:00 타이머; 동기화 실패 시 로컬 DB 폴백)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py digest

# 다이제스트 아이템 확인 (N -> uid 변환용)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py digest-items

# 다이제스트 메일 메시지에 단 소유자 답장 → 그 메일의 회신 초안
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py reply-request --key 1008-0800-3 --author-id <사용자 id> --instruction "참석 가능하다고 회신"

# 소유자 지시 기반 초안 생성
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py draft --uid <uid> --instruction "참석 가능하다고 회신해줘" [--with-evidence]

# 새 메일 작성 (현재 승인 스레드 확정 게이트)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --to <주소> --cc <참조주소> --subject "<제목>" --body "<본문>" [--with-evidence]

# 첨부 포함 새 메일 (여러 파일은 --attachment 반복)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --to <주소> --subject "<제목>" --body "<본문>" --attachment /private/report.pdf

# 메일 전달(FW) — 원문 인용 + 원 첨부 바이트 그대로 (Gmail 원본은 --forward-gmail <message-id>)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --forward <uid> --to <주소> [--body "<메모>"]

# 프로덕션 watch (10분 cron)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py watch

# 수동 triage (Legacy)
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py process --limit 10

# 승인 거부(초안 폐기) / 목록 / 모드 확인
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py discard --draft <id>
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py list-drafts
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py mode
```

## 지식 파사드 근거

`draft`와 `compose`의 `--with-evidence`는 상대·주제 관련 개인 노트를 읽기 전용 지식
파사드로 한 번 수집한다. 반드시 기존 entity preflight가 먼저 통과해야 하며
`ENTITY-CLARIFY`이면 근거 조회를 시작하지 않는다. 근거는 Codex 프롬프트 재료와
소유자 전용 승인 표면, `~/.hermes/mail-triage/evidence/*.evidence.json`(0600)에만 남는다.

**수신자에게 전송될 제목·본문에는 `[En]` 인용이나 사적 출처를 절대 넣지 않는다.**
생성 결과는 팩 기준 검증 뒤 모든 근거 id를 제거하고 승인 해시를 계산한다. 출처 확인은
owner-only 표면에서만 파사드 `sources` 형식으로 한다. 근거가 없으면 `근거 없음`, 조회
불가면 `근거 수집 불가`를 owner-only 표면에 표시하고 초안 생성은 계속한다. 메일 발송과 소유자
✅ 게이트는 바뀌지 않는다. 정본은
[`지식 계층 규약`](../../docs/guide/지식-계층-규약.md)이다.

## 메일 첨부파일 Drive 아카이브

MailOn 첨부파일은 Google Drive `<산출물 루트>/메일 첨부파일/<연도>/<월>/<inbox|sent|other>/`에 자동 보관한다. 루트는 `DRIVE_OUTPUTS_ROOT`(기본 `autophagy`, 노드 `~/.env.secrets`)를 따른다. `DRIVE_LAYOUT=para` 노드는 `4_Archive/메일 첨부파일/…` 에 둔다. 파일명은 `<UID>__<원본명>`이고, `(uid, filename)`의 비공개 SHA-256 키와 `~/.hermes/mail-attachment-drive/archive.db`로 멱등성을 유지한다. 업로드한 파일은 `DriveClient`의 owner-only 권한과 `sha256Checksum` 메타데이터로 검증한 **뒤에만** 원장에 기록하며, 검증을 위해 다시 내려받지 않는다.

- Hermes cron `mail-attachment-drive-watch`가 30분마다 실행한다. 계정 홈에는 `~/.hermes/scripts/mail_attachment_drive_watch.py` 래퍼만 두며, 이는 `skills/mail/deploy-manifest.txt`에 선언된다.
- 수동 실행은 다음과 같다. `--workers`는 1~8만 허용한다.

  ```bash
  python3 /srv/autophagy-skills/live/mail/scripts/mail_attachment_drive_sync.py [--limit N] [--workers 1..8]
  ```

- 성공은 무음이다. 실패하면 주소·파일명·본문을 내보내지 않고 한 줄의 `MAIL-ATTACHMENT-DRIVE-FAIL code=<code>` 마커만 전달한다.
- 동기화 스크립트는 **`/srv/autophagy-skills/live/mail/scripts/mail_attachment_drive_sync.py`에서만** 실행한다. 마운트가 있는 호스트에서 다른 사본의 실행은 `mail_runtime.governed_copy_refusal`이 거부한다.
- `mail_attachment_archive.py`는 계획·명명·archive.db 상태를, `mail_attachment_drive_sync.py`는 Drive 실행 CLI를 맡는다.

## 내용 처리 변경 (2026-10-09)

특허·patent·기밀이라는 낱말로 메일을 가리거나 별도 저장·모델 경로를 고르지 않는다.
중요도·스팸·일정·예산·회신 필요 분류와 소유자 승인, 인증, 경로·첨부 검증은 그대로다.
기존 데이터는 그대로이며, 과거 초안은 기존 위치에서 읽고 새 초안은 공통 저장소에 둔다.

## 절대 규칙

1. **발송은 게이트 경유만**: mailon send를 직접 호출하지 않는다. 승인 없는
   발송 경로는 존재하지 않으며, 직접 터미널 호출은 배포된 외부효과 게이트
   (`mailon_send` 룰)가 fail-closed로 차단한다.
2. **공유 모델 체인**: 내용에 따른 별도 모델 제한 없이 계정 설정의 주 모델과 폴백을 따른다.
3. **비밀·공개 누출 검사**: 자격증명과 실제 메일 원문은 로그·공개 저장소에 쓰지 않는다.
4. **읽기 전용 래퍼 유지**: `mail_wrapper.py`의 mailon 호출 표면은 sync/status/resolve
   뿐이며 그 외 mailon 명령은 코드로 거부한다(send는 triage 게이트의 동결 argv 전용).
   래퍼 공개 서브커맨드는 list/get/classify/status/resolve다.
5. 인증 실패(exit 2) 시 자동 무한 재시도 금지 — 재인증 안내를 따르고 반복
   실패는 cha에게 보고. 연속 발송 실패 2회는 mail-mode 재판정(no-go)이다.
   발송 실패를 보고할 때는 초안의 `last_error.cause`(또는 실패 문구의 `cause=`)로
   **어느 확인에서 멈췄는지** 그대로 말한다 — 원인을 추측하지 않는다. 예:
   `login_failed`=로그인, `mailbox_list_unavailable`=로그인 뒤 메일 목록을 읽지 못해
   발송 전에 멈춤(메일은 나가지 않음), `send_post_http_error`·`send_post_missing`=발송
   요청 단계, `sent_mail_unconfirmed`=보낸 뒤 보낸메일함에서 확인 못 함(재시도 전에
   보낸메일함 확인). `cause` 가 없으면 옛 기록이다.
   로그인 뒤 목록이 안 그려지면 mailon 이 먼저 페이지를 최대 2번 새로고침하고, 그래도 안 되면
   메뉴 옆 받은메일함 번호(서버 확인 뒤)를 쓴다. 어느 길로 찾았는지는 `send-attempts.jsonl` 의
   `list_path`(`rows`·`reload-1`·`reload-2`·`sidebar`)에 남는다 — 물으면 그 값을 그대로 말한다.
   웹메일 페이지가 load 이벤트를 끝내 받지 못해 스스로를 만들지 못하면(목록 0행, compose 가
   `tabPanel._getMenuById is not a function`) mailon 이 페이지 자신의 load 처리기를 대신 돌리고,
   compose 가 그래도 안 열리면 새로고침 후 다시 연다. 어느 길이었는지는 `page_boot`
   (`booted`·`onload-run`·`not-booted`)로 남는다 (2026-10-13).
   로그인 직후 문서가 아직 읽히는 중(readyState `loading`)이면 그 처리기를 돌리기 전에 최대
   45초 더 기다린다. 그래도 안 되면 stderr 의 `mail page did not build itself` 줄이
   `failure_signature: page_not_booted` → `error_code: browser_error` 로 분류된다 — 인증
   문제가 아니다 (2026-12-01, 이름→주소 `resolve` 가 로그인 성공 뒤 exit 2 로 실패한 일).
   발송 실패 기록에는 원인 코드에 더해 `step`(멈춘 단계: `page_boot`·`mailbox_check`·
   `compose_open`·`compose_fields`·`editor_fill`·`attachment_upload`·`recipient_commit`·
   `send_trigger`·`sent_verify`·`login`·`session`), `browser_command`(실패한 agent-browser
   명령), `error_kind`(`js_type_error`·`cdp_timeout` 등)가 실리고 실패도 `send-attempts.jsonl`
   에 한 줄(`status: error`) 남는다. 승인된 초안이 실패하면 워처가 그 초안의 승인 스레드에
   「⚠️ 발송 실패」 안내를 올리고 틱은 실패(rc 6)로 끝난다. 재시도는 초안별로 10·20·40·80·160분
   간격, 최대 6회(`failed_attempts`·`next_attempt_at`)이고 넘으면 `blocked`(`retry_exhausted`)로
   멈춘다 — 그 뒤 다시 보내려면 새로 요청한다. 대기 중인 틱은 `RETRY-WAIT` 을 남긴다.
6. **브라우저 세션은 요청마다 새로 만든다 (2026-09-07)**: mailon 을 부르는 프로세스는
   저마다 자기 agent-browser 세션(`<이름>-run-<pid>-<난수>`)을 열어 매번 새로 로그인한다.
   세션은 프로세스를 넘어 남지 않으므로 "세션 만료" 라는 실패 원인은 존재하지 않는다 —
   같은 이름을 공유하던 두 발송이 한 탭을 두고 다투다 서로의 로그인 폼을 깨뜨린 것이
   2026-09-07 `auth_error` 사고의 실제 원인이었다. 실제 발송(dry-run 아님)은 런타임
   `data/send.lock` 으로 단일 비행이라 같은 초안이 두 번 나가지 않는다.

## Gmail 발송 운영 (RTS-3)

### 계정 선택

- 새 Gmail 메일은 요청에서 `account=gmail`을 명시해야 한다. 계정이 없으면 임의 기본값을
  고르지 않고 거부한다.
- 답장은 원본 스레드 계정을 상속한다. Gmail 스레드는 Gmail으로, KIMM 스레드는 KIMM으로
  유지한다. 소유자가 명시한 계정만 이 상속보다 우선한다.
- KIMM은 기존 MailOn argv를 그대로 사용한다. Gmail 전용 `gws` 경로와 혼용하지 않는다.

### Gmail 답장 카드

Gmail 로 온 메일에 Gmail 계정으로 답할 때는 그 메시지 id 로 답장 카드를 올린다. 받는 사람(원메일의
Reply-To, 없으면 보낸 사람)과 제목(`Re: <원 제목>`)은 원메일에서 이어받으므로 `--to`·`--subject` 를 주지
않는다. 참조만 `--cc` 로 더한다. 숨은참조·첨부·Drive 공유·전달은 이 길에서 받지 않는다.

```bash
python3 /srv/autophagy-skills/live/mail/scripts/triage_cli.py compose --reply-gmail <message-id> \
  --body "<답장 본문>" [--cc <주소>] --origin-channel-id <형 글 채널> --origin-message-id <형 글>
```

- 카드: `📨 Gmail 답장 발송 승인 요청` 아래 받는 사람·제목·본문, 그리고 Gmail 이 원메일을 답장 아래에 붙여 같은
  대화로 보낸다는 줄. 게시 성공 시 `COMPOSED`·`GMAIL-REPLY draft=<id> account=gmail`·`APPROVAL-THREAD …` 줄이
  나오고, 답장에 그 링크를 싣는다.
- 형 ✅ 뒤 같은 watch 가 동결된 `gws gmail +reply --message-id <id> --body …` 를 한 번 실행한다. ⛔·무응답은 보내지 않는다.
- 원메일을 Gmail 에서 읽지 못하면 `GATE-REFUSED REPLY-REFUSED reason=gmail-read-failed|no-sender`(exit 2), 초안을 남기지 않는다.

### 소유자 전용 승인 형식

Gmail 초안은 기존 mail 승인 라이프사이클을 재사용하여 그 요청의 승인 스레드에 한 건만 게시한다. 메시지에는
발신 계정, 작업(`+send` 또는 `+reply`), 수신자, 회신 대상, 제목, 본문, draft SHA-256 및 action
hash가 들어간다. 첨부마다 파일명·바이트 크기·SHA-256을 순서대로 표시하며 로컬 원본 경로는
표시하지 않는다. cha의 ✅만 실행을 허용하고 ⛔는 우선 취소한다.

운영 발송 승인은 DM의 ✅/⛔ 리액션만 사용한다. 서명된 텍스트 승인은 오프라인 E2E에서만 허용되는
시험 경로이며 운영 발송 승인으로 사용하지 않는다.

### 감사 로그 조회

`TRIAGE_APPROVAL_LOG`가 설정되어 있으면 그 경로를, 없으면
`/srv/autophagy-agents/logs/approvals.jsonl`을 읽는다. 다음 조회는 본문·수신자·경로를 출력하지
않고 Gmail 승인/실행의 action hash와 결과만 표시한다.

```bash
python3 - "${TRIAGE_APPROVAL_LOG:-/srv/autophagy-agents/logs/approvals.jsonl}" <<'PY'
import json
import sys
from pathlib import Path

for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    record = json.loads(line)
    if record.get("action") in {"external_effect.approval", "gmail.approval_execution"}:
        print(json.dumps({key: record.get(key) for key in ("action", "hash", "result")}, ensure_ascii=False))
PY
```

### Fail-closed 오류와 재승인

- 승인 없음·거부·만료(15분)·중복 승인 레코드는 발송하지 않는다.
- 본문·수신자·회신 대상·동결 argv가 달라지거나 첨부가 교체·수정·삭제되면 발송 직전 중단한다.
- 성공 기록이 있는 동일 action hash는 재시도해도 두 번째 메일을 보내지 않는다.

이 오류가 나오면 `approvals.jsonl`이나 기존 초안을 손으로 고치지 않는다. 원래 요청에서 새 Gmail
초안을 만들고, 변경된 DM 내용을 cha가 다시 확인한 뒤 새 메시지에 ✅를 남긴다. 인증·서비스 오류는
먼저 재인증 또는 서비스 복구를 확인하고 같은 절차로 새 승인을 받는다.
