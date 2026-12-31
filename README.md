# deepagent-template

디지털 트윈 시스템(edge → Redis/MongoDB/Kafka를 경유하는 서비스들 → REST API)을
대상으로 하는 **운영 모니터링 에이전트** 템플릿이다. `langgraph-template`(리포팅용
LangGraph 템플릿)의 후속작으로, LangGraph의 "개발자가 control flow를 지정한다"는
장점과 DeepAgent의 "태스크를 분할하고, 컨텍스트를 영속화하고, 서브에이전트에
위임한다"는 장점을 한 시스템 안에 결합했다.

> 대상 시스템에는 **완전 읽기 전용**이다. 이 에이전트는 아무것도 쓰지 않는다 —
> Redis/MongoDB/Kafka 어댑터는 코드 수준에서 쓰기 경로를 갖지 않고,
> REST는 config에 손으로 등재한 항목만·닫힌 body 스키마를 통과한 요청만 나간다.

## 이게 뭘 하는가

두 가지 방식으로 조사 케이스를 연다. 어느 쪽이든 **같은 조사 엔진**(`src/application/graph.py`)을
탄다 — 원인 판정과 조치 권고가 나오는 로직은 하나뿐이고, 케이스가 어떻게
열렸는지만 다르다.

1. **사람이 문제를 제기** — `python -m src chat --gbm mx --fct gumi`로 특정 사업부/시설의
   증상을 말로 설명하면, 에이전트가 대화형으로 접수(intake) 질문을 던지고 케이스를
   열어 조사한다.
2. **에이전트가 스스로 순찰** — `python -m src patrol run`이 config에 등록된 점검들을
   주기적으로(interval/cron) 돌며 이상을 탐지하면, 같은 조사 엔진으로 케이스를
   자동으로 연다.

조사는 가설 세우기 → 서브에이전트(`data_prober`/`code_tracer`/`recompute_verifier`)로
증거 수집 → 통합 → (필요하면 사람에게 질문) → 판정 → 인용 검증의 라운드를
최대 상한(`engine.max_rounds`, 기본 6)까지 반복한다. 판정은 **인과 사슬**(근본
원인 + 기여 요인)이며, 모든 주장은 실제로 수집된 증거 id를 인용해야 하고 이
인용은 그래프 안에서 결정론적으로 검증된다(`verify` 노드 — LLM 없음).

원천 데이터는 정상인데 파생 결과값만 이상한 "변환 버그" 케이스가 이 시스템의
핵심 난제다 — `code_tracer`가 대상 서비스의 실제 소스 코드를 읽고,
`recompute_verifier`가 코드를 따라 값을 재계산해 관측치와 대조하는 방식으로
접근한다.

케이스를 여는 세 번째 길이 있다. **HTTP 표면**(`python -m src api`)이 케이스를 쓰고
이벤트를 읽는다 — 조사는 하지 않는다(어댑터도 워커도 import하지 않고, 그 경계를 테스트가
import 그래프로 지킨다). 웹 UI가 붙을 자리다.

그리고 조사와 **모양이 다른** 기능이 하나 있다. **Fleet 집계**는 사이트를 가로질러 지표
하나를 모아 리포트를 낸다 — 증상도 조사도 판정도 없으므로 케이스가 아니고, `config/scenarios/`에
따로 산다. 리포트는 **커버리지를 숫자보다 먼저** 보인다.

조사가 끝난 뒤 사람이 실제 원인을 되먹이면(`case label`) 그것이 **학습 루프**다. 종결
라벨이 30건을 넘고 종결의 절반을 넘기 전에는 어떤 정확도도 계산하지 않는다 — 12/40으로
낸 30%는 다음 주에 뒤집힐 숫자이기 때문이다.

## 문서 지도

| 문서 | 무엇을 위한 것인가 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 4계층 구조, 두 모드의 실제 실행 경로, 케이스 수명주기, 조사 엔진 그래프 |
| [docs/tutorial.md](docs/tutorial.md) | 새 순찰 점검 하나를 처음부터 끝까지 추가해보는 실습 |
| [docs/config-reference.md](docs/config-reference.md) | `config/`·`.env`·`knowledge/`의 모든 키를 총망라한 레퍼런스 |
| [docs/howto.md](docs/howto.md) | "~하고 싶다"로 찾아가는 작업별 색인 |
| [docs/glossary.md](docs/glossary.md) | Case, Verdict, Envelope 등 용어집 |
| [docs/going-live.md](docs/going-live.md) | 스텁 어댑터 → 실제 시스템 연결 전환 가이드 |
| [docs/file-map.md](docs/file-map.md) | 파일별 역할과 데이터 흐름 — **어느 파일을 열어야 하는가** |
| [docs/for-implementers.md](docs/for-implementers.md) | "X를 추가하려면" 레시피 — **무엇을 어떤 순서로 만지는가** |
| [docs/backlog.md](docs/backlog.md) | 남은 부채 — **무엇이 열려 있고 왜 아직 안 갚았는가** |
| [docs/holmesgpt/README.md](docs/holmesgpt/README.md) | HolmesGPT 소스 조사와 비교 — **도입할 것인가, 무엇을 가져올 것인가** |
| [tests/README.md](tests/README.md) | 테스트 철학과 실행법 |
| [CLAUDE.md](CLAUDE.md) | 이 코드베이스에서 작업하는 AI 에이전트를 위한 규율 |
| [docs/superpowers/specs/2026-09-02-ops-monitoring-design.md](docs/superpowers/specs/2026-09-02-ops-monitoring-design.md) | 승인된 시스템 설계 스펙 원본(단일 진실 소스) |

## 5분 빠른 시작

리포에는 실제로 동작이 검증된 예시 트리가 들어 있다: `config.example/`(mx/gumi
사이트 하나, 순찰 점검 하나)와 `knowledge.example/`(그 사이트의 토폴로지). 아래
명령들을 그대로 복사해 실행하면 아무것도 새로 만들지 않고 바로 동작을 확인할 수
있다.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

```bash
cp .env.example .env
```

`.env.example`은 예시 트리(`config.example`/`knowledge.example`)가 그대로
참조할 수 있는 값들로 이미 채워져 있어(가짜 호스트명·`LLM_API_KEY=sk-example`
등) 별도로 편집하지 않아도 아래 명령들이 바로 통과한다. 참고로
`app.json`이 `llm.profiles`(judge/subagent/lead)를 지정하고 있으면, 실제로
LLM을 호출하는 점검이 하나도 없어도 **기동 검증이 `LLM_API_KEY` 존재 자체를
요구한다**([기동 검증 항목](docs/config-reference.md#기동-검증-항목-srcbootpy) —
"키가 없으면 나중에 조용히 깨지느니 기동 시점에 막는다"는 철학). 예시 사이트(`config.example/gbm/mx.json`)의 점검은
`judge: "rule"`이라 실제로 LLM을 부르지는 않는다. 자신의 사이트를 채울 때는
이 값들을 실제 접속 정보로 바꾸면 된다.

```bash
# 사이트 목록
python -m src registry --config-root config.example --repo-root .

# 기동 검증 단독 실행 — config·토폴로지·룰 타깃 정합성을 전부 확인
python -m src knowledge validate --config-root config.example --repo-root .

# 병합된 사이트 config와 값의 출처(어느 계층에서 왔는지) 확인
python -m src config show --gbm mx --fct gumi --config-root config.example --repo-root .

# 순찰 데몬을 5초만 띄워본다 — 예시 점검은 3초 간격이라 그 안에 실제로 한 번 돈다
python -m src patrol run --for-seconds 5 --stub-seeds stub-seeds.example.json \
  --config-root config.example --repo-root .

# 케이스 목록(메모리 백엔드는 프로세스가 끝나면 사라진다)
python -m src case list --config-root config.example --repo-root .

# HTTP 표면 — 케이스를 쓰고 이벤트를 읽는다(조사는 patrol run이). Ctrl-C로 내린다
python -m src api --port 8080 --config-root config.example --repo-root .
```

`api`는 세 프로세스(`api` / 워커=`patrol run` / 순찰) 중 하나이고 **대상 시스템에
붙지 않는다** — 어댑터가 없다. 그래서 `--stub-seeds`도 받지 않는다. 예시 트리는
메모리 백엔드라 `api`가 연 케이스를 다른 터미널의 `patrol run`이 못 본다(켜지며
경고한다) — `POST /cases`와 읽기 엔드포인트까지만 여기서 확인되고, 두 프로세스가
저장소로 만나는 전 구간은 Mongo 백엔드에서 돈다. 같은 프로세스 안에서 그 전 구간을
도는 통합 테스트는 `tests/api/`에 있다.

`patrol run`은 여기서 실제로 끝까지 간다 — 케이스가 **둘** 열린다.
`api.oee_range`가 `oee=512`에서 범위 초과를 잡고(`concern: system` — 파이프라인
신호), `prod.status_matches_plan`이 "계획은 생산중인데 실제는 NO PLAN"을 잡는다
(`concern: operation` — 현장 상태). 둘 다 조사가 시작되고 `output/`에 보고서가
쓰인다. 플래그를 빼고 쳐 보면
아무 케이스도 안 열린다 — 스텁에 아무것도 없으면 점검이 404 error로 끝난다.

**가짜 응답이 config가 아니라 플래그인 이유**: 실제 대상에 붙일 때는 플래그를
빼면 되고, **빼는 것을 잊을 수 없다.** config에 남는 설정이면 "실전환 전에 지워라"를
체크리스트에 적어야 하고, 그건 사람의 기억에 기대는 안전이다.
`.env.example`의 `LLM_BASE_URL`은 실재하지 않는 예시 호스트라 조사는 첫 LLM
호출에서 멈추고(키가 틀린 게 아니라 연결이 안 된다), 보고서는 그 사실을
caveat(`LLM 호출 실패 — OpenAIConnectionError`)과 조사 단계 체크리스트로
**그대로 적는다** — 가설 수립과 판정이 ❌, 도달하지 못한 네 단계가 ⬜다.
조용히 성공한 척하지 않는 것이 이 시스템의 기본 동작이다. 실제 게이트웨이를
가리키면 그 뒤가 이어진다.

예시 점검의 `interval: "3s"`는 빠른 시작이 5초 안에 끝나라고 낮춰 둔 값이다 —
실제 운영 간격은 분 단위로 잡는다.

여기까지 됐다면 [docs/tutorial.md](docs/tutorial.md)로 넘어가 실제로 이상을
하나 만들어서 순찰이 잡아내고 조사해 보고서를 내는 과정을 끝까지 따라가 보라.

자신의 프로젝트로 시작하려면 두 예시 트리를 복사해서 채워 나가면 된다:

```bash
cp -r config.example config
cp -r knowledge.example knowledge
```

키·계층 구조는 [docs/config-reference.md](docs/config-reference.md)를 참고.

## 저장소 구조

```
src/
  application/    조사 엔진 — 그래프 배선(graph.py), 노드(nodes.py), State, 워커, 큐, 접수(intake)
  domain/         순수 도메인 모델 — Case, Verdict, Envelope, 이벤트, 포트(ABC) 정의
  infrastructure/ 실제/스텁 어댑터, 체크포인터, Mongo 저장소, LLM 팩토리
  patrol/         순찰 — 프로브 레지스트리, rule 판정, 게이트, 스케줄러, 데몬
  presentation/   보고서 렌더링, 메일 발송
  knowledge/      토폴로지·배포 지식 로더
  config/         config 스키마·로더·병합·env 해석
  boot.py         기동 검증 — 문제를 전부 모아서 시끄럽게 실패하는 철학
  __main__.py     CLI 엔트리
  api/            HTTP 표면 — 케이스를 쓰고 이벤트를 읽는다(조사는 안 한다)
  fleet/          사이트를 가로지르는 집계
tests/            src/와 미러링된 테스트 트리 (계층별)
config.example/   동작이 검증된 예시 config 트리
knowledge.example/ 그 예시의 토폴로지
docs/             이 표에 나열된 문서들
docs/superpowers/ 설계 스펙과 구현 계획 원본(과거 기록)
ref/              LangGraph/LangChain 참고 자료(설계 시 사용)
```

## 상태

**v2 완결.** 설계 스펙(§0~§7 + 부록 A)의 계획 1~5와 v2 방향 문서의 계획 6~22가
`main`에 머지됐고 1000건이 넘는 테스트가 통과한다(정확한 수는 `pytest tests/`가 말해
준다 — 여기 숫자를 박아 두면 커밋마다 낡는다). 집행된 계획 문서는 전부
`docs/superpowers/plans/`에 남아 있다.

v2가 더한 것: 프로세스 경계(내구성 큐·원자 lease), 보고서 2단 렌더와 HTML, REST 등재
항목 레지스트리와 파라미터 해석기, pinned OpenAPI 대조, concern 축, 접수 경계, HTTP 표면,
다중 RCA 후보와 Timeline, 학습 루프(라벨·캘리브레이션), Fleet 집계.

"개발 시스템"(코드 수정·데이터 정합성 보정 등 능동적 개입)은 여전히 범위 밖이다 —
이 시스템은 대상에 대해 완전 읽기 전용이고 조치 실행은 사람의 몫이다.
