# 기관메일 exit 2 분리와 수신자 순위

## 무엇을

기관메일(mailon)의 종료코드 2를 **인증 실패**와 **브라우저 실패**로 갈라서, 서로 다른
`error_code`와 서로 다른 안내문을 낸다. 가릴 근거가 없으면 둘 중 하나로 단정하지 않는다.
그리고 이름→주소 해석(`resolve`)의 후보 순서를 결정론으로 두고, 주소가 여러 개면 그 사실을
`ambiguous`로 알린다.

## 왜

**5일짜리 오진이 이 한 줄에서 나왔다.** 소유자의 논문 메일이 막힌 동안 원인은 계속
"기관메일 인증 실패"로 보고됐다. 실제 원인은 로그인 완료 오판과 메일함 SPA 기동 경쟁이었고
자격증명은 멀쩡했다. mailon의 exit 2는 이름부터 `auth_or_browser_error` — 두 부류를 한
코드로 접은 값인데, 래퍼가 그것을 조건 없이 `auth_error`로 접고 첫 줄부터 인증 실패라고
**단정**하는 안내문을 붙였다. 그래서 수리 방향이 반대로 돌아 비밀번호 교체 권고까지 갔다.
가를 신호는 이미 있었다(`classify_stderr`가 stderr에서 뽑는 `failure_signature`). 쓰지
않았을 뿐이다.

**resolve는 한 사람에 대해 순위 없는 후보를 돌려줬다.** 실측에서 후보 3건 중 주소는 2종이었고
(`organization`·`contacts`가 같고 `history`가 달랐다), 어느 쪽이 현재 유효한지 판정할 신호가
응답에 없었다. 호출자가 임의로 고르면 **잘못된 수신자에게 발송**되고 그건 되돌릴 수 없다.

덤으로, 재인증 안내문 ③이 2026-07-30에 이 저장소로 흡수된 `~/emailAutomation`을 가리키고
있었다. 하필 장애 대응 중에만 읽히는 문구라 평소에는 낡은 채로 드러나지 않는다.

## 사용 시나리오

**브라우저 문제일 때.** compose가 기동 경쟁으로 죽으면 이제 `error_code`가 `browser_error`로
나오고, 안내문은 "자격증명 문제가 아니므로 재인증·비밀번호 교체로 가지 말 것"으로 시작해
잔여 chrome 정리 → agent-browser 확인 → selector 순으로 이끈다. 프로세스 종료코드는 여전히
2라서 이 코드로 분기하던 호출자는 아무 영향을 받지 않는다. 느린 페이지가 남기는 agent-browser
문구(`CDP command timed out`·`Resource temporarily unavailable`·`Operation timed out`)도
2026-12-01부터 `cdp_timeout`·`browser_daemon_busy`·`operation_timeout` 시그니처로 브라우저 쪽에
들어간다(전에는 `unclassified` → `auth_or_browser_error`). 로그인 칸이 90초 안에 뜨지 않아
아무것도 입력하기 전에 끝난 실패(`login form ... did not appear`)도 2026-12-13부터
`login_form_not_ready` 시그니처로 브라우저 쪽이다. 그날 웹메일이 로그인 페이지를 몇 시간째
느리게 보내는 동안 이 실패가 인증일 수도 있다는 모호한 안내로 나갔다. mailon 이 agent-browser
호출 하나를 90초에서 끊은 실패(`agent-browser timed out after`)와 아직 안 만들어진 페이지 요소에서
페이지 스크립트가 터진 실패(`stderr=✗ Evaluation error`)도 2026-12-14부터 `command_timeout`·
`page_script_error` 시그니처로 브라우저 쪽이다. 그날 둘이 `unclassified`로 읽혀 느린 사이트 한 시간
유예 없이 고장이 열렸다. 로그인 칸을 제출했는데 로그인 페이지를 떠나지 않은 실패(`login did not
leave`)는 잘못된 OTP 와 멈춘 제출을 가릴 수 없어 그대로 미정이다.

**느린 페이지 끝에 수집이 터질 때(exit 3).** 느린 페이지 뒤 재시도가 받은메일함 folderUid 를 끝내
못 찾거나(`could not resolve inbox folderUid`), 재시도가 남은 시간을 다 쓰면(`sync retry deadline
reached`, 시그니처 `retry_deadline`) mailon 은 exit 2 가 아니라 exit 3(구조 실패)으로 끝나고 래퍼는
state.db 폴백으로 답한다. 2026-12-18 에는 이 길이 exit 2 분류를 거치지 않아 `mail-sync-watch` 줄에
`browser_error` 가 없었고, 느린 웹메일 두 틱 만에 고장이 열렸다. 이제 워처가 폴백의 시그니처를 같은
분류로 읽어 브라우저 쪽이면 `error_code=browser_error` 를 실어 느린 사이트 한 시간을 기다린다.

**그 실행이 이미 느린 페이지를 만났을 때.** 12-13·12-14·12-15·12-18 네 번 모두 같은 느린 웹메일이었는데,
마지막 FAIL 줄이 분류가 아직 모르는 문구여서 두 번째 틱에 고장이 열렸다. 그래서 래퍼가 그 실행의
출력(mailon 로그와 stderr) 에 mailon 자신의 느린 페이지 재시도 줄(`failed on a slow page`·`no time left for a
second one`)이나 agent-browser 의 시간 초과 오류(`CDP command timed out` 등)가 있으면
`slow_page_seen` 으로 남기고, 그러면 끝 문구가 무엇이든(처음 보는 문구·크래시 포함)
`browser_error` 로 읽는다. 페이지가 인용한 글(`snippet=`)은 빼고 본다. 로그인 거부(`LoginError`)는 그래도
첫 틱에 열고, 로그인 페이지를 떠나지 못한 실패(`login did not leave`, 시그니처 `login_not_left` — 틀린
OTP 나 잠긴 계정과 구별되지 않는다)는 느린 페이지 뒤에도 미정으로 두 번째 틱에 연다. 느린
페이지 없이 난 크래시·모르는 실패도 예전처럼 두 번째 틱에 연다. 네 꼴과 처음 보는 문구,
진짜 고장 네 가지는 `tests/unit/test_mail_sync_slow_run.py` 가 래퍼→워처→고장 원장까지 한 줄로 고정한다.

**agent-browser 가 스스로 낸 오류일 때.** 같은 날 04:42Z 에는 느린 두 틱 뒤 세 번째 실행이 로그인
페이지를 여는 단계에서 40초 만에 `stderr=✗ Navigation failed: net::ERR_TIMED_OUT` 으로 끝났다. 아무 칸도
입력하기 전이고 그 실행에는 느린 페이지 줄도 없어 `unclassified` 로 읽혔고, 연속 두 번째 규칙으로 고장이
열렸다(같은 느린 웹메일의 다섯 번째 새 문구). 이제 위 이름들이 잡지 않은 agent-browser 자신의 오류 줄
(`stderr=✗ `, 페이지 인용 `snippet=` 은 빼고)은 맨 마지막 순서의 시그니처 `agent_browser_error` 로 브라우저
쪽이다. 브라우저 도구가 실패한 것이지 웹메일이 자격증명을 거부한 것이 아니기 때문이다. `LoginError`·
로그인 id 칸(`ipt-id`)·`login did not leave` 는 앞 순서라 그대로 이긴다.

**메일 페이지가 끝내 안 만들어질 때.** 로그인은 됐는데 메일 페이지가 스스로를 만들지 못해
mailon 이 `mail page did not build itself` 를 남기면 시그니처 `page_not_booted` 로 읽혀
`browser_error` 가 된다(2026-12-01 전에는 `unclassified` 였다). 그 전에 mailon 은 아직
읽히는 중인 문서를 최대 45초 더 기다리므로, 느린 날에도 `resolve` 가 주소를 찾는다.

**진짜 인증 문제일 때.** stderr에 `LoginError`가 있으면 예전처럼 `auth_error` + 재인증
절차가 나온다. 다만 ③번 수동 검증 단계는 실재하는 런타임
`~/.hermes/mailon-runtime/current`를 가리킨다.

**가릴 수 없을 때.** 시그니처가 없으면 `auth_or_browser_error`로 두고 "둘 중 하나로
단정하지 말 것 — 단정이 수리 방향을 반대로 돌린 실측 선례가 있다"고 말한다. 모르는 것을
모른다고 말하는 것이 fail-closed다.

**이름으로 메일 보낼 때.** `resolve --name 김샘플`의 후보는 `organization` → `contacts` →
`history` 순으로 정렬돼 오고, 주소가 2종 이상이면 `ambiguous: true`와
`distinct_address_count`가 함께 온다. 에이전트는 후보 수가 아니라 **주소 수**로 판단한다 —
후보가 셋이어도 주소가 하나면 물어볼 것이 없고, 주소가 둘이면 자동 선택 없이 cha에게 묻는다.

**호스트를 안 준 채 배포할 때.** `skills/mail/deploy.sh`가 `DEPLOY_SSH_HOST` 없이 실행되면
`DEPLOY-BLOCK`으로 즉시 멈춘다(exit 3). 예전에는 해석되지 않는 이름으로 ssh를 시도해 DNS
오류가 났고, 그 메시지는 진짜 원인("변수를 안 줬다")을 가리키지 않았다.

## 관련

- 분기 판정: `skills/mail/scripts/mailon_failure.py` (`classify_exit_two`)
- 후보 순위·모호성: `skills/mail/scripts/mail_wrapper_read.py` (`rank_candidates`,
  `distinct_addresses`) · 우선순위 상수는 `mailon_interface.RESOLVE_GROUP_PRIORITY`
- 검사: `tests/unit/test_mailon_failure_split.py` · `tests/unit/test_deploy_host_fail_closed.py`
- 문서: `skills/mail/SKILL.md` 종료코드 표와 resolve 판정 규칙(v1.5.9)
- 외부효과: 없다. 발송은 변함없이 소유자 ✅ 게이트를 거치며, 이 변경은 그 게이트 앞의
  진단과 후보 제시 방식만 바꾼다.
