# dori/ — 도리 기반 사이토플라즘의 저장소 층

cytoplasm 은 그대로 제품 저장소이고, 이 폴더가 그 위에 **도리**(상시 메신저 에이전트)를 얹는다.
도리 코드 자체는 포크 `orientpine/omo-dori-mode-experimental` 에 있고, 여기에는 그 포크를
어느 커밋으로 받을지와 기본 도리 구성의 틀만 있다.

| 층 | 어디 | 담는 것 |
|---|---|---|
| 범용 도리 | 원본 core(sisyphuslabs/dori-superagent)와 덧층 extras(orientpine/dori-extras) | lane·질문 카드·스레드·5분 완료 확인 같은 공통 동작 |
| 기본 도리 구성 | 이 폴더(공개) | 도리 고정 커밋 두 줄(core·extras), 역할 템플릿, 아바타 |
| 설치별 설정 | 각 설치의 `~/.dori/`·작업 폴더 | 봇 토큰·채널·소유자 id, 소유자가 고쳐 쓴 지침 |

## 무엇이 있나

- `pin.toml` — 두 층의 URL 과 고정 커밋(40자 SHA): `[core]` 원본 sisyphuslabs/dori-superagent(`~/.dori/core`,
  `bun install` 만)과 `[extras]` 우리 덧층 orientpine/dori-extras(`~/.dori/extras`, 스킬·`dori` 명령·예시 설정·herdr 유닛,
  예전 포크 자리 — 코어 명령은 그 `dori` 가 core 로 넘긴다). 설치기는 각 층의 이 커밋만 받고 `git rev-parse HEAD`
  가 같은지 확인한다. 서명 릴리스 태그가 이 파일까지 덮으므로 서명되지 않은 도리 코드가 설치되는
  길이 없다. 배포 영수증(`/srv/autophagy-private/deploy-all/receipt.json`)의 `dori_pin` 이 이 값을
  그대로 말한다.
- `roles/roles.toml` — 역할 목록. 리드(짱도리) 하나가 기본이고, 비서(유도리)·옥도리(카톡)·
  무도리(회사 업무·긴 문서)·공도리(연구)는 선택이다. 포크 공통 지침은 긴 문서를 무돌에게 맡기라고
  하는데, 무도리를 깔지 않은 설치에서는 역할 템플릿이 그 일을 비서 일을 맡은 도리에게 돌린다.
- `roles/secretary.md.tmpl` — 비서 일(메일·일정·할 일·문서·기억·회의록) 규칙. 유도리를 고르면
  유도리 지침에, 안 고르면 리드 지침에 들어간다(리드 쪽 앞말은 `roles/lead/secretary-self.md.tmpl`,
  유도리에게 넘길 때는 `roles/lead/secretary-delegated.md.tmpl`). 무도리·공도리 지침의 「비서」 자리도
  같은 선택을 따른다.
- `roles/<역할>/AGENTS.md.tmpl` — 그 도리의 역할 규칙. 설치기가 `{{OWNER_CALL}}`(도리가
  소유자를 부르는 말)과 포크 경로를 채운다. 실명·채널 id·경로·토큰은 들어 있지 않다.
- `roles/<역할>/avatar.md` — 그 도리의 아바타 이미지 프롬프트(소유자 확정본, 원문 그대로).
- `roles/<역할>/avatar.jpg` — 소유자가 만든 원본 그림(메타데이터 지움). 저장소 템플릿으로만 두며, 설치기는 `avatar.md` 만 깔고 이 그림은 깔지 않는다.

## 설치

```bash
python3 -m automation.install.wizard            # 메뉴에서 1. dori (기본)
python3 -m automation.install --dry-run         # 계획만 (쓰기·네트워크 없음)
python3 -m automation.install.dori --role okdori --owner-call 형
```

이미 있는 파일은 덮지 않는다. 같으면 넘어가고, 다르면 차이만 보여 주고 그대로 둔다. 이미 있는
`~/.dori/core`·`~/.dori/extras` 중 하나라도 고정 커밋이 아니면 아무것도 설치하지 않는다(`--update` 는 설치기가 받은
깨끗한 체크아웃만 옮긴다). 예전 포크 체크아웃 `~/.dori/src` 는 건드리지 않는다. 자세한 것은
[설치 가이드 「도리 프로필」](../docs/guide/install.md#도리-프로필)과
[기능 소개](../docs/기능소개/도리-저장소-층.md).

## 고정 커밋 올리기

어느 층의 main 도 자동으로 따라가지 않는다. 올릴 때는 `pin.toml` 의 `[core]`·`[extras]` `commit` 을 바꾸는
PR 하나를 만들고, 릴리스 노트에 "도리 원본 <짧은 SHA>·덧층 <짧은 SHA>: 바뀐 것" 을 적는다. core 는 그때 최신
main 중 extras 와 함께 점검이 통과한 커밋으로 올린다.

## 소유자 결정

- 2026-10-18 00:10 KST: "나는 도리 기반의 사이토플라즘을 계속 배포하고싶은데, 내가 지금 구성한
  기본 도리 구성을 배포하도록 하고, 기존 사이토 플라즘의 모든 기능이 녹아들면 좋겠어." 같은 글에서
  비서 도리 이름은 "YooDori(유도리)로하자", "사이토플라즘에서 이제 peer는 필요없어".
- Q216: "추천대로 Q1~Q7 진행" — 도리 넷(짱돌·옥돌·무돌 + 유돌), peer 없음.
- Q219(00:18 KST): "전부 추천대로 — 저장소 층부터 시작 (추천)" — 저장소 안 A(cytoplasm 이 제품,
  포크는 커밋 고정 의존), 공개 기본 구성은 리드+비서·옥돌·무돌은 선택, 고정 커밋 PR 로만 올림.
- 유돌 아바타: 00:16 KST "1번 좋네!"(말랑 젤리 비서판).
- 2026-12-12: "내 지금 설정이 기본이 되게 해" — 소유자 노드처럼 리드 하나가 비서 일까지 하는 구성을
  기본으로 한다(Q219의 리드+비서 기본을 대체). 유도리는 선택 역할로 남는다.

저장소 층은 P6에서 기본 설치 경로가 됐다. 기존 노드의 멈춘 Hermes·peer·잡은 삭제하지 않는다.
P5 제거는 별도 결정이며 [메이저 소개](../docs/기능소개/도리-기반-메이저.md)와
[업그레이드 가이드](../docs/guide/install.md#p6-기존-노드-업그레이드와-복구)가 경계를 설명한다.
