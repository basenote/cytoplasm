# 후속 과제

> **이 저장소가 지금 손댈 수 있는 열린 작업만** 남긴다. 소유자·노드에서만 닫히는 것, 동결·벤더에 막힌 것,
> 조건이 충족되기 전에는 조치하지 않는 것, 이미 닫힌 것은 전부 [follow-ups-deferred.md](follow-ups-deferred.md) 로 옮겼다.
> 현황판은 [features.md](features.md), 완료 기능은 [done.md](done.md).

> 기능 단위 묶음 항목으로, 불릿마다 "문제 → 조치" + 영향 범위·심각도를 적는다. 상세 규칙: 루트 `AGENTS.md`「후속 과제 기록 규칙」.
> **2026-08-26 분리**: 열린 105건을 전수 재판정해 84건을 보류 문서로 옮기고, 저장소에서 고칠 수 있는 16건은 실제로 고쳤다.
> 문서가 줄지 않던 기계적 원인은 회계 가드였다 — `tests/unit/test_features_board_conformance.py` 의 A9 가 FS3 baseline
> (`4716602d`)의 불릿 삭제를 막는다. 그래서 **삭제가 아니라 이동**으로 처리하고, 가드가 두 문서를 합쳐 읽도록 고쳤다.
> 원 묶음 `##` 헤딩을 양쪽에서 그대로 유지하는 것이 그 가드의 대조 키다.

## 기관메일 대용량 첨부 상태 보기에서 남긴 것 (2026-12-14)

- **낮음 · 첨부 보관 복구가 만료된 대용량 링크도 다시 받으려 한다**: #327 로 `mail-get` 은 본문 상자의 기한(웹메일 시각)이 지난 대용량 링크를 `expired` 로 보이고, 수집 재시도는 시도 횟수대로만 멈춘다(잠깐 뜬 안내 페이지로 받을 파일을 버리지 않도록 일부러 그렇게 둠). 그런데 첨부 보관 복구(`skills/mail/scripts/mail_attachment_retry.py` `recover`)는 최근 14일 실패 행을 자기 시도 상한(`MAX_ATTEMPTS`)까지 다시 받으므로, 이미 기한이 지난 링크에도 틱마다 몇 번 더 내려받기를 걸고 끝내 소진 통지를 낸다 → 복구가 메일 Markdown 의 상자 기한을 `mail_wrapper_read.large_link_expiry` 로 읽어, 기한이 지난 대용량 링크는 시도 없이 건너뛰고 소진 통지 대신 만료로 기록한다. 영향: 만료 링크마다 헛 내려받기 몇 번과 불필요한 소진 통지 한 번 · 심각도 낮음.

## 기관메일 느린 페이지 분류 보강에서 남긴 것 (2026-12-14)

- **낮음 · 로그인 페이지를 떠나지 않은 실패는 여전히 미정이다**: mailon `login.py` 는 로그인 제출 뒤 25초 안에 `/integrated/login` 을 떠나지 않으면 `login did not leave` 를 남기는데, 잘못된 OTP 와 멈춘 제출을 가리지 못해 `unclassified` → `auth_or_browser_error` 이고 정기 작업 고장은 두 번째 연속 실패에 열린다. 2026-12-13·14 두 번 모두 느린 구간이었고 앞뒤 로그인은 같은 자격증명으로 성공했다(성공 로그인의 제출→성공은 3주 2,279번 중 최대 11초라 대기를 늘려도 풀리지 않는다). → 진짜 거부 한 번을 관측해 웹메일이 내는 거부 표시(문구·대화상자)를 확인한 뒤, 그 표시가 있으면 `login_error`, 없으면 브라우저 쪽으로 가르는 판정을 `login.py` 에 넣는다. 영향: 느린 날 고장이 한 시간 유예 없이 열릴 수 있음 · 심각도 낮음.

## 도리 기본 설치 리드 하나에서 남긴 것 (2026-12-12)

- **중간 · 새 공개 설치에는 비서 명령이 부르는 노드 게이트가 없다**: 리드(또는 고른 유도리) 지침의 `mail-compose`·`calendar-request`·`mail-sync` 같은 명령은 이미 cytoplasm 노드(유돌 게이트·문지기)가 있는 곳에서만 돈다. `automation.install.dori` 는 root 없이 도리만 깔고 게이트를 깔지 않는다(예전 리드+유돌 기본도 같았다). → 게이트 없는 설치에서 그 명령이 무엇을 답하는지(거절 문구·설치 안내)를 정하고, 리드 지침이나 설치기 끝의 「다음:」 줄에서 게이트 준비 길을 안내한다. 영향: 노드 없이 도리만 깜 새 설치자의 비서 일.

## 다이제스트 나중 회신 다시 대조에서 남긴 것 (2026-12-11)

- **낮음 · 보관된 스레드 안 카드 고치기가 세 곳에 따로 있다**: 새 `triage_confirm.edit_card`(열고 → 고치고 → 다시 보관)와 같은 400/50083 처리가 `triage_supersede._mark`(고친 뒤 다시 보관하지 않음)와 `triage_approval_gate._add_reactions`(반응)에 따로 있다 → `_mark` 를 `edit_card` 로 바꾸고 보관 판정을 한 함수로 모은다(실패 문구·시험 기대값이 바뀌므로 따로 한다). 영향: 고칠 때 세 곳을 같이 봐야 함 · 심각도 낮음.

## plaud 늦은 전사 수리에서 남긴 것 (2026-11-27)

- **중간 · 긴 녹음이 이미 돌고 있으면 짧은 녹음은 그 잡이 끝날 때까지 기다린다**: 차례 규칙은 다음 슬롯부터 짧은 녹음을 앞세우지만, 하루짜리 조각의 로컬 전사가 시작되면 그 잡(최대 1시간)이 `pipeline_lock` 을 쥐고 끝나야 다음 틱이 짧은 녹음을 잡는다 → 긴 녹음을 창 몇 개 단위로 끊어 슬롯을 돌려주는 방식을 검토한다. 영향: 짧은 녹음 노트가 최대 약 1시간 늦어진다.
- **낮음 · 저널이 며칠 만에 사라진다**: 2026-11-26 조사 때 남은 plaud-sync 저널은 11/21 17:05Z 부터였고 11/20 줄은 없었다(노드 journald 보존 한도). 이번 수리로 발견·전사 시작·끝 줄을 남기지만 그 줄도 같은 보존 한도를 따른다 → 발견·전사 시각을 상태 레코드에도 남길지(`plaud_created_at`·`duration_ms` 다음 단계) 검토한다.
- **낮음 · 전사 교정 명령은 긴 전사본도 통째로 받는다**: 기본 꺼짐인 교정 명령(`transcript_corrector.CommandCorrector`, 노드 설정 파일이 있을 때만)은 추출과 달리 크기 상한 없이 전사본 전체를 stdin 으로 받는다 → 그 명령이 omo 중계를 거치는 노드에서는 하루짜리 전사본이 입력 상한(256 KiB)에 걸려 교정이 원문 그대로 돌아온다(fallback). 켜기 전에 같은 상한을 둔다.

## plaud 긴 녹음 잡 상한 수리에서 남긴 것 (2026-11-20)

- **중간 · 창마다 whisper 가 녹음 전체 wav 를 읽는다**: 로컬 전사는 녹음을 15분 창으로 나눠 창마다 `whisper-cli -ot <시작> -d <길이>` 를 띄우는데, 입력은 매번 전체 16 kHz wav 다. 23시간 녹음(창 96개)에서 whisper 프로세스가 창마다 약 15 GB 를 잡고 창 하나에 약 50초가 걸렸다 → 창마다 그 구간만 잘라(ffmpeg `-ss`/`-t` 또는 wav 바이트 범위) 넘기면 메모리와 시간이 창 길이에 비례한다. 영향: 수 시간 넘는 녹음의 전사 시간·메모리, 보통 회의(1~2시간)에는 작음 · 심각도 중간.
- **낮음 · 화자 분리는 이어 하기가 없다**: whisper 창은 창 캐시로 다음 시도가 이어 받지만, 화자 분리는 전체 wav 를 한 번에 다시 돌린다(`stt_diarize.diarize`, 상한 `SPEECHTOTEXT_DIARIZE_TIMEOUT` 14400초). 잡 상한(3600초) 안에서 화자 분리만으로 시간을 다 쓰는 녹음은 시도마다 같은 일을 반복하다 클라우드 전사로 폴백한다 → 화자 분리 결과도 오디오 해시 키로 캐시하거나, 남은 시간이 모자라면 화자 분리 없이 전사본을 내는 선택을 검토한다. 영향: 아주 긴 녹음의 로컬 전사 완료 여부 · 심각도 낮음.

## 카톡 소유자 근거에서 확인한 구조 개선 (2026-11-16)

- **낮음 · 유도리 강제 명령 모듈이 크다**: `automation/yoodori_gate/yoodori_read_gate.py`가 명령 문법·작업 실행을 한 파일에 둔다 → 명령 파싱과 실행 책임을 별도 단위로 나누고 기존 게이트 회귀 테스트로 동작을 보존한다. 영향: 유지보수·검토 비용만, 이번 카톡 근거 동작에는 영향 없음 · 심각도 낮음.

## 기관메일 느린 보통 첨부 받기에서 남긴 것 (2026-11-16)

- **낮음 · 이미 5번 실패한 옛 보통 첨부는 다시 받지 않는다**: 화면 안 받기가 30초에 끊겨 `fail` 로 남은 보통 첨부 가운데 수집 시도가 5번에 이른 행(11/16 노드 state.db 에서 2건, 10월 메일)은 수집 재시도(`retry_failed_attachments`, 대용량 링크만 10번)와 보관 복구(`mail_attachment_retry.recover`, 최근 14일·MailOn 5번 미만) 모두 건너뛴다. 이번 고침은 새로 실패하는 첨부와 아직 5번 미만인 첨부만 살린다 → 대용량 링크처럼 `CDP command timed out` 으로 실패한 행에 한 번 더 시도 예산을 주는 힐을 `heal.py` 에 둔다. 영향: 그 2개 첨부가 Drive 보관에 없음 · 심각도 낮음.

## 보관된 스레드 카드 반응 수리에서 남긴 것 (2026-11-04)

- **낮음 · 한 채널에 결정 전 카드가 여럿이면 가장 새 카드만 ✅⛔ 를 다시 채운다**: `fill_missing_reactions` 는 옛 카드가 되살아나 같은 메일이 두 번 나가지 않도록 채널마다 가장 새 카드만 본다. 다이제스트 스레드처럼 서로 다른 메일 카드가 한 채널에 모이면 앞 카드의 빠진 반응은 채우지 않는다 → 같은 요청(같은 형 스레드·같은 메일)끼리만 "더 새 카드"로 비교하도록 좁힌다. 영향: 그런 카드는 게시 때 반응이 실패했을 때만 버튼 없이 남음 · 심각도 낮음.

## 메일 카드 스레드 이름 제한 수리에서 남긴 것 (2026-11-04)

- **낮음 · 반쯤 올라간 카드 회수는 알림 꼬리(`notice`)가 없는 카드만 찾는다**: watch tick 은 `notice` 없이 다시 게시하므로, 증거·제외 수신자 꼬리가 붙어 올라간 카드는 글 바이트가 달라 `APPROVAL-ADOPT-MISS` 로 남는다 → 초안에 꼬리를 저장해 같은 바이트로 찾는다. 영향: 그런 카드는 예전처럼 posting-journal-stale 로 멈춤 · 심각도 낮음.

## 회귀 은행 실패 다섯 개 수리에서 남긴 것 (2026-11-02)

- **낮음 · `deploy_lab_node.sh` 는 출처 확인 없이 부른 체크아웃의 러너와 `bank_state.py` 를 그대로 깐다**: 「배포 provenance 규칙」의 명시 예외라 `deploy_provenance_check` 를 부르지 않고, 체크아웃 전체를 하네스로 rsync 한 뒤 `remote_bank_runner.sh` 와 노드 agent 홈의 `bank_state.py` 를 그 체크아웃에서 복사한다. 하네스는 러너가 매 회 서명된 릴리스 트리로 다시 맞추지만 러너 자체와 `bank_state.py` 는 다음 수동 설치까지 그대로 남는다(2026-11-02 재설치 때 체크아웃은 origin/main 보다 뒤였고 두 파일은 우연히 같았다) → 러너·`bank_state.py` 복사 단계에만 `deploy_provenance_check` 를 걸고, 작업 트리를 시험하는 하네스 rsync(`REGRESSION_BANK_REFRESH=0`)는 예외로 남길지 정한다. 영향: 뒤처지거나 더러운 체크아웃에서 깐 러너가 주간 실행을 계속 맡을 수 있음 · 심각도 낮음.

## 릴리스 카드 버튼 답에서 남긴 것 (2026-11-12)


## 릴리스 형 명령 전환에서 남긴 것 (2026-11-02)

- **낮음 · `release.sh` 의 호스트 스위치 판독도 호출한 곳의 다른 체크아웃에 가려질 수 있다**: 스위치마다 `PYTHONPATH="$SCRIPT_DIR/.." python3 -B -m automation.<스위치>` 를 cwd 에서 돌리는데, `python3 -m` 은 cwd 를 먼저 보므로 다른 체크아웃에서 실행하면 그 체크아웃의 옛 모듈이 판정한다. 형 명령 첨부 단계는 이번에 `cd` 로 고쳤다(격리 QA 에서 실제로 `No module named automation.release_command` 로 멈춤) → 스위치 판독도 같은 `cd` 로 묶는다. 영향: 메인 체크아웃이 아닌 곳에서 릴리스할 때 옛 스위치 판정 · 심각도 낮음.
- **낮음 · 카드를 올리던 `release_approval request` 가 아직 호출할 수 있다**: `release.sh` 는 더 이상 부르지 않지만 하위 명령·`ReleaseRequestGate`·카드 렌더 v7/v8 생산 경로와 그 시험이 남아 있다(저장된 카드 재생은 필요) → 생산 경로만 걷어내고 재생 경로·시험은 남긴다. 영향: 실수로 카드를 올릴 수 있는 길이 남음 · 심각도 낮음.
- **낮음 · 릴리스 결과 알림이 형 명령 글의 스레드가 아니라 형 채널 한 줄로 간다**: 적용 알림은 지금처럼 `release_applied_notice` 의 「✅ vX.Y.Z 적용됨 — 요약」 한 줄이다. 리드에게 보고한 설계는 형 명령 글에 답글이었다 → 승인 기록의 `channel_id`·`message_id`(형 명령 글)로 같은 스레드에 한 줄을 더 달지 형 채널 한 줄로 충분한지 정한다. 영향: 형이 명령한 스레드에서 결과를 바로 못 봄 · 심각도 낮음.

## 대시보드 아이콘·이름 바꾸기에서 남긴 것 (2026-10-31)

- **중간 · 기관메일 동기화가 없는 계정에서 띄운 대시보드는 첨부가 있는 근거 하나 때문에 빈 응답을 준다**: `server._servable` 이 첨부마다 `_stored` → `cli` 의 `sources.mail_attachment` 를 부르는데, 기관메일 `state.db` 가 없으면 그 함수가 `ProjectBoardError` 를 던지고 요청 처리 스레드가 죽어 브라우저는 `ERR_EMPTY_RESPONSE` 를 받는다(운영 노드는 메일 동기화가 있어 안 보이고, 새 설치나 메일을 켜지 않은 설치, 실데이터 사본 QA 에서 난다) → 첨부 조회 실패를 「건넬 수 없는 첨부」로 보고 칩만 빼도록 `_stored` 에서 그 오류를 받는다(첨부 내려받기 경로는 지금처럼 오류를 낸다). 영향: 메일 동기화 없는 설치에서 대시보드가 아예 안 열림 · 심각도 중.
- **낮음 · `test_document_ocr_relay.py::test_relay_hands_the_file_over_and_prints_the_answer` 가 가끔 빈 답을 읽는다**: 시험의 가짜 중계기가 답 파일을 `write_bytes` 로 바로 쓰는데(만들기와 쓰기 사이 틈), `document_ocr.relay` 는 `is_file()` 이 참이 되자마자 읽는다. PR #204 의 CI verify 에서 한 번 `'' == '# 표…'` 로 실패했고 같은 시험이 직전 푸시와 로컬 5회는 통과했다 → 가짜 중계기를 임시 이름 + `os.replace` 로 쓰게 하고, 실제 중계기도 답을 원자적으로 놓는지 확인해 아니면 읽는 쪽이 빈 파일을 기다리게 한다. 영향: CI 가 무관한 PR 을 가끔 막음(실제 중계기가 비원자 쓰기면 OCR 답이 비어 보일 수 있음) · 심각도 낮음.

## 메일 열 때 받는 사람 보기에서 남긴 것 (2026-10-30)

- **낮음 · `skills/mail/vendor` 를 `sys.path` 에 넣는 시험이 저장소 `tests` 패키지를 가린다**: `vendor/tests` 는 `__init__.py` 가 있는 일반 패키지라 이름공간 패키지인 저장소 `tests` 보다 먼저 잡힌다. 그래서 `test_mailon_large_box_and_buttons.py` 와 `test_yoodori_gmail.py` 를 한 프로세스에서 차례로 돌리면 `from tests.unit.test_yoodori_gate import ORIGIN` 이 깨져 11건이 실패한다(병렬 `-n auto` 에서는 워커 배치에 따라 숨는다) → vendor 를 경로에 넣는 시험들이 `test_mail_get_recipients.py` 처럼 `mailon` 패키지만 직접 올리게 바꾼다. 영향: 직렬 실행·워커 배치에 따라 시험이 흔들림 · 심각도 낮음.

## 대시보드 탭 정리에서 남긴 것 (2026-10-23)

- **낮음 · 세션 탭의 분야·플랫폼 묶음 줄은 눌러도 어디에도 가지 않는다**: 세션 피드는 메타데이터만 싣고(분야·건수·시각, 스레드 링크·id 없음) 줄은 집계 카드라 갈 곳이 없다. 폰에서는 묶음 14개가 모두 펼쳐진 채 시작해 화면이 길다(실측 3만 px) → 처음에는 「먼저 볼 것」만 펼칠지, 줄에 도리 방 스레드 링크를 실을지(수집기가 링크를 빼는 설계를 바꾸는 일) 형에게 묻는다. 영향: 세션 탭 읽기 편의 · 심각도 낮음.

## 전사 recall 교정에서 남긴 것 (2026-10-22)

- **중간 · 이름 가드가 소리 차이가 큰 맞는 교정도 막는다**: 50분 실측에서 가드가 막은 9건 대부분이 자모 거리 3 이상의 맞는 용어 교정이었다(다른 사람 이름 교체는 0건) → 형이 지적한 쌍은 장부로 가드 없이 들어가므로, 장부에 없는 용어의 가드를 넓힐지 장부가 쌓인 뒤 30분 넘는 녹음 3건 이상으로 다시 재서 정한다. 영향: 고칠 수 있는 오기가 남음 · 심각도 중.

## 주간 연구 동향 노드 제거 후 남긴 것 (2026-10-21)

- **낮음 · report 스킬 Drive 묶음 이름이 `주간연구동향`이다**: 요청형 보고서(`skills/report/scripts/report_cli.py`)가 `autophagy/주간동향/<연도>/<주>_주간연구동향/`에 올라가, 공도리가 맡는 주간 연구동향 보고서와 이름이 겹친다 → 형 Drive의 기존 폴더를 옮길지 함께 정해 묶음 이름을 `주간보고` 같은 이름으로 바꾼다(`drive_taxonomy`·`test_report_skill.py`·`test_drive_outputs.py` 동시 수정). 영향: 이름 혼동만, 동작 정상 · 심각도 낮음.

## 기관메일 큰 첨부 복구 시간 수리에서 남긴 것 (2026-11-19)

- **중간 · 첨부 복구의 실패 이유가 어디에도 남지 않는다**: `mail_attachment_retry.fetch_attachment` 는 받는 프로세스의 출력을 버리고, 실패하면 MailOn 행을 고치지 않아 수집 쪽 마지막 오류(`after 90s`)만 남는다. 11/19 경보도 그래서 원인이 90초 상한으로 보였다 → 실패한 복구의 마지막 오류 한 줄(메일 내용 없이)을 보관 상태 DB 나 MailOn 행에 남긴다. 영향: 진단 지연 · 심각도 중간.
- **낮음 · 강제로 끝난 받기의 조각은 지워지지 않는다**: 받는 프로세스가 강제로 끝나면(틱 제한, 디스크 부족 등) `<첨부>.part` 가 그대로 남는다(11/19 노드에 24 MB 하나) → 복구가 시작할 때 그 첨부 폴더의 오래된 조각(예: 6시간 넘은 것)을 지운다. 영향: 빠듯한 디스크 · 심각도 낮음.

## 기관메일 수집 시간 초과 수리에서 남긴 것 (2026-10-21)

- **중간 · 보낸메일함 32통을 틱마다 다시 읽는다**: `mailon/main.py` `_sync_folder` 는 받은메일함에 이미 기록된 uid 를 보낸메일함 건너뛰기 목록에 넣지 않아(uid 가 전역 키), 같은 32통의 본문·첨부를 매 틱 다시 받고 마크다운을 다시 쓴다(첨부 하나는 시도 139번) → 첨부는 이번 재시도 간격으로 멈췄지만, 메일 자체를 다시 읽지 않게 하려면 `(folder, uid)` 복합 키 이전 또는 다른 폴더 기록 uid 를 건너뛰기 목록에 넣는 방법을 정한다. 영향: 틱마다 10초 안팎 낭비 · 심각도 중.

## 문서 글자 읽기(OCR) 연결 후속 (2026-10-21)

- **중간 · 개인 RAG 는 markdown 만**: `automation/rag_ingest/sources/files.py` 는 `*.md` 만 훑는다 → pdf·hwp 참고자료를 RAG 에 넣으려면 소스에서 `extract_document` 로 본문을 만든 뒤 같은 청크 경로로 넣는다(기본 꺼짐 소스 설정).
- **낮음 · 글자 읽기 중계기는 이 저장소 밖 설치**: 노드의 OCR 은 운영자 계정 사용자 서비스 `dori-ocr-relay`(받는 계정 목록에 agent 포함)와 GPU 큐 작업에 기대며, 이 저장소의 설치·배포기는 그것을 만들지 않는다 → 새 노드나 운영자 호스트 이전 때는 스위치를 켜기 전에 중계기·받는 계정 목록을 먼저 갖추고, 없으면 첨부 읽기가 30분 뒤 "글자 읽기로도 본문을 얻지 못했습니다"로 끝난다(동작 실패이지 데이터 유출은 아님).

## 캘린더 같은 일정 중복 방지 후속 (2026-12-01)

- **낮음 · 동시 ✅ 경합**: 같은 일정의 두 초안이 같은 몇 초 안에 실행되면(카드 ✅와 `owner-create`가 동시에) 둘 다 실행 직전 조회를 통과해 일정이 둘 생길 수 있다. confirm 실행 전체를 감싸는 잠금은 없다 → 실제로 관측되면 생성 실행을 캘린더 id 단위 잠금으로 감싸거나, 나중 것을 기존 삭제 카드로 묻는다(카드 없는 자동 삭제는 하지 않는다, PR #163 리뷰 ②). 영향: 드물게 같은 일정 둘, 소유자가 하나를 지우면 됨.

## 캘린더 기본색 개인 일정 예외 (2026-10-20)

- **중간 · 개인 일정 예외(기본색 유지)**: 지금 기본색은 생성 경로 전체에 적용되고 개인·업무 분류기는 없다 → 업무 메일 digest/card에서 노드가 만드는 일정만 세이지로, 개인 일정(기일·생일·모임·병원·미용)은 기본색(기본 파랑)을 유지하도록 후속으로 구분한다. 혼용 노드는 예외 구현 전 전역 기본색을 켜지 않는다.

## v2.6.6 노드 전환 묘비 정리 (2026-10-20, 이슈 #150)

- **낮음 · 호환 묘비 제거**: v2.6.6 노드의 옛 `pin_import_root.sh` 가 은퇴 파일 4개를 요구해
  `automation/interop/` 에 묘비(`external_effect_gate.py`·`policy_paths.py`·`plugin_shim/`·`hermes_plugin/`)를
  두었다 → v2.6.7 이전 세대에 머문 노드가 없고 각 노드의 `retired-interop-v1` 정리(드롭인 제거)가 끝난 것을
  확인한 뒤 묘비와 `tests/unit/fixtures/legacy_v2_6_6/`·관련 시험을 함께 지운다.

## v2.6.7 승인 스레드 정리 후속 (2026-10-19)

- **낮음 · general RequestThread F1**: 비메일 생산자(외부 초대가 아닌 calendar·budget)는 재사용한 소유자 스레드에 카드를 게시해도 결정 접두어를 제거하지 않는다 → 각 카드 POST 직후 `origin_notice.resume_thread`/`rename_thread`를 호출한다. 영향은 낮음: 실제로 관측된 재사용은 메일뿐이며, v2.6.7에서는 메일 경로를 수정했다.

## 최소 감시 CI에서 확인한 기존 배포 진단 누락 (2026-10-18)

- **낮음 · 배포 거부 진단, CI 차단**: `automation/legacy_services/deploy.sh`와
  `automation/omo_relay/deploy.sh`는 호스트 미지정 시 SSH 전에 exit 3으로 멈추지만
  표준 `DEPLOY-BLOCK` 진단을 출력하지 않는다. 기준 커밋과 동일한 두 파일에서
  `test_deploy_host_fail_closed_all`의 해당 두 사례가 실패한다. 실행·승인 우회 문제는
  아니다. 조치: 기존 배포기와 같은 호스트 미지정 진단을 출력하고 전수 회귀를 통과시킨다.
  최소 감시 변경 범위 밖이라 이 작업에서는 배포기를 고치지 않았다.
## 기관메일 10분 수집 착지 후 남긴 것 (2026-10-19)
- MailOn 로그인 세션 재사용(쿠키 저장)으로 로그인 횟수 줄이기 — 지금은 실행마다 새 agent-browser 세션을 만들고 닫을 때 프로필을 지워 쿠키가 남지 않는다(`skills/mail/vendor/mailon/browser.py` `unique_session_name`·`ephemeral`). 재사용하려면 수집 전용 고정 프로필 + 세션 만료 감지 + 발송 세션과의 격리를 새로 설계해야 해서 이번 범위에서 뺐다. 영향: 10분 주기 하루 약 100번 로그인(전보다 8배). 조치: 1~2주 운영하며 MailOn 쪽 로그인 거부·추가 인증이 보이면 이 설계를 먼저, 5분 주기는 그 뒤.

## 기관메일 대용량 첨부 수집 고침 후 남긴 것 (2026-10-19)
- **중간 · 1KB 미만 '저장됨' 대용량 첨부**: 노드 state.db 에 네이버 대용량 메일 링크 82건, Mailplug 대용량 링크 40건이 1KB 미만 파일로 `ok` 기록돼 있다(만료 안내·리디렉트 HTML 로 추정, 이번 HTML 거부는 새로 받는 것만 막는다). 영향: 메일 목록에는 첨부가 있는 것처럼 보이고 Drive 에도 그 작은 파일이 올라갔을 수 있다. 조치: 저장 파일 머리가 HTML 이면 실패로 되돌리는 정리를 heal 에 더하고, 네이버 대용량 링크가 받는 방식(리디렉트·쿠키)을 확인한다.
- **낮음 · 다른 메일 서비스의 대용량 링크 미지원**: 다른 대학·기관 메일 서버와 카카오워크·다음 등의 대용량 링크(약 37건)는 웹메일 화면 안 내려받기가 다른 주소라 실패로 남는다. 영향: 그런 메일의 큰 첨부는 링크만 남는다(대부분 이미 만료). 조치: 서비스별로 로그인 없이 받을 수 있는지 확인해 대용량 호스트로 등록하고, 로그인을 요구하면 형 판단을 받는다.
- **보통 · 만료 링크 무한 재시도·형 미통지**: 보낸 쪽 대용량 링크가 만료되면(HTML "download has expired" 응답)
  `scraper.py` 재시도 조건(`attempts < max` 또는 대용량 링크)이 대용량 링크를 끝없이 다시 받아 10분마다 같은 실패를 내고,
  형에게는 저장되지 않은 첨부가 있다는 말이 가지 않는다 → 만료 HTML 응답을 영구 실패로 분류해 재시도를 멈추고
  기존 소진(exhausted) 경로로 한 번만 알린다. 2026-10-19 첫 치유 수집에서 3건이 이 상태였다.

## 자동 쓰기 공용 경로의 후속 연결 (2026-10-18, Q233)

- **중간 · 다음 릴리스 기능 확장**: 이번 자동 쓰기는 Plaud만 연결했다. Q233
  "6개 다 카드 없이 바로 + 하루 요약에 남기기"에 따라 calendar(소유자 본인 일정만)·todo·
  wiki·Obsidian 노트 요청·project board 제안·`effect_request drive-save`가
  `automation.auto_write.record(kind, Entry)`와 종류별 릴리스 스위치·21:30 요약을 재사용하도록
  연결한다. 공유·외부 초대·메일은 기존 승인 경계를 유지해야 한다. 현재 연결되지 않은 종류는
  스위치를 거부하므로 승인 우회는 없다. [Plaud 공용 기반 소개](기능소개/plaud-노트-자동-쓰기.md).

## 모든 요청 승인 경로 착지 후 남긴 것 (2026-10-17)

- **중간 · 도구 공백(승인 경로 아님)**: 형이 "메일이랑 카톡 올려"라고 했을 때 카카오톡 방(옥도리방) 게시는 오토파지에
  연결된 도구가 아예 없다. 공용 `effect_request command` 도 실행할 명령이 있어야 카드를 만들 수 있으므로 지금은
  "이 일을 할 도구가 없다"로 보고한다. 조치: 옥도리 쪽에 게시 API·CLI 가 생기면 그 명령을 `command` 카드로 받거나 전용
  경로를 만든다. 보안 문제 아님 — 외부효과는 계속 형 ✅ 뒤에만 나간다.
- **낮음 · 범용 명령 예외 판정은 낱말 기반**: `effect_request/policy.py` 의 형만 하는 일 목록은 명령·설명의 낱말로 판정한다.
  카드가 명령 전체를 보여 주고 ✅ 뒤에만 실행하므로 놓친 경우에도 승인 없이 나가지는 않는다. 조치: 실제 거절·통과 사례가
  쌓이면 목록을 보정한다.

## 업데이트 신뢰키 정체 경고 착지 후 남긴 것 (2026-10-16)

- **중간 · 외부 설치 기능 공백**: 자동 수렴(`release_rollback.apply_release_update`)은 코드 트리 교체·게이트웨이 재시작·스모크까지만
  하고, 홈 패키지 선언의 v2 `cron`·`file` 행(프로젝트 대시보드 cron 2개·사용자 유닛 등)은 소유자 워크스테이션의
  `deploy_all.sh` 만 놓는다. 그래서 제3자 서버는 최신 릴리스로 따라잡아도 새 홈 패키지 기능이 켜지지 않는다.
  이번에는 대시보드 수동 절차를 install.md 에 적었다. 조치: 노드 로컬에서 v2 홈 행을 수렴하는 경로(설치기 opt-in 컴포넌트나
  agent 계정 리컨실러)를 설계한다 — 권한 경계(ops→agent)가 걸려 별도 설계가 필요하다. 보안 문제 아님.

## 메모리 선택 검증 중 확인한 기존 린트 경고 (2026-10-14)

- **낮음 · 진단 노이즈**: 전체 Ruff 검사는 통과하지만 기존 7곳의 `noqa` 문법 경고가 남는다
  (`tests/unit/test_gateway_pair.py:15`, `test_repair_report_reconcile.py:3`,
  `test_entity_preflight_resolver.py:39,56`, `test_release_rollback.py:53`,
  `automation/repair/repair_report_reconcile.py:101`, `automation/group_roster/cli.py:137`).
  해당 규칙이 실제로 필요한지 확인한 뒤 올바른 코드 목록으로 좁히거나 불필요한 주석을 제거한다.
  이번 메모리 선택 변경이 만든 경고는 아니며 실행·승인 동작과 무관하다.
  근거: `docs/qa/MEMCHOICES/verification.md`.

## 현재 열린 항목 없음 (2026-08-31 전수 처리)

열린 19건을 병렬 수리로 17건 해소, 2건 재판정(BLOCKED — 기술이전 render 진리표는 KD 확인 선행, G8 분할 잔여는 FS3 재생 핀·동결 소유)했다.
2026-08-31 오후에는 제안서 노드 자율 구동 3건과 릴리스 승인 자동 완결의 낡은 pending 회복 1건도 해소했다.
전 이력은 [follow-ups-deferred.md](follow-ups-deferred.md) 의 해소 기록·BLOCKED 절에 있다. 새 후속 과제는 루트 `AGENTS.md`「후속 과제 기록 규칙」대로 여기에 다시 쌓는다.

## 2026-09-03 전수 처리 (후속 과제 스윕 4)

열린 29건(10묶음)을 mass-ulw DAG 22노드로 병렬 처리했다 — 20건 해소, OWNER 2·BLOCKED 2(repair 동결)·OBSERVE 5 이관.
기관메일 Gmail 회신 인용은 코드 없이 실측으로 닫혔다(`gws gmail +reply` 가 원문을 인용한다). 이관 사유와 해소 근거는
[follow-ups-deferred.md](follow-ups-deferred.md) 의 각 `## 원 헤딩` 아래 `↳ 처리(2026-09-03)` 줄에 있다.
착지 중 새로 발견한 것은 아래 묶음에 쌓는다.

## 후속 과제 스윕 4 착지 후 남긴 것 (2026-09-03)

> ↳ 2026-09-03 v1.1.0 세션에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 화자 식별(voice catalog ③) 착지 후 남긴 것 (2026-09-18)

> ↳ 2026-09-19 kanbanfix 통합 정산: 3건 해소(PR #505·#508·#523), 3건 OBSERVE(노드 카탈로그가 등록 1명 그대로), 1건 OWNER(`--reprocess` 재전사) 이관. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## plaud 파이프라인 실동작 검증 착지 후 남긴 것 (2026-09-05)

> ↳ 2026-09-05 후속 과제 스윕 5에서 4건 해소(PR #405·#412·#414) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## provenance 가드의 남은 이스케이프 경로 (2026-09-05)

> ↳ 2026-09-05 후속 과제 스윕 5에서 해소(PR #404) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 릴리스 승인 카드가 peer 시야에 있다 (2026-09-05)

> ↳ 2026-09-05 A+C 로 해소(소유자 결정: 인터롭은 필요하므로 peer 게이트웨이는 유지, B 는 채택하지 않음) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## peer 자가 스킬이 승인 심사 절차를 저작했다 (2026-09-05)

> ↳ 2026-09-05 후속 과제 스윕 5에서 2건 해소(PR #408·#409) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래. 프로브 판독 권한은 새 OWNER 항목으로 남겼다.

## 완결 타이머와 세션 release.sh 의 태그 경합 (2026-09-05)

> ↳ 2026-09-05 후속 과제 스윕 5에서 4건 해소(PR #406·#407) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 수리 티켓 t_bd0d3789 후속 (2026-09-03)

> ↳ 2026-09-03 v1.1.0 세션에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 2026-09-03 수리 스윕(메일 인용·다이제스트 GLM 폴백)

> ↳ 2026-09-03 v1.1.0 세션에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## LiteLLM GPT 전환과 헬스체크 정리 후 남긴 것 (2026-09-03)

> ↳ 2026-09-03 v1.1.0 세션에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래. 노드 래퍼 설치는 OWNER 항목으로 남았다.

## v1.1.0 편의 릴리스 착지 후 남긴 것 (2026-09-03)

> ↳ 2026-09-05 후속 과제 스윕 5에서 해소(PR #407) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 동결 해제·repair 재발 수리 착지 후 남긴 것 (2026-09-04)

> ↳ 2026-09-04 같은 세션에서 처리 — 수리 2건은 닫았고(상태 조회 전용 timeout · 새 카드가 이전 카드를 지목), 동결 4행에 걸린 1건은 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래 BLOCKED 로 옮겼다.

## 2026-09-04 plaud 구간 전사 수리 (t_4e3d6630) 잔여

> ↳ 2026-09-05 후속 과제 스윕 5에서 2건 해소(PR #410·#411) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래 해소 기록에 있다. 기존 빈 노트 upsert 승인은 그 문서의 OWNER 기록 그대로다.

## 용어 교정 문서 단계 이동 착지 후 남긴 것 (2026-09-05)

> ↳ 2026-09-05 후속 과제 스윕 5에서 OBSERVE 로 이관 — 새 본문을 쓰는 조건이 아직 성립하지 않았다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 2026-09-05 전수 처리 (후속 과제 스윕 5)

시작 시 열린 15건(7묶음)을 전부 처리했다 — PR #404~#412·#414로 14건 해소, 조건 미성립 1건은 OBSERVE 이관.
불릿은 지우지 않고 원 헤딩·본문 그대로 [follow-ups-deferred.md](follow-ups-deferred.md) 에 옮겨 `↳ 처리(2026-09-05)` 줄에 PR 근거를 붙였다.
PR #413은 동시 `--apply` 회귀의 release FIFO를 O_RDWR로 유지해 CI 경합을 닫았다(기존 후속 불릿 없음).
새 OWNER 1건·OBSERVE 1건은 보류 문서에, 저장소에서 손댈 수 있는 새 3건만 아래에 남긴다.

## 후속 과제 스윕 5 착지 후 남긴 것 (2026-09-05)

> ↳ 2026-09-06 후속 과제 스윕 6에서 3건 해소(PR #417·#418·#419·#420·#421) — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래 해소 기록에 있다.

## 2026-09-05 수리 스윕-4 후 남긴 것

> ↳ 2026-09-06 후속 처리 세션에서 해소 — `release_complete.sh` 가 워크트리 동기화 직후 origin/main 의 자기 사본으로 exec 한다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 2026-09-06 전수 처리 (후속 과제 스윕 6)

시작 시 열린 3건(1묶음)을 전부 해소했다 — 공개 반출 원장 경로순 정렬(PR #417), 200–250 LOC 구간 파일 분할(PR #418·#419·#421), 형제 import 편집기 진단(PR #420).
불릿은 지우지 않고 원 헤딩·본문 그대로 [follow-ups-deferred.md](follow-ups-deferred.md) 에 옮겨 `↳ 처리(2026-09-06)` 줄에 PR 근거를 붙였다.
스윕 5가 남긴 OWNER(peer 읽기 권한)는 PR #425로 저장소 쪽 설치 자산이 갖춰졌지만 기존 노드 설치는 소유자의 sudo 한 번이 아직 남아 OWNER 그대로이고, OBSERVE(화자 임계값)는 PR #422가 두 화자 확인 녹음으로 1.35를 검증해 닫았다.
기존 불릿 없이 발견한 결함 1건은 PR #424로 고쳤다 — 로컬 전사 노트 본문이 오프셋 없는 `get_file` UTC 를 현지 시각처럼 찍던 것. 이미 vault 에 쓰인 노트 3건의 보정은 OWNER 로 남겼다.
배포 관측 2건(deploy.sh 종료 코드와 최종 프로브의 불일치, 미선언 홈 산출물)은 보류 문서의 스윕 6 헤딩 아래 OWNER·OBSERVE 로 기록했다. 저장소에서 지금 손댈 열린 건은 없다. 증적: docs/qa/FU6/summary.md.

## 2026-09-08 전수 처리 (후속 과제 스윕 7)

시작 시 열린 13건(7묶음)을 mass-ulw DAG 11노드(병렬 lane 10 + 검증 1)로 처리했다 — 9건 해소, 1건 부분 해소(계측 완료·실측 대기),
OWNER 2·OBSERVE 2 이관. 불릿은 지우지 않고 원 `##` 헤딩·본문 그대로 [follow-ups-deferred.md](follow-ups-deferred.md) 에 옮겨
`↳ 처리(2026-09-08)` 근거 줄을 붙였다. 보류 문서의 OBSERVE·BLOCKED 69건도 전수 재판정해 66 STILL-DEFERRED · 1 NOW-ACTIONABLE ·
2 ALREADY-RESOLVED 로 판정했고, 그 1건(승인 단일성 E2E 재평가, OBSERVE#5)은 이 스윕이 바로 그 「다음 승인 생명주기 작업」이라
근거와 함께 재판정해 보류 문서에 기록했다. 착지 중 발견한 1건만 아래에 남긴다.

## 후속 과제 스윕 7 착지 후 남긴 것 (2026-09-08)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소: PR #508 이 완결 기능을 얹기 전에 SPLIT 커밋으로 CLI 책임을 나눴다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 라이프로그 전사·화자 품질 교정 착지 후 남긴 것 (2026-09-06)

> ↳ 2026-09-08 후속 과제 스윕 7에서 2건 해소(임계값 전제 재판정 · `text_of` 조립 판정) — 남은 1건(화자 상한 8)은 실측 선행이라 OBSERVE 로 이관했다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 전사 정확도 문서 공개 검사 잔여 (2026-09-07)

> ↳ 2026-09-08 후속 과제 스윕 7에서 해소 — 두 기능 소개 문서의 계정 홈 절대 경로를 설치별 자리표시자로 바꿨다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## mailon 런타임 드리프트 프로브의 수렴 안내 (2026-09-07)

> ↳ 2026-09-08 후속 과제 스윕 7에서 해소 — 프로브가 드리프트 방향을 판정해 런타임이 앞선 창에서는 `automation/release.sh` 를 안내한다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 스킬 편집기 import 해석 복구로 드러난 타입 부채 (2026-09-07)

> ↳ 2026-09-08 후속 과제 스윕 7에서 해소 — 지목된 9건이 진단에서 사라졌다(억제·설정 되돌림 없음). 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## cytoplasm 신규 노드 설치 보고에서 드러난 공백 (2026-09-07)

> 외부 설치자가 신규 설치기(`automation/install/`)로 처음 완주하며 보고한 6건 + 문서 공백 1건.
> 판정·우회·반영의 전문은 [신규 노드 설치에서 막히는 6곳](troubleshooting/신규-노드-설치-공백.md).
> **7건 전부 2026-09-07 에 해소했다** — 열린 항목 없음. 처리 근거는
> [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 라이프로그 화자 분리 정정 착지 후 남긴 것 (2026-09-07)

> ↳ 2026-09-08 후속 과제 스윕 7에서 1건 해소(재처리 노트 경로 고정), 2건은 OWNER·OBSERVE 로 이관했다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 설치 마법사·프로필 착지 후 남긴 것 (2026-09-08)

> ↳ 2026-09-08 설치기 착지로 이관 — 원문·처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 제안서 엔진 내제화 착지 후 남긴 것 (2026-09-08)

> ↳ 2026-09-08 후속 과제 스윕 7에서 1건 해소(샌드박스 사이드카), 엔진 공개 여부는 OWNER 로 이관했다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## healthcheck 래퍼 설치 자산의 non-root 운영자 결함 (2026-09-08)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소(PR #507): 하네스가 `--operator NAME` 을 받는다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## v1.6.0 릴리스 착지 후 남긴 것 (2026-09-08)

> ↳ 2026-09-08 후속 과제 스윕 7에서 2건 모두 해소 — 승인 뒤 tip 이 전진한 릴리스를 감사형 abandon 으로 자가 회수하고, 죽은 카드에 상태 회신을 남긴다([소개](기능소개/릴리스-승인-자가-회수.md)). 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 수리 스윕 5 착지 후 남긴 것 (2026-09-08)

> ↳ 2026-09-09 정산 — 3건 해소(PR #466 converge stderr · #468 원장 헤더 · #467 `_reference` 드롭 관측),
> 프롬프트 v5 요약 산문 준수 1건은 관측 조건 미성립으로 OBSERVE 이관. 원문과 처리 근거는
> [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 토큰 없이 설치 완주 착지 후 남긴 것 (2026-09-09)

> **2건 전부 2026-09-09 에 해소했다** — 열린 항목 없음. 원문과 처리 근거는
> [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.
> 이 반영이 만든 소유자 몫 1건(래퍼 재프로비저닝)은 같은 문서의 OWNER 항목에 있다.

## 수리 티켓 유실 사고 수정 중 발견한 인접 결함 (2026-09-09)

> ↳ 2026-09-09 정책 결정으로 해소 — 결론은 **켜지 않는다**이고 대체된 선행 구현을 삭제했다. 원문과 판단 근거는
> [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 문서 검토 안내의 전송 경계 (2026-09-11)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소(PR #513): 검토 안내 3종이 통지 파사드로 나간다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 소유자 메시지 계약 착지 후 남긴 것 (2026-09-12)

> ↳ 2026-09-19 kanbanfix 통합 정산: 3건 해소(PR #500·#504·#514), footer·publish 접두부 2건은 OBSERVE 로, 분할기 단일화 1건은 동결 파일(`automation/deploy-skill.sh`) 때문에 BLOCKED(PR #502 열림, 소유자 해제 대기)로 이관. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 승인 요청 안내 메시지·비공개 표면 허용경로 착지 후 남긴 것 (2026-09-09)

> ↳ 2026-09-19 kanbanfix 통합 정산: 장문 승인 첨부 1건 해소(PR #511, 실게시 C2 는 배포 뒤), 옛 카드 재게시는 노드 확인 선행 OWNER, `VerifiedRoute` 확장은 범위 결정 OWNER 로 이관. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 캘린더 카드 누락 백스톱과 통지 라우팅 착지 후 남긴 것 (2026-09-10)

> ↳ 2026-09-11 두 건 모두 해소 — 단위 테스트 홈 격리(`tests/unit/conftest.py`)와 리마인더의 요청 스레드 배달로 닫혔다. 원문과 판단 근거는
> [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## Google Tasks 합성 과제 유입 수리 중 발견한 인접 결함 (2026-09-11)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소(PR #498): 네 테스트의 Drive 실행 경계 스텁, 변이 증명 포함. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 반출 릴리스 노트 안내 착지 후 남긴 것 (2026-09-13)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소(PR #498): `tests/unit` executionEnvironment 와 선언 가드. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 워킹트리 전량 커밋 착지 후 남긴 것 (2026-09-14)

> ↳ 2026-09-14 같은 날 해소(소유자 지시 「gitignore 에 넣으면 좋을 것들 점검」) — `.omo/senpi-task/` 를 무시하고 인덱스에서 내렸다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## plaud ogg 형식 사고 착지 후 남긴 것 (2026-09-16)

> ↳ 2026-09-19 kanbanfix 통합 정산에서 해소(PR #501): 재확인 오류는 `last_recheck_error` 로 분리된다. 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## 2026-09-19 전수 처리 (kanbanfix 통합 정산)

시작 시 열린 22건(9묶음)을 전부 판정했다: 13건 해소(PR #498·#500·#501·#504·#505·#507·#508·#511·#513·#514·#523), OBSERVE 5·OWNER 3·BLOCKED 1 이관.
불릿은 지우지 않고 원 `##` 헤딩·본문 그대로 [follow-ups-deferred.md](follow-ups-deferred.md) 에 옮겨 `↳ 처리(2026-09-19)`·`↳ 이관(2026-09-19)` 줄에 근거를 붙였다.
해소 13건은 **머지까지**다: 프로덕션은 `b8333c5c6`(v1.9.1) 그대로이고, 장문 승인 실게시(C2)·릴리스 카드 버튼(C6) 같은 실표면 확인은 다음 릴리스 뒤 몫이다.
분할기 단일화(PR #502)는 코드·CI 가 끝났으나 수정 동결된 `automation/deploy-skill.sh` 한 줄 때문에 소유자 해제를 기다린다.
회계 전문은 `.omo/evidence/kfx/active-closeout.md`. 저장소에서 지금 손댈 열린 건은 없다.

## 2026-09-20 라이브 마감 (v1.9.2 → v1.9.4)

v1.9.2 배포 영수증이 proposal 마운트 후 스모크 실패를 덮은 것을 실측으로 잡아 세 건을 고쳐 머지했다(PR #526 실패 전파, #527 CDN User-Agent, #528 마운트 상대 import). v1.9.3 에서 남은 시나리오 fixture import(PR #531)와 소유자 지시 두 건 — 승인 스레드의 일정 상세 표시(PR #530), 승인 카드 Discord 가독성 재설계(PR #532) — 를 v1.9.4 로 배포했고 `deploy_all.sh --verify` exit 0, 배포된 v4 일정 카드·장문 메일 첨부·proposal CLI 를 노드에서 read-back 했다. 수리 티켓 7건은 전부 done. 실측 증적은 `docs/qa/KFX-LIVE/summary.md`, 세션 원장은 `.omo/evidence/kfx/live-recovery-status.md`.

## 승인 카드 가독성 재설계 착지 후 남긴 것 (2026-09-21)

- **릴리스 카드 v5 의 참조 꼬리표가 비어 보인다** — `-# 참조: `release:`` 로 렌더된다(다른 생산자는 draft id 앞 8자). `automation/release_spec_message.py` 의 subject_key 가 빈 접미로 끝나서다 → 버전(`v1.9.4`) 이나 배포 기준 앞 12자를 참조로 싣는다. 저장된 v1~v4 는 불변, 새 v5 만. **영향: 표시 결함 · 승인 해시·바인딩 무관 · 심각도 낮음**.
  - ↳ [해소 2026-09-21] v1~v5를 byte-frozen으로 두고 v6 카드가 실제 첫 변경 상세 Discord 링크·버전·HEAD 앞 12자를 참조로 싣는다. guild 미상은 검색 안내로 저하한다.
- **release v5·skill deploy/publish v3 에 바이트 골든이 없다** — 일관성은 `bound()`/봉투 입력 핀으로만 잡혀 있어 문구가 조용히 바뀌어도 잡히지 않는다 → `tests/unit/mail_approval_card_golden.py` 와 같은 방식으로 세 카드의 새 버전 바이트를 고정한다. **영향: 회귀 탐지 공백 · 심각도 낮음**.
- **`automation/release_card.py:25` 가 이름 없는 `3` 을 쓴다** — 위 두 줄은 이름 상수를 쓰는데 폴백 버전만 리터럴이다 → 기존 상수 이름으로 맞춘다. **영향: 가독성 · 심각도 낮음**.
  - ↳ [해소 2026-09-21] v6→v5→v4→v3 폴백 순서를 모두 이름 상수로 고정했다.

## Grok 폴백 착지 후 남긴 것 (2026-09-22)

- **라우팅 로그가 실제로 답한 모델을 적지 않는다** — mail `triage_llm._log_call`·doctype `_log_call` 등 마스킹 라우팅 로그는 `provider=openai-codex` 를 그대로 적는다. Hermes 가 `fallback_providers`(`xai-oauth/grok-4.7`)로 넘긴 호출도 Codex 로 기록되므로 특허 민감 본문이 실제로 어느 제공자에게 갔는지 로그만으로는 감사할 수 없다 → 공용 클라이언트(`automation/codex_llm.py`)가 `hermes -z … --usage-file <tmp>` 의 `provider`·`model` 을 읽어 돌려주고 각 로그가 그 값을 싣는다. **영향: 감사 정확도만 · 라우팅·민감도 게이트·실행 결과 불변 · 심각도 낮음**.
  - ↳ [해소 2026-09-22] 공용 클라이언트에 `complete_served()` 를 더해 Hermes `--usage-file` 보고서의 provider·model 을 돌려주고, 메일·doctype·특허 초안·제안서·보고서·주간 연구 동향 로그 6곳이 `served_provider`·`served_model` 을 싣는다(기존 `provider`·`model` 은 요청한 주 경로 그대로). 보고서가 없으면 `unknown`. 회귀 `tests/unit/test_served_route_logging.py`.

## ASR 후보 평가 후 남긴 것 (2026-09-22)

- **용어집 힌트가 whisper 에 닿지 않는다** — 로컬 전사는 `-mc 0`(`SPEECHTOTEXT_WHISPER_CONTEXT` 기본)으로 돌고 whisper.cpp 는 `n_max_text_ctx > 0` 일 때만 prompt 를 붙여 `--prompt` 가 통째로 버려진다(힌트 유무 출력 바이트 동일, STS2). `--carry-initial-prompt`+`-mc 64` 로 강제하면 대리 기준 CER 14.2→19.2%(삭제 급증) → 소유자 교정 정답 3건 이상으로 다시 재서 힌트 경로를 걷어 낼지(문서·`asr_fingerprint` 정리) carry 로 살릴지 정한다. **영향: 없는 기능을 있다고 적은 문서 · 전사 결과 불변 · 심각도 중**.

## doctor 착지 후 남긴 것 (2026-09-29)

- **사용자 정의 주 모델의 연결은 확인하지 않는다** — `custom:<이름>`(peer 의 로컬 LiteLLM)은 `custom_providers` 선언만 보고 PASS 라, 프록시가 죽어도 doctor 는 통과로 적는다 → 온라인 검사에서 그 `base_url` 의 `/models` 를 GET 으로 한 번 부른다(키는 config 에서 읽되 출력하지 않는다). **영향: peer 모델 끊김의 조기 경보만 · 심각도 낮음**.

## 제안서 compose 중단 수리 중 발견한 인접 결함 (2026-09-29)

- **doctype·patent-prep 이 아직 `gpt-5.4` 를 요청해 전부 grok 폴백으로 샌다** — 구독이 `gpt-5.4` 를 더 내주지 않아 `hermes -z --provider openai-codex -m gpt-5.4` 는 `xai-oauth/grok-4.7` 이 답한다(노드 `--usage-file` 실측, `gpt-5.6-sol` 은 Codex 가 답함). `skills/doctype/scripts/doctype_llm.py` `CODEX_MODEL`, `skills/patent-prep/scripts/patent_routing.py` `CODEX_MODEL`(+`scenario.sh` 의 `model=gpt-5.4` 단언), 두 SKILL.md·`skills/report/SKILL.md`·`docs/guide/doctype-usage.md`·`docs/guide/onboarding-kit.md` 의 문구가 그 값이다 → 제안서처럼 공용 `automation/codex_llm.DEFAULT_MODEL` 과 같게 맞추고 동일성 테스트를 둔다(선례 `tests/unit/test_proposal_codex_model.py`). **영향: 두 스킬 호출이 느린 폴백으로 가고 '특허 민감은 Codex 전용' 문구가 사실과 다름(폴백 허용은 2026-09-22 소유자 결정이라 보안 위반은 아님) · 심각도 중**.
  - ↳ [해소 2026-09-29] 소유자 결정으로 모델을 코드에서 아예 없앴다 — 모든 호출이 `--provider`·`-m` 없이 계정 `~/.hermes/config.yaml` 의 주 모델·폴백을 따르고, `tests/unit/test_model_single_source_conformance.py` 가 코드 속 모델 이름을 막는다.

## 제안서 그림·캡션 겹침 수정 중 발견한 것 (2026-09-30)

- **소유자 뷰어(rhwp)에서 표가 쪽 아래로 넘쳐 잘리고, 그 뒤 그림이 쪽 밖으로 밀린다** — 글자처럼 취급하는 표의 셀 문단에 `linesegarray` 가 없으면 rhwp 는 행을 늘리지 않는다(rhwp 이슈 #7419). 굴착기 제안서 렌더를 rhwp 0.8.6 으로 재면 선행연구·KPI·추진일정 표가 있는 쪽의 글자 200여 개가 쪽 아래(y>1066px)에 그려지고, 이번 수정 뒤에는 그 쪽에 이어지는 그림 6이 쪽 밖(y=1363px)으로 밀려 보이지 않는다. 한/글은 행 높이를 다시 계산하므로 제출본에는 영향이 없다 → 표의 선언 행 높이를 내용으로 추정해 쓸지(`skills/proposal/engine/hwpx/AGENTS.md` 의 "행 높이는 한/글 몫" 규칙과 충돌하므로 소유자 결정 필요) rhwp 의 수정을 기다릴지 정한다. **영향: 소유자 VS Code 보기에서 표 일부·그림 1개가 안 보임 · 한/글 제출본 무관 · 심각도 중**.
- **시각 검토가 겹침을 잡지 못한다** — `visual-review`(`engine/hwpx/visual_preview.py`)는 브라우저 조판이라 그림이 글을 피해 흐르고 행이 늘어나므로, 한/글·rhwp 에서만 생기는 겹침·표 넘침을 한 번도 보여 주지 못했다(이번 결함이 두 달간 통과한 이유) → rhwp(`@rhwp/core`)로 쪽별 SVG 를 만들어 그림 사각형 안 본문 줄·캡션 줄 충돌·쪽 밖 글자를 세는 검사를 `visual-review` 에 더할지 정한다(노드에 bun/npm 의존이 새로 생긴다). 이번 판정 스크립트는 워크스테이션 임시 폴더에서 돌렸다. **영향: QA 공백 · 심각도 중**.

## v1.14 공개 반출 준비 중 발견한 것 (2026-09-30)

- **공개본의 제안서 문체 자산이 소유자 개인 파일 경로와 이름을 싣고 있다** — `skills/proposal/prompts/voice.md` 의 제목과 「근거와 한계」 출처 줄이 소유자 이름, 홈 아래 개인 문서·노트의 절대 경로와 파일 제목, sha256 을 적고 있고 `skills/proposal/scripts/proposal_prompts.py` 의 출처 주석도 개인 절대 경로다. 두 파일은 공개 반출 제외 원장에 없어 이미 공개본에 실려 있다(「개인화 코드 금지 규칙」의 개인 경로·이름). 이번 사이클은 `skills/proposal/SKILL.md`·`docs/features.md` 의 평가 점수·기준값 표현만 걷었다 → 출처 줄을 경로 없는 서술(문서 종류와 해시만)로 바꾸고(프롬프트 자산이므로 버전 규칙 확인), 공개 대상 트리에서 홈 절대 경로를 찾는 검사를 공개 반출 테스트에 둘지 정한다. **영향: 공개 이력에 이미 남아 되돌릴 수 없고 노출 범위는 경로·파일 제목·이름이다(자격증명·문서 본문 아님) · 심각도 낮음**.
  - ↳ [해소 2026-10-01] voice.md(v2)·두 출처 주석과 같은 계열 6곳(speechtotext SKILL.md 예시, 화자 식별·등록 기능 소개, 지식 키 시험 2건)까지 공개 반출 파일에서 실명·개인 홈 경로를 걷었고, `tests/unit/test_public_release_hygiene.py` 가 공개 반출 파일 전부(시험 포함)를 다이제스트로 대조해 재발을 막는다. 공개본 반영은 다음 릴리스 반출 때이며, 공개 이력에 남은 옛 사본은 되돌릴 수 없다.

## 릴리스 수렴 사각지대 해소 후 남긴 것 (2026-10-01)

- **v2 행(cron 등록·게이트웨이 세대·v2 file)은 상시 헬스체크가 보지 않고 릴리스 때만 판정한다** — 중앙 표에 투영되지 않으므로(`deploy_receipt.JUDGED_AT_RELEASE_ONLY`) 릴리스 사이에 손으로 바뀐 cron 주기나 낡은 게이트웨이 세대는 다음 릴리스까지 드러나지 않는다 → 상시 프로브를 더하는 별도 설계를 한다(중앙 표 바이트가 허용 목록 지문에 들어가므로 소유자의 허용 목록 재설치가 따른다). **영향: 탐지 지연만 · 릴리스마다 재판정된다 · 심각도 낮음**.
- **기관메일 로그인 페이지 열기 타임아웃 34회의 원인이 확인되지 않았다** — 노드 쪽 원인은 배제됐다 → 재발하면 그 실행의 세션 로그를 수집해 원인을 가린다. **영향: 그 시간대 발송 지연 · 승인·안전 불변식 무관 · 심각도 낮음**.
  - ↳ [해소 2026-10-02] 원인은 `agent-browser open` 의 25초 동작 제한이었다 — 노드에서 mailon.kr 열기가 5~23초 걸리다 6회 중 3회 27초에 `Operation timed out` 으로 끊겼고, 그때도 브라우저는 `/integrated/login` 에 있었으며 로그인 폼은 6회 모두 렌더됐다. `AGENT_BROWSER_DEFAULT_TIMEOUT` 은 이 제한을 바꾸지 못했다. `mailon/login.py` 의 `_open_login_page` 가 그 시간 초과 하나만, 로그인 경로에 도달한 경우에만 견딘다(회귀 `tests/unit/test_mailon_login_open_timeout.py`). 소개
- **vendor mailon 오프라인 시험 `test_login_flow_calls_in_order` 가 main 에서 실패한다** — 제출 뒤 대기를 `wait_url` 로 하던 옛 흐름을 기대하는데 `410dcc53` 이 그 대기를 경로 판정으로 바꿨다. 이 시험은 `pytest tests/unit` 밖이라 CI 가 보지 않고, vendor 의존성(`pyotp` 등)을 갖춘 venv 에서만 돈다 → 시험을 현재 로그인 판정에 맞추고 vendor 시험을 CI 에 넣을지 정한다. **영향: 시험 하나가 낡음 · 동작 무관 · 심각도 낮음**.
- **[소유자 결정] `mail-triage-repair-daily` 는 저장소 밖에서 등록된 에이전트 모드 잡이다** — 선언에 없어 릴리스가 주기·대상을 수렴시키지 않고 `converge_cron` 도 에이전트 모드 잡은 건드리지 않는다 → 선언해 저장소가 소유할지, 없앨지 소유자가 정한다. **영향: 저장소 밖 잡 하나 · 심각도 낮음**. → **해소(2026-10-18, N1)**: 형 지시(10/18 01:33 KST "사이토플라즘의 도리 이전 작업도 계속해줘")에 따른 PLAN N1 (a)로 `skills/mail/scripts/mail_digest_repair_watch.py` no-agent 워처 + `runner=systemd` 선언으로 저장소가 소유한다. 노드의 옛 잡은 수렴기가 일시정지한다([소개](기능소개/정기-작업-사용자-타이머-이전.md)).
- **외부효과 승인 로그 기본 경로가 관측 미러를 가리킨다** — 기존 스킬 게이트(mail·calendar·budget·todo 등)의 승인 로그 기본값은 `/srv/autophagy-agents/logs/approvals.jsonl` 이다. Hermes 전용 도구 호출 게이트·플러그인은 은퇴했지만 과거 카드의 해시·소유자를 확인하는 `automation/interop/effect_approval.py`와 저장된 할 일 카드 배수는 이 기록을 사용한다. 미러는 단방향 관측소라 런타임 쓰기 자리로 맞지 않는다 → 체크아웃 밖 경로로 옮길 때 기록하는 쪽·남은 읽는 쪽·기존 기록을 **함께** 옮긴다. 새 계정 내부 쓰기에 승인 로그나 카드를 요구하지 않는다. **영향: 과거 카드 승인 기록 호환 — 이관을 잘못하면 승인된 외부효과가 막힌다 · 현재 동작 정상 · 심각도 낮음**.
- **skill-generation 런타임 사본이 roster 가 놓인 노드에서는 읽히지 않는다** — import 루트 고정 뒤에는 게이트웨이가 릴리스 세대에서 읽으므로 `~/.hermes/skill-generation/runtime` 사본은 roster 없는 설치를 위한 것으로만 남는다 → 모든 설치가 import 루트를 쓰게 되면 선언과 사본을 걷는다. **영향: 쓰이지 않는 사본 · 심각도 낮음**.
- **meeting·skill-generation 플러그인 본문이 아직 홈 사본이다** — interop-protocol 처럼 얇은 진입점으로 바꾸면 릴리스와 홈 파일의 세대 차이가 없어진다 → 두 플러그인을 진입점 + 릴리스 세대 본문으로 나눈다. **영향: 재시동 전 세대 차 · 전량 반영이 재시동으로 맞춘다 · 심각도 낮음**.
- **스킬 배포기는 시나리오 단계에서 여전히 `~/.hermes/interop_runtime` 을 쓴다** — `automation/deploy-skill.sh` 는 수정 동결이다. roster 가 놓인 노드에서는 그 안의 interop 트리가 릴리스로 수렴되지만 최상위 헬퍼는 배포기가 얹는 것뿐이다 → 동결이 풀리면 import 루트로 옮긴다. **영향: 시나리오 실행 환경만 · 심각도 낮음**.
- **배포 헬퍼가 남기는 백업·세대·import 묶음이 배포마다 쌓인다** — `<경로>.old.<시각>-<pid>`, `<경로>.d/<세대>`, `~/.hermes/autophagy-import.d/<세대>` 를 지우지 않는다(노드 경로를 지우지 않는다는 이 계획의 가드). `--link` 배포가 세대 배치와 전환 사이에 죽으면 게시되지 않은 `<경로>.d/<세대>` 도 남는다 → 오래된 것과 게시되지 않은 세대를 소유자 승인 아래 정리하는 명령을 설계한다. **영향: 디스크만 — 트리 하나가 수십~수백 KB · 심각도 낮음**.
- **cron 목록 파서가 `Last run` 오류 문구 안에 위조된 잡 블록을 가려내지 못한다** — 관측기와 `converge_cron` 이 사람용 목록을 줄 단위로 읽기 때문이다 → hermes 의 구조화 목록(JSON)을 쓰도록 바꾼다(지원 여부 확인이 먼저다). **영향: 오류 문구를 조작할 수 있는 경우의 오판정 · 심각도 중(낮음~중간)**.
- **[소유자 결정] roster 검증기의 rc 1(파이썬 오류·모듈 없음·sudo 거부처럼 "실행하지 못함")이 `roster-required` 로 분류된다** — 그러면 `init-local` 안내가 잘못 나간다. 노드 python3 에 PyYAML 이 없을 때도 같은 모양이다. 이 분류는 todo 39 가 정한 정의라 바꾸려면 결정이 필요하다 → 검증기가 "검증 실패" 와 "실행 실패" 를 다른 종료코드로 내게 할지 소유자가 정한다. **영향: 잘못된 안내 문구 · 보류 자체는 맞다 · 심각도 중(낮음~중간)**.
- **`owner_message` 가 노드에서 온 문자열의 markdown(링크·`**`·코드 펜스)을 이스케이프하지 않는다** — 적용 통지의 프로브 안내 줄은 노드 출력이라 형식이 섞일 수 있다(기존 결함) → 렌더러가 데이터 필드를 이스케이프한다(`render_version` append-only 규칙대로 새 판본에서). **영향: 통지 표시 · 멘션은 이미 무력화 · 심각도 낮음**.
- **`configs/runtime-package-manifest.txt` 8행 머리 주석이 아직 memory_curator 를 대조군으로 적는다** — memory_curator 는 표에서 빠졌다. 이 파일 바이트가 헬스체크 래퍼 지문에 들어가 고치면 소유자의 허용 목록 재설치가 따른다 → 다음 지문 변경과 함께 고친다. **영향: 주석만 · 심각도 낮음**.
- **`tests/unit/test_deploy_archive_stream_extraction.py` 의 추출 검사 정규식이 일부 모양을 놓친다** — `source "$(dirname …)/x.sh"` 경로와 tar 긴 옵션을 보지 못한다 → 두 모양을 시험 입력에 넣고 정규식을 넓힌다. **영향: 시험 사각지대 · 심각도 낮음**.
- **간접 interop 반입은 스킬 CLI 의 정적 규칙을 통과한다** — 문자열 결합 importlib, 헬퍼를 거친 import, 다른 함수의 legacy 경로 삽입은 정적 검사가 보지 못한다 → 게이트웨이·CLI 시작 때 실제 import 출처를 감사하는 검사로 닫는다. **영향: 옛 사본을 읽을 수 있는 우회 경로 · 심각도 낮음**.
- **[소유자 결정] FS3 고정된 cron 등록 원문 다섯 줄이 공용 헬퍼를 쓰지 않는다** — budget·research-trends·notes-weekly-organize·mail 두 줄은 hermes 가 편집을 받아도 값을 바꾸지 않은 경우 성공으로 보고하고, 목록 형식이 바뀌면 중복을 만든다. 고정 시험(`tests/unit/test_watcher_deploy_coverage.py`)이 그 모양을 묶고 있다 → 재고정할지 소유자가 정하고, 정하면 다섯 줄을 `converge_cron` 으로 옮긴다. **영향: cron 주기 오보고·중복 가능성 · 심각도 중(낮음~중간)**.
  ↳ 경과(2026-10-21): research-trends 줄은 그 작업과 함께 노드에서 지워져 네 줄이 남았다.
- **[소유자 결정] 회계 가드 A9 가 FS3 기준선 뒤에 생긴 불릿을 지키지 않는다** — `tests/unit/test_features_board_conformance.py` 의 `_ledger_source_rows` 는 FS3 기준선 `4716602d` 시점 `follow-ups.md` 에 있던 불릿만 대조하므로, 그 뒤에 생긴 불릿(D029~D033, 이 묶음 자체)은 지우거나 첫 줄을 고쳐도 시험이 붉어지지 않는다. 2026-10-01 실측: 임시 사본에서 D031 불릿 첫 줄을 한 글자 바꾸면 보드·FS3 원장 시험 3종이 34 passed, 같은 실험을 기준선에 있는 불릿에 하면 `test_a9_follow_up_deletions_equal_replayed_already_fixed_rows` 가 FAILED → 가드의 대조 원천을 현재 두 원장으로 넓히거나 더 새 기준선으로 재고정한다. 어느 쪽이든 FS3 고정 시험을 고쳐야 하므로 소유자가 정한다. **영향: 회계 가드의 범위만 · 런타임 무영향 · 원장 편집은 PR 검토를 거친다 · 심각도 낮음**.
- **provenance 가드는 일부러 회피하도록 쓴 커밋 코드에 대한 샌드박스가 아니다** — 콜백을 받는 빌트인, 가드 내부 변수 재바인딩, 페이로드에 들지 않은 저장소 스크립트의 로컬 실행처럼 회피를 노리고 커밋된 배포기는 정적 닫힌 문법과 동적 클로저를 비켜 갈 수 있다. 커밋 권한이 이미 가드를 우회하므로(원하는 코드를 그냥 커밋하면 된다) 막는 몫은 코드 리뷰와 CI 다(todo 58 두 번째 Scope note) → 더 강한 격리가 필요해지면 봉인 릴리스 트리에서만 배포하는 경로를 설계한다. **영향: 고의 회피만 · 선의의 배포기는 해당 없음 · 심각도 낮음**.

- **FS3 재생 시험이 PATH 에 따라 거짓으로 실패한다** — `automation/fs3_replay_workspace.py` 는 기록된 `python3 -m pytest …` 를 부모 PATH 그대로 재생한다. 시험을 venv 인터프리터의 절대 경로로 시작하고 venv `bin` 이 PATH 에 없으면 재생의 `python3` 가 pytest 없는 시스템 인터프리터로 풀려 FS3 재생 시험 3개가 거짓 실패한다(진단: 묶음 증적 디렉터리의 `fs3-replay-diagnosis.txt`) → 재생 env 의 PATH 앞에 `dirname(sys.executable)` 을 붙이고, FS3 고정 파일은 건드리지 않은 채 **새 시험 파일**에 회귀를 둔다. **영향: 시험 하네스 견고성만 · venv 를 활성화한 `local_ci.sh` 는 무영향 · 심각도 낮음**.
- **`mail-triage-watch` 의 통지 지연이 설계 의도(약 50분)보다 짧다** — 설계 규약의 원래 의도는 `*/10` × 임계치 5 ≈ 50분이었으나 선언·노드 주기는 `*/2` 라 `FAILURE_NOTICE_THRESHOLD = 5` 에서 약 10분 만에 통지가 열린다(표는 사실대로 고쳤다) → 임계치를 약 25 로 올려 약 50분을 지킬지, 지금의 약 10분을 유지할지 설계 판단으로 정한다. 오늘의 동작은 바뀌지 않았다. **영향: 일시 장애 통지 빈도 · 심각도 낮음**.
- **`docs/guide/report-hub.md` 가 설치별 값을 그대로 적고 있다** — 대시보드 tailnet IP 주소, 운영자 홈 아래 절대 경로(배포 사본·레지스트리), 그리고 독립 검토자가 보고한 노드 이름이 본문에 있어 「개인화 코드 금지 규칙」에 어긋난다. 이 파일은 `configs/public-export-manifest.txt` 의 제외 목록에 있어 공개 배포본에는 실리지 않는다 — 노출 범위는 private 저장소와 그 이력이다 → 값을 `<tailnet-ip>`·`<operator-home>/report-hub/`·`<primary-node>` 같은 자리표시자로 바꾸고 실제 값은 `~/.hermes/node.toml`·운영자 노트로 옮긴다(웨이브 6 독립 검토에서 발견). **영향: private 문서의 설치별 값 · 공개 반출 없음 · 심각도 낮음**.
- **메일 배포기의 cron 수렴 출력에 `Exception ignored … BrokenPipeError` 가 섞인다** — `skills/mail/deploy.sh` 의 cron 등록 두 줄이 `hermes cron list --all | awk '… {print id; exit}'` 로 id 를 찾는데 awk 가 먼저 끝나 hermes 의 stdout 플러시가 끊긴 파이프에 닿는다. 잡은 정상 갱신된다(`Updated job` 이 뒤따른다) → 목록을 끝까지 읽고(drain) 고르거나 공용 `converge_cron` 으로 옮긴다. 두 줄은 FS3 고정된 cron 등록 원문이라 위 「FS3 고정된 cron 등록 원문 다섯 줄」 결정과 함께 처리한다. **영향: 배포 로그 소음만 · 심각도 낮음(외관)**.
- **트리 선택 규칙의 공유 입력 대조 시험이 없다** — 같은 선택 규칙(base-dir 아래 추적되는 `*.py` 에서 최상위 `cron/` 제외)을 릴리스 관측기와 배포 트리 헬퍼(`automation/deploy_tree.sh`), 그리고 상시 프로브 `automation/runtime_package_probe.sh` 가 각자 구현하는데 셋에 같은 입력을 먹여 결과를 비교하는 시험이 없다. 지금은 배포기↔선언 결합 시험과 라이브 `--verify` 로 간접적으로만 덮인다(최종 품질 검토 F2 의 N1) → 같은 픽스처 트리를 셋에 넣고 선택 집합이 같은지 보는 대조 시험을 더한다. **영향: 시험 범위만 · 현재 선택 결과는 일치 · 심각도 낮음**.
- **`automation/interop/deploy.sh` 가 `$account`·`$rollback` 을 원격 명령에 `printf %q` 없이 넣는다** — 두 값은 각각 검증되거나 로컬에서 만들어져 오늘 주입 가능한 입력은 없지만, 같은 모양이 여러 기존 배포기에도 있다(최종 품질 검토 F2 의 N2) → 원격 명령에 끼우는 변수를 배포기 전반에서 `printf %q` 로 일관되게 인용한다(배포기 수정 동결 범위는 동결이 풀릴 때). **영향: 심층 방어 · 현재 주입 가능 입력 없음 · 심각도 낮음**.
증적: `.omo/evidence/release-convergence-blind-spots/` (계획 `.omo/plans/release-convergence-blind-spots.md`, 실측 `.omo/drafts/release-convergence-blind-spots.md`).

## 대리 글 첨부 수락 수리 중 발견한 것 (2026-10-02)

- **대리 글 첨부를 그대로 메일에 붙이면 받는 사람에게 캐시 접두어가 붙은 이름이 보인다** — 게이트웨이는 첨부를 `~/.hermes/cache/documents/doc_<12hex>_<원래 이름>` 으로 캐시하고, 메일 `--attachment` 는 경로의 파일 이름(`path.name`)을 그대로 표시 이름으로 쓴다. 그래서 메일에는 `doc_…_보고서.md` 로 간다. 벤더 캐시 정리(`cleanup_document_cache`, 기본 24시간)가 돌면 승인 대기 중 원본이 사라질 수도 있지만, 그 경우는 발송 전 manifest 재검증이 막는다(fail-closed) → 대리 턴이 첨부를 원래 이름으로 자기 작업 디렉터리(체크아웃 밖)에 복사한 뒤 `--attachment` 로 넘기도록 메일 SKILL.md 에 절차를 싣거나, compose 에 표시 이름 인자를 더한다. **영향: 수신자에게 보이는 파일 이름 · 발송 안전성 무영향 · 심각도 낮음**.

## RCB-1 소유자 조치 처리 중 남긴 것 (2026-10-02)

- **설치기가 healthcheck 선언 파일을 다시 쓰면 대시보드 주소 줄이 사라진다** — `automation/install/assets.py` 는 프로필을 고를 때 `/etc/autophagy/healthcheck.env` 를 `HEALTHCHECK_SERVICES` 한 줄로 렌더하므로, 소유자가 더한 `HEALTHCHECK_REPORT_HUB_DASHBOARD_URL` 줄이 재설치 때 빠진다. 빠지면 프로브가 노드 이름 주소로 돌아가 `report-hub dashboard auth` 가 다시 FAIL 이 된다(조용하지 않다) → 설치기가 선언을 렌더할 때 기존 파일의 이 키를 보존하거나, `node.toml` 에 대시보드 주소 키를 두고 렌더에 함께 싣는다. **영향: 재설치 뒤 헬스체크 사건 재발 · 심각도 낮음**.
증적: `docs/qa/RCB-1/owner-actions.md`, 기능 소개 `docs/기능소개/주-모델-변경-뒤-cron-재생성.md`.

## 공개 배포본 v1.14.6 반출 보류 (2026-10-06)

> ↳ 2026-10-07 v1.14.9 사이클에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## peer attestation signed 전환 후 남긴 것 (2026-10-06)

> ↳ 2026-10-07 v1.14.9 사이클에서 해소 — 원문과 처리 근거는 [follow-ups-deferred.md](follow-ups-deferred.md) 의 같은 헤딩 아래.

## cytoplasm 이전 전수 조사에서 남긴 것 (2026-10-10)

- **공개 코드의 Discord User-Agent 가 옛 비공개 저장소 URL 을 가리킨다** — `DiscordBot (https://github.com/orientpine/autophagy-agents, 0)` 이 automation 과 스킬 스크립트 27곳(예: `automation/owner_notice.py:35`, `skills/mail/scripts/triage_confirm.py:18`)에 있다. 기능에는 영향이 없다. 스킬 파일을 고치면 그 스킬 10여 개가 다시 마운트되므로 통지 복구 릴리스에 섞지 않았다 → 한 상수(예: `automation/interop/user_agent.py`)로 모으고 cytoplasm URL 로 바꾼다. 스킬은 격리 샌드박스에서 automation 을 import 하지 못하는 것도 있어 사본이 필요할 수 있다. **영향: 공개 코드가 404 URL 을 광고 · 심각도 낮음**.
- **반출 뒤처리 두 가지가 남았다** — 롤백 기간 종료 정리(2026-10-10)는 반출 스크립트·원장·전용 시험만 지웠다. ① `automation/public_export_redaction.redact_vendor_tree` 와 그 시험 `tests/unit/test_public_export_redaction.py` 는 이제 반출 때만 쓰던 함수라 호출자가 없다. 같은 모듈의 토폴로지 규칙은 `public_gate` 가 쓰므로 모듈은 남겨야 한다. ② `skills/mail/vendor/NOTICE:87` 이 "스냅샷이 redaction 을 돈다"고 아직 말한다. 스킬 파일이라 고치면 mail 이 다시 마운트되므로 이번 정리에 넣지 않았다 → 토폴로지 규칙을 `automation/public_topology.py` 로 옮기고 redaction 함수·시험을 지운다. NOTICE 는 다음 mail 변경 때 함께 고친다. **영향: 죽은 코드와 낡은 문구 · 심각도 낮음**.

## 공개 우선 전환 준비 중 남긴 것 (2026-10-07)

- **업스트림을 따르기만 하는 설치에도 릴리스 백로그 다이제스트가 `automation/release.sh` 를 안내한다** — 공개 우선 전환 뒤에는 cytoplasm main 에 태그 사이 서명 없는 개발 커밋이 쌓이므로, 제3자 노드의 리컨실러도 3일 뒤 「미배포 커밋 N건 · 릴리스하려면 release.sh」 를 보낸다. 그 소유자는 서명키가 없어 할 일이 없다. 문구는 `automation/deploy_reconcile_backlog.py` 가 만들고 지속 재시도 바이트를 `tests/unit/test_deploy_reconcile_owner_message.py` 가 고정하므로 이번 범위에서 바꾸지 않았다 → 노드가 유지보수자 설치인지(예: `node.toml` 키) 판정해 안내 줄을 고르고, 저장된 대기 통지는 옛 바이트 그대로 재시도되게 판본을 나눈다. **영향: 제3자 소유자에게 잘못된 조치 안내 · 심각도 낮음(사고 아님 문구 유지)**.

## 다이제스트 하루 한 승인 스레드 (2026-10-16, 소유자 Q187)

- 메일 결과 통지 본문이 아직 `owner-ko-v1` 다섯 칸(`대상: …`)이다 → 부모 안내처럼 v3 로 옮길지 판단한다. 영향: 모양만(모든 메일 승인 스레드 공통), 승인·발송 무관. 근거 tests/unit/test_digest_one_thread_e2e.py 전사의 결과 줄.

## 형 채널 글 기계 출력 거름 후 남긴 것 (2026-10-20)

- **릴리스 승인 카드(v8)가 해시 두 줄과 안내 줄을 형에게 보인다** — 스레드 안 카드에 `배포 기준: <짧은 SHA>`·`승인 식별값: <64자리>`·결정/취소 시/다음 줄·`-# 참조:` 가 그대로 있다 → 메일 카드(`mail_card_compact`)처럼 해시·안내 줄을 기록에만 두는 새 렌더 판본을 만든다(action_hash 바인딩·v1~v8 바이트 동결 유지). 영향: 형이 보는 릴리스 카드 모양, 승인 판정 무관. 심각도 중.
- **일일 자동 쓰기 요약의 유돌 항목 이름이 명령어 모양이다** — `stt transcribe <파일>`·`patent export <id>` 처럼 잡 이름이 그대로 목록에 나온다 → `automation/yoodori_gate` 잡 종류를 한국어 이름(전사·특허 반출 등)으로 바꿔 원장 제목에 쓴다. 영향: 21:30 요약 가독성. 심각도 낮음.

## v2.6.7 배포 중단에서 남긴 것 (2026-10-20)

- **승인 대기 중 main 이 앞서가면 그 릴리스의 스킬 배포가 전부 막힌다** — `deploy-skill.sh` 가 자기 파일을 `origin/main` 과 대조하므로, v2.6.7(59e22c6) ✅ 대기 중 #144 가 `deploy-skill.sh` 한 줄을 바꾸자 여덟 스킬이 `DEPLOY-BLOCK` 으로 멈췄다. 노드 릴리스 트리는 수렴했고 스킬 마운트만 옛 판이다 → `deploy_all` 이 서명 태그가 `origin/main` 의 조상일 때 provenance 기준을 그 릴리스 SHA 로 넘길지 판단한다(공개 main 에 있는 코드만 배포한다는 불변식은 유지). 영향: ✅ 대기가 길수록 스킬 갱신 누락 · 심각도 중.
- **meeting 재시동 통지와 루트 AGENTS.md 가 없는 문서 `docs/guide/operations.md §2` 를 가리킨다** — 파일이 리포에 없다 → 실제 게이트웨이 재시동 절차 문서로 바꾸거나 절을 되살린다. 영향: 안내 링크가 막힘 · 심각도 낮음.
- **v2.6.8 이 P5 노드에 meeting 플러그인을 다시 밀었다** — 은퇴 목적지인 `~/.hermes/plugins/00-meeting-gate/` 에 2f3e8b845308 판이 남아 있다. 읽는 게이트웨이가 없어 동작 영향은 없다 → 다음 P5 정리에서 지울지 판단한다. 심각도 낮음.

## 대시보드 도리 지시에서 남긴 것 (2026-10-21)

- **요약의 「도리에게 지시」 상자가 폰 첫 화면 아래에 있다** — 요약 묶음(타일·마감 미정·프로젝트·세션·승인 대기) 뒤에 붙어 390px 폭에서는 한 번 내려야 보인다 → 요약 안 타일 바로 아래로 올리거나 머리 막대에 「지시」 버튼을 둘지 판단한다(같은 시기 모바일 겹침 수리와 함께). 영향: 찾기 · 심각도 낮음.
- **요약 「최근 기록」이 할 일 상태를 바꾼 사람을 로그인 주소로 보인다** — 폰 실데이터 재점검(2026-10-22, 도리 지시 화면 두 번째 수리)에서 「진행으로 바꿈」 아래 소유자 로그인 주소가 그대로 보였다. 지시 기록은 이미 로그인 주소를 빼지만 할 일 기록(`dashboard._actor_label`)은 아니다 → 소유자 자신의 주소는 「나」로 줄이거나 빼는다. 영향: 읽기 · 심각도 낮음.
- **프로젝트 화면에는 그 프로젝트의 지시 목록이 없다** — 지시 상세는 프로젝트로 이어지지만 반대 방향은 할 일 화면에만 있다 → 프로젝트 화면에 「이 프로젝트의 지시」와 「이 프로젝트로 지시」를 붙인다. 영향: SSOT 역방향 연결 · 심각도 낮음.

## 메일 종일 초안 검토 수정에서 남긴 것 (2026-10-24, PR #185·#186)

- **시각 있는 경로는 `2025년 11월 18일 오후 3시` 의 연도를 버리고 올해(또는 내년)로 잡는다** — 종일 경로는 이제 `YYYY년 M월 D일` 을 읽고 지난 연도를 거부하지만, 시각 경로(소유자 지시 포함)는 PR 전부터 `M월 D일` 만 본다 → `calendar_core.resolve_relative_day` 가 `YYYY년 M월 D일` 을 함께 읽게 한다(꺼짐 동작이 바뀌므로 따로). 영향: 연도를 적은 시각 일정이 다른 해로 잡힐 수 있음 · 심각도 중.
- **종일 경로가 `아침`·`점심`·`저녁` 같은 때 낱말은 되묻지 않는다** — 이번 범위는 `오전`/`오후` 만이다 → 때 낱말 목록을 정해 같은 되묻기로 보낸다. 영향: 스위치 켠 뒤 `11월 18일 저녁 회식` 이 종일 초안이 됨 · 심각도 낮음.
- **`test_document_ocr_relay.py::test_relay_hands_the_file_over_and_prints_the_answer` 가 가끔 실패한다** — main 2c7f20d 단독 실행에서 9번 중 1번, 전체 로컬 CI 에서 1번 빈 출력으로 실패했다 → 비결정 원인을 찾아 고친다. 영향: 로컬 CI 재실행 · 심각도 낮음.

## 기관메일 수집 반복 실패 원인 조사에서 남긴 것 (2026-10-24)

- **보낸메일함을 매 수집마다 찾지 못하고 건너뛴다** — 10-24 수집 로그의 모든 실행이 「folder 보낸메일함 unresolvable … skipping (fail-open)」 경고를 남긴다 → 폴더 해석 경로를 실측으로 다시 본다. 영향: 보낸 메일 새 줄이 저장되지 않을 수 있음, 받은메일함 수집은 정상. 심각도 중간.
- **coordination-confirm-watch 가 1분마다 「pending draft is unavailable」을 남긴다** — 2026-08-16 대기 확인 한 건의 초안 파일이 없어 10-21부터 4,539번 같은 줄이 journal 에 쌓였다(종료코드 0, 디스코드 글 없음) → 초안 없는 대기 레코드를 만료로 닫거나 정리 명령을 둔다. 영향: 로그 잡음, 다른 조율 확인은 그 뒤에 막히는지 확인 필요. 심각도 중간.

## 기관메일 빈 줄 고침 릴리스에서 남긴 것 (2026-10-26, v2.7.0)

- **대기 중인 릴리스 카드를 자동 회수하고 새 카드를 같은 스레드에 올리면 스레드 이름이 「⌛ 만료」로 남는다** — `release.sh` 의 낡은 대기 요청 복구(binding-mismatch → `release_abandon.abandon` 이 `ThreadOutcome.EXPIRED` 로 스레드를 닫음 → 요청을 한 번 다시 게시)가 새 카드를 같은 요청 스레드에 올리는데, 제목은 만료 접두어를 단 채 그대로다. v2.7.0 에서 살아 있는 카드가 「⌛ 만료 · 🏷️ 릴리스 v2.7.0」 스레드 아래 올라갔다 → 회수 뒤 다시 게시할 때 스레드 제목을 살아 있는 판으로 되돌리거나 새 요청 스레드를 연다(`approval_surface.request_thread_title` 한 곳에서). 영향: 형이 살아 있는 카드를 만료로 보고 지나칠 수 있음 · 심각도 중.

## 거둔 카드 표시 실패 조사에서 남긴 것 (2026-10-26, v2.7.3)

- **메일이 나간 뒤에 같은 스레드의 옛 카드가 형 ⛔ 로 닫히면 스레드 이름이 「⛔ 취소」가 된다** — 스타링크 스레드는 526a2d 발송(「✅ 완료」) 뒤 남은 첫 카드 61ed4c 가 ⛔ 로 닫히며 「⛔ 취소 · ✉️ 메일 발신 · …」로 바뀌었다. 첫 카드는 새 판 대체로도 닫히지 않았다(레코드가 지워져 원인 미확인) → 한 스레드에 완료된 카드가 있으면 뒤의 취소가 이름을 덮지 않게 하고, 첫 카드가 대체되지 않은 이유를 재현한다. 영향: 형이 보낸 메일을 취소로 오해 · 심각도 중.

## 메일 첨부 한글 이름에서 남긴 것 (2026-10-29)

- **Gmail 경로 첨부 이름 헤더가 RFC 2231 이 아니다** — `gws gmail +send -a` 가 한글 파일 이름을 `filename="=?utf-8?B?…?="`(RFC 2047 인코딩 낱말을 따옴표 안에) 꼴로 넣는다. Python·Gmail 파서는 한글로 복원하지만 표준 꼴은 `filename*=utf-8''…`이다 → Gmail 발송을 `gws` 의 원문(raw) 업로드로 바꿔 헤더를 직접 만들지, gws 업스트림 수정을 기다릴지 정한다. 영향: 엄격한 받는 쪽 메일 프로그램에서 이름이 깨질 수 있음, 기관메일(웹메일 서버가 헤더를 만듦)은 무관 · 심각도 낮음.
- **gws 0.22.5 는 현재 폴더 밖의 첨부를 거절한다** — 워크스테이션 실측에서 `-a <절대 경로>`가 「outside the current directory」로 거부됐다. Gmail 발송(`mail_gmail_send`)은 작업 폴더를 정하지 않으므로 노드 gws 판이 같으면 유돌 비공개 폴더의 첨부가 Gmail 로 못 나간다 → 노드 gws 판과 Gmail 첨부 발송을 실측하고, 필요하면 발송 때 cwd 를 첨부 폴더의 공통 조상으로 둔다. 영향: Gmail 첨부 발송 실패 가능(발송은 막히고 잘못 나가지 않음) · 심각도 중.

## Drive 루트 이름 바꾸기에서 남긴 것 (2026-10-30)

- **제안서 설정의 `PROPOSAL_DRIVE_ROOT` 는 읽히지만 쓰는 곳이 없다** — `skills/proposal/scripts/proposal_config.py` 의 `drive_root` 필드를 아무도 읽지 않고, 실제 발행은 `DRIVE_OUTPUTS_ROOT` 를 따른다 → 필드와 기본값을 지운다. 영향: 설정을 찾는 사람의 혼동 · 심각도 낮음.

## recall 형 카드·끊기에서 남긴 것 (2026-11-01)

- **중계가 바쁘면 recall 도 30초 쉬고 한 번 더 부른다** — `omo_relay.client.complete` 는 배치 작업을 위해 rc 75·429·접속 실패에 30초 뒤 한 번 재시도하는데, 유돌이 기다리는 recall 도 같은 경로라 두 자리가 다 차 있으면 한 번에 30초 넘게 걸린다 → recall 쪽 호출은 재시도 없이 바로 예전 검색(점수 문턱)으로 떨어지게 하거나 대기 시간을 호출자가 정하게 한다. 영향: 바쁜 때 유돌 recall 시간 초과 · 심각도 중.
- **모델 호출 하나가 가끔 45~149초 걸려 recall 이 게이트 150초에 끊긴다** — v2.7.16 배포 뒤 유돌 `node-read recall` 22번 중 2번이 `YOODORI-GATE-TIMEOUT recall after 150s` 였다. 같은 때 작은 입력은 4~5초, 같은 질문이 배포 전엔 5.5초라 입력 크기·자리 다툼이 아니라 호출별 모델 지연이다(끊긴 호출은 중계에서 rc 130 으로 멈춤 확인) → recall 쪽 모델 호출에만 짧은 상한(예: 60초)을 두고 넘으면 예전 검색(점수 문턱)으로 답하게 한다. 영향: 유돌 recall-watch 120초 안에 답 못 하는 경우 · 심각도 중.
- **낮음 · 중계 ssh 자식이 부모가 fork 직후 죽으면 남을 수 있다**: `omo_relay.client._die_with_parent` 는 fork 뒤 `prctl(PR_SET_PDEATHSIG)` 만 걸어, 부모가 fork 와 그 호출 사이에 죽으면 신호가 오지 않는다 → prctl 뒤 `os.getppid()` 가 fork 전 부모 pid 와 다르면 바로 끝낸다. 영향: 아주 좁은 틈에 끊긴 recall 의 ssh 가 남음 · 심각도 낮음.
- **낮음 · 같은 파일의 runner 시험 둘은 아직 pid 파일·프로세스 묶음을 짧게 폴링한다**: `test_recall_cancel.py` 의 `_pid`·`_gone` 이 5초 상한으로 0.05초마다 본다. 2026-11-02 부하(40개 바쁜 프로세스, 부하 30~42)에서 각각 200회 0 실패라 지금은 흔들리지 않는다 → 흔들리면 중계 ssh 자식 시험처럼 살아 있을 때 연 pidfd 로 종료를 기다린다. 영향: 없음(관측) · 심각도 낮음.
- **recall 품질 숫자가 같은 10문항으로 고치고 다시 잰 값이다** — 형 카드 순서 고침(q08)은 그 10문항에서 찾은 결함이라 맞춤 위험이 있다 → 형 기억에서 새로 뽑은 봉인 질문 세트로 한 번 재서 일반 성능을 확인한다. 영향: 실제 맞힘률 과대 추정 가능 · 심각도 낮음.

## 유돌 Gmail 답장에서 남긴 것 (2026-11-02)

- **Gmail 답장 카드는 첨부를 받지 않는다** — `compose --reply-gmail`·게이트 `mail-compose --reply-gmail` 은 `--attachment` 를 거부한다. gws 0.22.5 가 현재 폴더 밖 `-a` 를 거절해(위 「메일 첨부 한글 이름」 묶음) ✅ 뒤 발송이 깨질 수 있어서다 → 그 cwd 문제를 고친 뒤 `DeliveryOptions(attachments=…)` 로 열고 카드에 첨부 줄을 보인다. 영향: Gmail 답장에 파일을 붙이려면 기관메일이나 새 메일로 돌아가야 함 · 심각도 낮음.

## Drive PLAUD 폴더 이동에서 남긴 것 (2026-11-02)

- **`test_deploy_tree_swap` 의 between_switch 두 건은 호출자 env 의 `PYTHONPYCACHEPREFIX` 를 지우지 않는다** — 그 변수가 잡힌 셸(에이전트 세션 등)에서 `local_ci.sh run` 을 돌리면 자식 python 이 `__pycache__` 를 모듈 옆에 만들지 않아 항상 실패한다(변수를 빼면 통과) → 시험이 자식 env 에서 `PYTHONPYCACHEPREFIX`·`PYTHONDONTWRITEBYTECODE` 를 빼고 부른다. 영향: 영수증 없이 local_ci 재실행 · 심각도 낮음.
- **`test_recall_cancel::test_relay_ssh_child_dies_with_its_caller` 가 부하가 높을 때 이미 끝난 pid 를 읽다 `ProcessLookupError` 로 실패한다** — load 13 아래 전체 실행에서 1회 실패, 단독 5/5 통과 → 끝난 프로세스를 '죽었음'으로 읽도록 그 예외를 성공 신호로 다룬다. 영향: local_ci 일시 실패 · 심각도 낮음.

## Drive 저장 여러 파일 한 카드에서 남긴 것 (2026-11-13, #241)

- **공유 드라이브(shared drive) 폴더 id 는 거절된다** — `drive_client.folder_info`·`verify_owner_only` 가 `supportsAllDrives` 없이 조회해, 공유 드라이브 폴더를 `drive-save --folder` 로 주면 권한 확인을 못 해 요청이 거절된다(fail-closed, 잘못 저장되지는 않음) → 공유 드라이브를 쓸 일이 생기면 조회에 그 인자를 넣고, 공유 드라이브는 구성원이 함께 보므로 형 결정으로 허용 범위를 정한다. 영향: 내 드라이브 밖 폴더 저장 불가 · 심각도 낮음.

## Drive 폴더 트리 한 카드에서 남긴 것 (2026-11-23)

- **이 PC 도리 관문(포트 3129, `omo-dori-mode-experimental` 의 `setups/egress-gate/gate.py`)은 근거 글 쓰기 한도를 넘은 쓰기를 요청마다 카드로 만든다** — `limit_reasons` 가 `owner-message-write-limit` 을 붙이면 `park` 가 파일·폴더 하나마다 승인 카드를 올리고, 같은 요청을 다시 보내도 새 카드가 된다(2026-11-23 측량 자료 76파일에서 약 40장, 21개만 저장). 사이토플라즘 쪽은 `drive-save --manifest` 로 한 작업이 카드 한 장이 됐지만 관문 쪽은 그대로다 → 그 저장소에서 한도를 넘은 뒤의 요청을 근거 글 하나당 「묶음 승인 필요」 카드 하나로 모으거나 거절하고, 같은 요청은 같은 키로 막기. 영향: 유돌이 관문으로 드라이브에 직접 쓰면 카드가 다시 쏟아질 수 있음 · 심각도 중.
- **트리 카드의 목록 글은 카드를 대체(supersede)할 때 지워지지 않는다** — 트리 요청은 같은 키면 기존 카드를 돌려주므로 대체가 일어나지 않지만, 카드가 사라져 다시 올리면 옛 목록 글이 스레드에 남는다 → 목록 글 id 를 기록에 남겨 카드와 함께 지우기. 영향: 스레드에 옛 목록이 남음 · 심각도 낮음.

## 리눅스 한 줄 설치·처음 설치 막힘 고침에서 남긴 것 (2026-11-16)

- 도리 기본 설치에서 `python3 -m automation.doctor` 는 레거시 agent 계정 진단으로 가 `doctor-run` 경고만 낸다 → 도리 설치용 점검(포크·herdr·dori-serve·dori.env 네 줄·omo 로그인)으로 나누기. 영향: 처음 설치자가 README 의 doctor 안내를 따르면 헛경고, 중간.
- `dori-serve.service` 본문은 사이토플라즘 설치기 안의 상수다 → 포크 `setups/discord-aoe/systemd/` 에 같은 유닛을 두고 고정 커밋을 올릴 때 설치기가 포크 파일을 복사하게 옮기기(포크가 원형). 영향: 유닛을 고칠 곳이 둘, 낮음.
- 처음 설치 측정은 우분투 24.04(aarch64 컨테이너)와 windows-latest 러너에서만 했다 → x86_64 실기 노트북·macOS(systemd 없음, 상시 루프 없음)에서 한 번 더 재기. 영향: 그 환경의 막힘을 모름, 낮음.

## README 빠른 시작 다시 쓰기에서 남긴 것 (2026-11-16)

- **README 빠른 시작은 비개발자 역할 읽기 검토로만 검증했다** — 디스코드 개발자 포털 메뉴 이름, omo `/login` 화면, 첫 답장까지를 새 디스코드 봇·새 계정으로 실제로 따라가 보지 않았다 → 새 PC 한 대와 새 봇으로 README 만 보고 첫 답장까지 재고 다른 문구를 고치기. 영향: 화면 이름이 바뀌었으면 처음 설치자가 헤맴 · 심각도 낮음.
- **우분투 22.04 는 기본 Python 이 3.10 이라 설치기가 `CYTO-LINUX-NEEDS` 로 멈춘다** — README 는 deadsnakes 로 `python3.12` 를 깔고 다시 실행하라고 안내만 한다 → 설치기가 그 경우 깔 명령을 직접 출력하거나 지원 우분투 버전을 설치기에서 먼저 알리기. 영향: 22.04 사용자가 한 단계 더 함 · 심각도 낮음.

## 수리 기록 원자적 쓰기에서 남긴 것 (2026-11-21)

- 수리 쪽 다른 상태 저장(`repair_lifecycle.RepairLifecycleStore.transition`·`repair_ops_pending` 저장)과 다이제스트 수리 워처의 위치 파일은 임시 파일 뒤 `os.replace` 라 디스크가 차도 원본은 남지만, fsync 가 없고 실패하면 임시 파일이 남는다 → 같은 공유 도우미 `credential_rotation.files.atomic_write` 로 옮기기. 영향: 전원이 끊기면 빈 기록이 될 수 있고 임시 파일이 쌓임, 낮음.
- `repair_private_log.persist` 는 회차 원문 로그를 `write_text` 로 바로 쓴다 → 디스크가 차면 그 회차 원문이 잘린 채 남는다(다시 파싱하지 않아 수리 길은 막히지 않음). 원자적 쓰기로 옮기기. 영향: 그 회차 원문 일부 손실, 낮음.

## 유돌 stage 한도 256 MiB 에서 남긴 것 (2026-11-25)

- 노드 staging(`~/.local/share/yoodori-staging/`)과 Drive 공유 사본(`~/.hermes/mail-triage/drive-share/`)은 지우는 길이 없다 — 한도가 256 MiB 로 커져 큰 빌드 몇 번이면 수 GB 가 쌓인다(이번 작업 시점 staging 719 MB) → 보낸 지 오래된 사본·staging 파일을 정리하는 단계를 기존 정리 잡에 넣기. 영향: 노드 디스크 압박, 중간.
- Drive 업로드는 gws `+upload` 한 번(multipart)이고 재개가 없으며 gws 호출 상한은 600초다 — 200 MB 급 파일은 초당 약 340 KB 보다 느린 망에서 끝나기 전에 끊기고 처음부터 다시 올린다(메일은 나가지 않음) → 실제 업로드 시간을 재 보고 필요하면 업로드 호출만 상한을 늘리기. 영향: 느린 망에서 재시도 반복, 낮음.

## macOS systemctl 없음 설치 고침에서 남긴 것 (2026-11-27)

- **`tests/unit/test_meeting_deploy_notice.py` 는 체크아웃 경로에 `systemctl` 이 들어 있으면 10건이 거짓으로 실패한다** — 가짜 ssh 가 남긴 명령 기록 전체에 `systemctl` 낱말이 없는지 보는데, 그 기록의 `PYTHONPATH=<체크아웃>` 에 경로가 그대로 들어간다(워크트리 이름 `cyto-mac-systemctl` 에서 실제로 났다) → 체크아웃 경로를 뺀 명령만 보거나 `systemctl ` 호출 모양으로 찾기. 영향: 그런 이름의 워크트리에서 local_ci 영수증이 안 나옴 · 심각도 낮음.
- **도리 설치 계획 줄은 macOS 에서도 `dori-herdr-server`·`dori-serve-unit` 을 `systemctl --user` 로 켠다고 적는다** — `dori_herdr.plan` 은 systemd 가 있는지 보지 않고 윈도우만 따로 적어, 실제로는 `DORI-HERDR-NO-SYSTEMD` 로 건너뛸 두 단계를 먼저 보여 준다 → 계획에서도 `systemctl` 이 없으면 두 단계를 「건너뜀(systemd 없음), herdr 탭에서 omo·dori serve」로 적기. 영향: 맥 사용자가 계획 줄과 결과가 달라 헷갈림 · 심각도 낮음.

## 공지 틀 줄 빼기에서 남긴 것 (2026-12-15)

- **수리 승인 카드는 아직 결정·취소 시·다음·참조 줄을 보인다** — `repair_approval_content.py` 의 동결 읽기 문법이 게시 글을 다시 읽어 승인 digest 를 대조하므로, 모양을 바꾸려면 새 판본과 함께 워처·적용 게이트의 읽기 문법과 저장 스키마를 고쳐야 한다(`.omo/plans/repair-report-*.md` 가 막은 범위와 겹침) → 그 계획과 조율한 뒤 v6 판본 수리 카드를 추가. 영향: 형이 보는 수리 카드 모양, 승인 판정 무관 · 심각도 낮음.
- **위키 저장 카드와 통지 세 가지는 옛 판본에 남았다** — 위키 카드는 RULES.md 가 `wiki_gate.py` 를 동결해 v2 그대로 두었다. 음성 등록 성공 통지(복구 줄의 파일명이 `owner_text` 진단 판정에 쓰임)·배포 재시도 저장 큐 원문·릴리스 카드(Q447 뒤 게시 없음) → 음성 등록은 복구 안내를 진단 판정과 분리한 뒤 v6로. 영향: 드문 통지의 모양 · 심각도 낮음.

## 다이제스트 첫 글 카드 링크에서 남긴 것 (2026-12-20)

- **캘린더 독립 다이제스트(`calendar_digest_threads`)의 첫 글은 아직 한 요청용 「🔔 승인 대기」 문구다** — 메일 다이제스트가 그날 스레드를 열면 쓰이지 않고 노드의 마지막 기록도 2026-10-16이라 이번엔 메일 첫 글만 고쳤다 → 그 경로가 다시 쓰이면 같은 `refresh_notice`를 그 `DigestStore` 저장 콜백으로 붙이기. 영향: 거의 쓰이지 않는 경로의 글 모양 · 심각도 낮음.
