# 노드 밤 배치를 이 PC omo로

노드의 문서·메일 분류 등 배치 모델 호출을 이 PC의 omo 로그인으로
대신 처리한다(Q245). 공용 `codex_llm` API와 16개 호출자는 그대로다.
노드에 omo를 설치하거나 로그인 정보를 복사하지 않는다.
꺼짐 판정과 카드 상수는 순수 `omo_relay_policy`에 두어 승인 게이트의
스테이징에 모델·통지 실행 코드를 끌어들이지 않는다. 꺼짐 경로는 노드 설정도 읽지 않는다.

## 켜기와 되돌리기

릴리스 호스트의 `~/.hermes/omo-relay.toml`에 `omo_relay_target`(SSH 대상)과
`omo_relay_key`(노드 agent 홈의 `.ssh/omo_relay` 절대 경로) 두 줄만 적는다. 노드 설정(`node.toml`,
`automation/node_config.py`)에는 넣지 않는다 — 노드 root 수렴 도우미가 `node_config.py`의 정적 사본을 들고 있어서,
거기에 칸을 더하면 릴리스마다 형의 root 단계가 필요해진다(2026-10-18 실측: HELPER-DRIFT).
실제 주소·계정은 커밋하지 않는다.
`~/.hermes/release-flags/omo-relay`의 내용이 개행 없는 `on`이면 릴리스 카드에
다음 줄과 설정의 SHA-256 지문이 묶인다.

> 배치 모델 호출: 노드 → 이 PC omo(도구 없음), 파일 삭제 후 재배포로 Hermes 호출 복귀

소유자 릴리스 승인 뒤 배포기가 노드 전용 ed25519 키(없을 때만, 0600)와
`~/.config/autophagy/omo-relay/{mode,node.toml}`을 준비한다. 개인키는 노드 밖으로 보내지 않고
공개키 한 줄만 출력한다. v2 설정 선언은 모드·설정 지문·키 소유권/권한을 재조회한다.
영수증 `omo_relay.route`가 기대 지문이고 설정 artifact가 일치해야 clean이다.
스위치 삭제 후 재배포하면 모드·부분 설정만 제거하며 키는 보존한다.

## 이 PC의 강제명령 연결

리드가 저장소의 `automation/omo_relay/omo-relay`와 `runner.py`를 함께 유지하는
절대 경로를 사용해 이 PC의 `authorized_keys`에 아래 한 줄을 설치한다.
이 카드는 그 파일을 쓰지 않는다. `<node-source-address>`는 노드의 실제 접속 출발 주소,
`<relay-script-absolute-path>`는 이 PC의 실행 가능한 스크립트 경로다.

```text
command="env PATH=<omo-bin-dir>:/usr/bin:/bin <relay-script-absolute-path>",restrict,from="<node-source-address>" ssh-ed25519 <node-public-key-base64>
```

강제명령은 로그인 셸 없이 최소 PATH(`/usr/bin:/bin`)로 돌기 때문에, `omo`가 설치된 디렉터리(예: bun 전역 bin)를 위처럼 `env PATH=…`로 앞에 둔다. 빠지면 노드의 모든 호출이 `omo` 를 찾지 못해 실패한다(2026-10-18 실측).

릴리스 호스트 계정이 아닌 이 PC의 다른 계정 omo 로그인으로 답하게 하려면(예: 노드 정기 작업을 그 일을 맡은 계정 몫으로 돌리고 싶을 때, 또는 한 계정의 사용량이 다 찼을 때) 노드 설정은 그대로 두고 같은 줄의 강제명령만 `sudo -n -u <계정> -H env PATH=<그 계정 omo-bin-dir>:/usr/bin:/bin … SSH_CONNECTION=\"$SSH_CONNECTION\" <relay-script-absolute-path>`로 바꾼다. 그 계정이 바깥에 프록시로만 나가면 프록시 변수(`HTTPS_PROXY`·`NO_PROXY` 등, Node 는 `NODE_USE_ENV_PROXY=1`)도 `env` 에 함께 둔다. sudo 는 환경을 비우므로 `SSH_CONNECTION` 을 넘기지 않으면 기록의 접속 출발지가 `local` 로 남는다. 러너는 그 계정 홈에서 돌므로 슬롯 잠금과 `calls.jsonl` 도 그 계정 `~/.dori/omo-relay/` 에 생긴다. 릴리스 호스트 계정이 그 계정으로 암호 없이 sudo 할 수 있어야 하고, 스크립트 경로는 그 계정이 읽을 수 있어야 한다. 되돌리기는 강제명령을 위의 `env PATH=…` 형태로 되돌리는 것뿐이다.

노드는 처음 접속에서도 호스트 키를 추측하지 않는다. 릴리스 호스트가 곧 중계 대상이므로
배포기가 릴리스 호스트의 `/etc/ssh/ssh_host_ed25519_key.pub`를 대상 호스트 이름과 함께
한 줄로 만들어 승인 지문에 묶고, 노드에는 전용 `~/.config/autophagy/omo-relay/known_hosts`(0600)로만 깐다.
클라이언트는 `StrictHostKeyChecking=yes`·`UserKnownHostsFile=<그 파일>`·`GlobalKnownHostsFile=/dev/null`로
그 한 줄만 믿는다. 승인되지 않은 키나 다른 호스트의 키는 설치 단계에서 거부되고,
릴리스 호스트와 중계 대상이 다르면 접속이 실패한다(조용히 믿지 않음). 노드에서 따로 손댈 단계는 없다.

## 동작과 실패 예

- 밤 메일 분류가 프롬프트를 SSH stdin으로 보낸다. 이 PC는 빈 0700 임시 폴더에서
  `omo -p --mode json --no-tools --no-extensions --no-skills --no-context-files
  --no-session --offline --system-prompt <고정 문구>`로 답한다. 모델 인자는 없다.
  omo 플러그인(내장 기억 포함)은 환경변수 `OMO_SENPI_DISABLED=1`로 끈다. npm판 omo는 `--no-extensions`에도 플러그인을
  싣기 때문에, 이 변수가 빠지면 몇 KB 넘는 프롬프트가
  `~/.omo/memory/transient-runs`에 남고, 종료 때 도는 기억 정리가 답을 낸 뒤에도 omo를 붙잡아 300초 시간 초과(rc 124)로
  끝난다(2026-11-12 mail-daily-digest 실패 실측). 플러그인이 등록하는 `--omo-senpi-*` 옵션으로 끄지 않는다. 바이너리판은
  `--no-extensions`면 플러그인을 싣지 않아 그 옵션을 `Unknown option`으로 거부하고, 모든 호출이 rc 1로 끝난다(2026-12-23, 5.1.183).
  `agent_end.messages` 또는 `message_end.message`의 마지막 assistant에서 텍스트와
  실제 provider/model을 읽어 `{text, provider, model}` JSON 하나만 돌려준다.
- 256 KiB 초과는 rc 2, 동시 두 슬롯이 차면 rc 75, 실행 300초 초과는 rc 124다.
- 프롬프트는 omo 에 따로 연 파이프와 쓰기 스레드로 넘긴다(디스크에 안 남음). 예전에는 0.5초 폴이 한 번 지나면 `communicate()` 재호출이 표준입력 쓰기를 멈춰, 파이프 버퍼 64 KiB 를 넘는 프롬프트는 반만 가고 끝(EOF)이 안 와서 omo 가 300초를 다 기다렸다(2026-11-20, 120 KB Plaud 필드 추출: 60 KB 는 6초, 70 KB 넘으면 매번 rc 130).
  노드 쪽 호출자가 끊거나 죽으면(예: 유돌이 recall 을 포기) 노드 ssh 가 함께 죽고, 이 PC 러너는 그 연결이
  끊긴 것을 보고 omo 와 그 자식까지 멈춘 뒤 rc 130 을 남긴다. 시간 초과도 자식까지 함께 멈춘다(2026-11-01 Q433).
  접속 실패·시간 초과·busy·429는 30초 뒤 한 번만 재시도한 뒤
  `CodexUnavailableError`로 다음 작업에 양보한다. 빈 답은 `CodexError`다.
- 연속 실패 워커 3개(한 워커의 여러 호출·재시도는 한 틱) 또는 30분 지속 실패를
  다음 결과 관측 시 기존 `owner_notice`로 한 번 알리고, 회복도 한 번 알린다.
  전송 실패는 다음 결과에서 재시도한다. doctor의 `primary-model`은 온라인 검사에서
  `이 PC 대신 호출: 닿음/안 닿음`을 표시한다. 빈 stdin 프로브는 모델을 부르지 않는다.

`~/.dori/omo-relay/calls.jsonl`(0600)은 시각·접속 출발지·rc·초·답한 모델·입출력
바이트 수만 남긴다. 프롬프트·답변 본문은 기록하지 않고 임시 폴더는 종료 시 지운다.
로컬 작은 실호출 `say 5`가 반환한 wire 형식은
`tests/unit/fixtures/omo-relay-answer.json`에 있다(본문 `5`, 인증정보 없음).

관련: `automation/omo_relay/`, `automation/omo_relay_release.py`,
`tests/unit/test_omo_relay*.py`, `configs/routing-policy.md`.
