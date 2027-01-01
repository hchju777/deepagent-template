# 12a단계 — conclude + verify (인용 검증된 판정)

> **목적**: 조사가 끝나면 **판정이 항상 생기고**, 그 판정의 인용은 **코드가 검사한다.** 10a·10b의
> 울타리는 안 바꿨다 — integrate 뒤에 두 노드(`conclude`·`verify`)를 붙였고, 판정자는 10b의
> frame·integrate처럼 **주입받는 함수**다(`EngineDeps.conclude`).
> 상태: **만들기 끝(10-06)** → 사내 리뷰 4번 뒤 정확도 라운드 R2~R4 — R2 끝(측정 #5, 10-13), **R3 진행 중**(R3-5v, 11-03; 종료 조건은
> [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3-5v). 측정 기록은 [review-12a-4.md](review-12a-4.md). 보고서·이벤트는 12b.

```bash
python -m src case investigate c-1 --stub-seeds examples/stub-seeds.json
python -m src case dryrun --plan examples/case-ladder.json --stub-seeds examples/stub-seeds.json
```

```
  라운드 5 — 끝난 이유: no_runnable
  판정 data_loss (medium) — 끝점은 컬렉션의 alarm 수를 세어 배지를 만드는데, 원천 재집계는 2이고 배지는 0이다. …
    원인 sink — 원천에는 alarm 문서가 둘인데 배지는 0 — …  (t-3.e1 t-4.e1)
    후보 api [low] — 끝점의 집계가 다른 것을 셀 가능성 — …  (t-2.e1)
    권고 sink의 쓰기 이후 배지 집계가 갱신되는 경로를 확인한다
    검증 통과
```

## 종료 판단 (시작할 때 적음, 10-06)

1. 조사가 **어떻게 끝나든** State에 `Verdict`가 생긴다 — 리드 conclude·상한·no_runnable·llm_error 전부.
   llm_error와 증거 0건은 LLM을 묻지 않고 코드가 `degraded`를 찍는다.
2. verify는 LLM 없이 인용을 검사한다. 인용 우주는 `state.evidence`, 불완전 증거로 주장하면 caveat 요구,
   문제가 있으면 한 번 되묻고 그래도 안 되면 걷어내고 낮은 확신으로 통과.
3. `case investigate`·`case dryrun` 출력에 판정이 보이고, 측정판에서 "sink 하나, 인용 전부 실재"가 나온다.
4. `verdict_type`은 코드가 쥔 닫힌 집합이고 `degraded`는 LLM이 못 낸다. 프롬프트에 사내 어휘 없음.

넷 다 됐다. 3의 측정판 결과는 아래 "측정판 확인".

## 무엇을 LLM이 정하고 무엇을 코드가 쥐는가

| | |
|---|---|
| **LLM** | 판정의 서술 · 어느 부품이 원인인가 · 후보와 기여 요인 · 권고 · `verdict_type` 여섯 중 하나 · 확신 |
| **코드** | 판정이 **반드시 생기는 것** · `degraded` 낙인 · 인용 우주(`state.evidence`) · 불완전 증거의 caveat 요구 · `component`가 실재하는 이름인가 · 후보 상한 3 · relation 길이 · 최상위·기여 요인의 confidence 제거 · 되묻기 한 번 · 강등 규칙 |

### `degraded`는 코드만 찍는다

"조사했는데 못 가렸다"(`inconclusive`)와 "조사가 안 돌았다"(`degraded`)는 다른 사실이다 — 전자는
운영이 읽을 판정이고 후자는 우리 시스템의 고장이다. 리드가 `degraded`를 고를 수 있으면 둘이 섞인다.
그래서 `Verdict.verdict_type`에는 있고(코드가 만든다) 리드가 내는 `lead.ConcludeReply`의 어휘에는 없다 —
리드가 내면 `validate`가 거부하고 수리 재시도로 간다. `tests/domain/test_verdict_model.py`가 두 집합의 차이를
단정한다.

코드가 `degraded`를 찍는 자리 넷(`nodes.make_verdict_nodes.conclude`):

| 언제 | 왜 LLM을 안 묻나 |
|---|---|
| `stopped_by == "llm_error"` | 죽은 LLM을 한 번 더 부르는 것이고, 성공하면 **안 돈 조사에 판정이 생긴다** |
| 증거 0건 | 인용할 것이 없어 어떤 판정도 근거가 없다. 실패한 태스크의 사유가 caveat에 남는다 |
| 판정자가 없다(`EngineDeps.conclude is None`) | 배선 누락 — 조용히 None이 아니라 "판정자 없음"이 남는다 |
| 판정을 못 받았다(JSON 실패·어휘 위반·예외) | 사유가 caveat와 `llm_errors`에 남는다 — 프롬프트가 안 먹히는 것이 보여야 한다 |

frame이 죽어도 **END가 아니라 conclude로 간다**(`route_after_frame`) — 그래야 죽은 조사에도 판정이 남는다.
참조 템플릿은 frame 실패를 END로 보내 verify를 안 거쳤고, 보고서 쪽이 그 구멍을 따로 메우고 있었다.

### verify — 규칙 셋, 되묻기 한 번, 강등

```
conclude → verify → (문제 없음 → END)
                  → (문제 있고 첫 시도 → conclude 재작성: 프롬프트에 `## 재작성` 블록)
                  → (문제 있고 두 번째 → 걷어내고 강등 → END)
```

1. 다리(`root_cause`·`alternates`·`contributing`)마다 인용이 있어야 하고, 인용한 id는 **`state.evidence`**에
   있어야 한다. Store 전체가 아니다 — Store에는 error 태스크가 남긴 고아 본문도 있어, 그걸 기준으로 삼으면
   리드가 본 적 없는 id를 인용해도 통과한다(규율 3).
2. 잘린 표본(`complete=False`)으로 주장했으면 caveat에 **그 id**가 있어야 한다. 경계는 ASCII로 본다 — 정규식의
   단어 문자는 한글도 포함해서 "t-1.e1은 잘렸다"의 조사(은)가 id에 붙어 "명시하지 않았다"가 됐다(테스트가
   먼저 잡았다).
3. `component`는 **토폴로지의 서비스 이름**(`EngineDeps.components`)이거나 **리드가 본 증거·그래프 이름**에
   있어야 한다(`_universe` — 태스크의 "찾지 않고 이름을 댔다"와 같은 우주). 없는 부품을 가리키는 판정은
   보고서가 없는 것을 고치라고 적는다. 대본 경로(`check_discovery=False`)는 사람이 이름을 알고 적은 것이라
   안 본다 — 태스크 검사와 같은 스위치다.

**강등**(두 번째도 실패): 없는 인용을 **걷어내고** 확신을 `low`로, caveat에 문제 목록. 근거가 전부 사라진
다리는 뺀다 — 최상위가 그러면 `inconclusive`가 된다. `_accept_hypotheses`가 근거를 잃은 supported를 open으로
되돌리는 것과 같은 규칙이다. 참조 템플릿은 확신만 낮추고 환각 id를 그대로 뒀는데, 그러면 State에 "실제로
없는 것"이 남는다(규율 3의 "State에 올라가는 것은 실제로 일어난 일").

### 인과 사슬의 형태는 코드가 정한다 (`sanitize_verdict`)

후보 상한 3·중복·빈 부품, relation 300자, 최상위·기여 요인의 confidence는 None(최상위의 신뢰도는
`Verdict.confidence` 하나다). **거부가 아니라 소독**이다 — validator로 거부하면 후보 하나가 중복됐다고 판정
전체가 degraded로 떨어진다. 버린 후보는 caveat에 남긴다.

## 배선

| 무엇 | 어디 |
|---|---|
| `Verdict`·`CauseLink`·`VerdictType`(7)·`Confidence` | `src/domain/case.py` |
| State: `verdict`·`verify_problems`·`verify_attempts` | `src/application/state.py` |
| `conclude`·`verify` 노드, `sanitize_verdict`·`verify_verdict`·`demote_verdict`, 라우터 | `src/application/nodes.py` |
| 그래프: frame/integrate → conclude → verify → (conclude \| END) | `src/application/graph.py` |
| 리드의 판정 턴(`ConcludeReply` — degraded 없음), `make_lead`가 **셋**을 돌려준다 | `src/application/lead.py` |
| 판정 턴의 재료(`conclude_fields` — `ended`·`rewrite`·`components`·`example`) | `src/application/briefing.py` |
| 프롬프트 | `config/prompts/investigate-conclude.md`(`investigation.conclude_prompt`) |
| 대본의 `verdict`, 없으면 `note`(LLM 오류가 아니다) | `src/application/dryrun.py`, `examples/case-ladder.json` |
| 출력·진단(`verdict_lines`·`verdict_summary`)·트레이스 요약의 `판정 :` 줄 | `src/__main__.py`, `diagnose.py`, `trace_digest.py` |

판정 프롬프트는 `{actions}`가 없다 — 판정 턴에는 부를 읽기가 없고, 요구하면 운영이 빈 목록을 넣어 통과시킨다.
대신 `{evidence}`가 필수다(`briefing.CONCLUDE_REQUIRED`). `component` 후보 줄은 토폴로지에서 **생성**한다
(decisions ⑮ — 손으로 적으면 안 된다). 예시의 `verdict_type` 자리는 값이 아니라 `<… 중 하나>`다 — 값을 보여
주면 베끼고(10b가 `conclude`로 겪은 것), 그대로 두면 검증이 거부해 수리 재시도가 "그중 하나"를 전한다.

## 테스트

- `tests/domain/test_verdict_model.py` — validator·StrictModel·두 어휘의 차이.
- `tests/application/test_verdict.py` — degraded 넷, 소독, verify 규칙 셋, component 우주, 되묻기→강등, 라우터,
  그래프 경로 넷(판정까지·frame 사망·재작성 뒤 통과·상한).
- `test_lead.py` — 판정 턴(프롬프트에 본 것만·접속 정보 없음·트레이스), degraded 거부, 프롬프트 없음, 재작성 블록,
  곁다리 키, `_load_lead_prompt(required=)`. CLI 셋에 판정 줄.
- `test_briefing.py`·`test_dryrun.py`·`test_diagnose.py`·`test_trace_digest.py`·`test_schema_app.py` 각각의 몫.
- RED 스윕 +35(310 → 345): 위 규칙 하나씩 지워 짝 테스트가 빨개지는지.

구현 전 RED: 63 failed + 수집 오류 2(새 이름 import). 구현 뒤 셋이 남았고 셋 다 테스트가 먼저 잡은 것이었다 —
`\w` 경계(한글), 되묻기가 판정 답을 먼저 먹는 대본 순서, "대본에 판정 없음"을 LLM 오류로 센 것.

## 실제 소비자로 확인한 것

- `case dryrun examples/case-ladder.json` — 판정 블록이 찍히고 `검증 통과`. 같은 대본에 없는 id(`t-9.e1`)·
  인용 없는 기여 요인을 심은 적대적 사본 — `검증 미통과 → 강등`, `근거 없는 다리 제외: 기여 요인 processor,
  최상위 sink`, 판정이 `inconclusive (low)`로 바뀌어 출력됐다(대본 경로는 되물어도 같은 답이라 두 번째에서 강등).
- 측정판(`tools/local_case.py`, sink-stopped, haiku 대역): 아래.

## 측정판 확인

`tools/local_case.py`(sink-stopped, 심볼 인덱스 켬), 리드 자리는 턴마다 새 haiku 대역(11b·11d와 같은 하네스), 한 판.

- 리드가 **r5에 스스로 `conclude`**를 냈다(11d 측정 8판은 r3~r6 conclude·상한이 섞였다 — 같은 모양).
- 판정 턴(`07-r5-conclude.md`, 프롬프트 11,707자): 대역이 `data_loss (high)`, 원인 `sink`, 인용 `t-11.e1`(하트비트
  멈춤)·`t-10.e1`(컨슈머 그룹 오프셋 1830 밀림), 권고 셋을 냈다. **verify 한 번에 통과** — 없는 id 0, component는
  토폴로지 이름, 잘린 증거 없음. 되묻기 없이 끝났고 `검증 통과`가 출력·`summary.md`·`case trace`(`판정 : data_loss
  high · 원인 sink(인용 2)`) 세 소비자에 다 보인다.
- 계약 위반은 integrate의 `찾지 않고 이름을 댔다`(컨슈머 그룹 1건)뿐 — 판정 턴은 0.
- 되묻기·강등 경로는 이 판에서는 안 밟혔다(대역이 바로 맞게 냈다). 그 경로는 적대적 대본(위)과 노드·그래프 테스트가
  본다. n=1, haiku 대역 — 상한이지 예측이 아니다(11a).

## 사내 실측(sevt, 10-07) — 리뷰 4번과 그 뒤

실제 대상 + 실제 LLM + 11e 그래프로 두 판. **둘 다 r1 integrate에서 LLM 시간 초과 → degraded**라 판정은 비교하지
못했다. 사내 AI가 트레이스를 읽고 진단한 열 가지를 코드로 대조한 결과(사실은 코드에서, 판단은 사람이):

| # | 진단 | 코드 대조 | 처리 |
|---|---|---|---|
| 1 | 60초 × SDK 재시도 3 × 리드 재시도 2 = 한 호출 6분 | 기본 `timeout_s=60`·`max_retries=2`·`lead.RETRIES=1`, 트레이스에 걸린 초 없음 | **R1** |
| 2 | frame이 예시를 베낌, `code.trace`를 안 씀 | frame 예시는 접수 프로브 읽기 + 탐색 읽기(설계), `code.trace`는 integrate 예시의 칸 — 거기까지 못 갔다 | 1의 결과. R1 뒤 재측정 |
| 3 | `code.trace`가 `POST /path` 거부 | 문자열 그대로 노드 id | **R1** |
| 4 | `code.grep`이 README만 400줄 | 트리 순서로 자른다 | R2 — 코드 줄 먼저, 문서 줄 뒤 |
| 5 | `code.config` 통째 덤프 | 병합 전체를 돌려준다 | R2 — `key` 인자·키 지도 |
| 6 | `rest.query` 첫 항목에서 잘림 | 목록 응답을 들여쓴 JSON으로 | R2 — 항목당 한 줄, 대상 단어 든 항목 먼저 |
| 7 | `<데이터 흐름>` 대상 키 탈락·접수 끝점 줄 소실 | `_MAX_NAMES=8`, `budget=800`, 접수 끝점은 씨앗일 뿐 | R2 — 접수 끝점 고정, 증상 단어 겹치는 이름 먼저 |
| 8 | 그래프 방향(kafka 명령 target_resource가 reads)·동적 키 과대 귀속 | 동사는 옆 줄 어휘, 동적 키는 템플릿 매칭 | R3 — 사내 코드 줄 모양 두 개 받은 뒤 |
| 9 | degraded에 `검증 통과` | `verify_note`가 되묻기 0회를 통과로 | **R1** |
| 10 | NO_PROXY 밖이면 `RemoteProtocolError`만 | REST 프로버가 예외를 문자열로만 | **R1** |

### R1 (10-07) ✅ — 재측정을 막는 넷

- 기본값 `timeout_s` 60 → **300**, `max_retries` 2 → **0**(리드가 전송 오류를 한 번 되묻으니 SDK 재시도는 중복). 리드는
  **시간 초과면 되묻지 않는다**(`_is_timeout` — `APITimeoutError`·`ReadTimeout`·`TimeoutError`가 다 이름에 담는다) — 같은
  상한을 또 기다릴 이유가 없다. `llm_errors` 사유에 `시간 초과 (N초)`가 남고 "N회 시도 실패"는 실제 횟수다.
- 호출마다 걸린 초가 트레이스로 간다: `ask_json`의 `on_exchange`에 여섯째 인자 `latency_s`, 트레이스 파일 머리에
  `응답: N초`, `case trace` 머리줄에 `· 응답 N초`(옛 파일은 그대로 읽힌다).
- `flow.endpoint_path`: `POST /path`·`get /path`의 메서드 접두를 뗀다 — `code.trace`(리드)와 `code trace`(CLI) 둘 다.
- degraded 판정은 `검증 해당 없음`(코드가 찍고 verify를 안 거친다).
- REST 프로버: 전송 계층 오류에 프록시 env가 있고 호스트가 NO_PROXY 밖이면 `프록시 경유 의심: … NO_PROXY에 <host>를
  넣어라`를 덧붙인다(`urllib`의 bypass 규칙 그대로). doctor·patrol·조사가 같은 문자열을 본다.
- 테스트 먼저(RED 8 → GREEN): `test_schema_llm` 1, `test_lead` 2, `test_cli` 1(트레이서), `test_trace_digest` 1,
  `test_deployed_code` 1(기존 확장), `test_verdict` 1, `test_rest_prober` 2. 스윕 +11.
- 사내 확인: `app.json`의 `llm.timeout_s`·`max_retries`가 **명시돼 있으면 그 값이 이긴다** — 60이면 300, 재시도는 0으로
  맞춘 뒤 같은 판을 한 번 더([review-12a-4.md](review-12a-4.md) 그대로). 통과 기준: ④의 `끝난 이유`가 `llm_error`가
  아니고 트레이스 머리의 `응답 N초`가 보인다.

### 두 번째 실측(sevt, 10-07)과 R2 계획

R1 뒤 두 판: c-1 3라운드 6분 20초, c-2 6라운드 18분 51초, 둘 다 degraded. 직접 원인은 **게이트웨이가 ~180초에 끊는
것**(`500 Send timeout`·upstream reset) — integrate 프롬프트가 라운드마다 5K → 26K로 커졌고 생각하는 모델의 한 답이
180초를 넘었다. `timeout_s=300`은 의미가 없었다. 실제 원인은 사람이 찾았다(c-1: 해당 요약 파이프라인이 config에서
꺼져 있어 요약 키가 안 만들어짐 → `config_error`, 원인 배치; c-2: 원천 키의 두 컬럼이 전행 비어 요약 필터를 거치면
0건 → 상류). 리드가 놓친 이유: 접수 증거가 첫 행에서 잘려 대상 행을 못 봤고, 예시 액션을 그대로 따랐고, 읽는 쪽만
보고 쓰는 쪽을 안 봤고, `code.flow/uses/callers`를 0회 썼고, r2에 쥔 "키가 없다" 증거의 차이를 계산하지 않았다.

사내 Claude와 만든 수정 지시 열 묶음을 리뷰해 순서를 정했다(대화 기록). 요지: 강한 모델이 스스로 하는 일(중복 차단·
열린 질문·정체 감지·도구 경계 요약·예산)을 **코드가 먼저** 하고, 벽의 정체(유휴 상한인가)는 스트리밍으로 먼저 잰다.

- **R2-1 LLM 층 ✅(10-07)** — 아래.
- R2-2a 엔진 P0: llm_error여도 증거가 있으면 짧은 conclude 1회, degraded 서술에 라운드·읽기·증거 수, 미실행 태스크
  보고, 중복 질의 거부 사유에 기존 증거 id, 열린 질문 블록.
- R2-2b 증거 모양: 접수 증거는 identity 행만, 선언됐는데 없는 키, `code.read` 범위·`redis.get` 경로·`mongo.find` 좁히기
  안내, 예시 자리표시자, grep 코드 줄 먼저, `code.config key`, `rest.query` 목록 한 줄, `<데이터 흐름>` 접수 끝점 고정.
- R2-2c 운영·구조: Windows 종료 트레이스백, README NO_PROXY, system/user 메시지 분리.
- 그다음 사내 재측정 → R3(결정적 triage) → R4(ReAct 루프·도구 경계 요약).

### R2-1 (10-07) ✅ — 역할별 LLM·토큰 상한·스트리밍

- `app.json`: `llm`은 기본, `llm_roles: {lead, conclude, report}`에 역할마다 **덮어쓸 것만**(부분, 중첩도 부분 —
  `headers`·`tls`). `AppConfig.llm_for(role)`이 병합해 다시 검증한 설정을 주고, 덮어쓰기가 없으면 기본 객체 그대로(`is`)
  라 호출부가 어댑터를 두 벌 만들지 않는다. 역할의 모르는 키·역할 이름은 config 로드에서 막힌다(decisions ⑳).
- `LlmConfig.max_tokens`(chat_model은 langchain이 `max_completion_tokens`로, http는 `max_tokens`로 보낸다)와
  `stream`(chat_model만 — `astream`으로 조각을 모아 같은 `LlmReply`, `first_token_s` 기록). `describe()`가 실효
  `상한 Ns · 재시도 N · 토큰 N · 스트리밍`을 찍는다(7-4).
- `make_lead(..., conclude_llm=)`: 판정 턴만 다른 LLM. `case investigate`가 `lead`·`conclude` 역할로 둘을 만들고 출력에
  `판정: <describe>`를 남긴다. 보고서 서술은 `report`. `llm describe`는 기본과 **다른 역할만** 더 찍고, `llm ask/check
  --role`.
- 테스트 먼저(RED 8 → GREEN): `test_schema_app` 2, `test_schema_llm` 1, `test_llm_adapters` 2(가짜 게이트웨이에 SSE 추가),
  `test_lead` 2(판정 LLM 분리, CLI 배선 — 대본을 어댑터마다 따로 줘 판정이 첫째로 가면 소진된다), `test_cli` 1. 스윕 +11.
- 사내 확인: `llm_roles.lead`에 빠른 모델(+`max_tokens` 400), `conclude`에 생각하는 모델, 기본에 `stream: true`로 같은
  판을 한 번 더. 받을 것은 브리프의 일곱 줄 + 트레이스 머리의 `응답 N초`·첫 조각 초.

### R2-2a (10-07) ✅ — 엔진 P0

- **llm_error 뒤 판정 한 번**(1-3): `stopped_by == llm_error`여도 `state.evidence`가 있으면 `deps.conclude`를 한 번 묻는다
  — 액션 턴이 죽었다고 판정 턴까지 죽은 것은 아니다(R2-1로 다른 모델일 수 있다). 그것도 실패하면 degraded. 증거가
  0건이면 전처럼 묻지 않는다. 판정 프롬프트는 평소와 같다(예산 절반으로 줄이는 것은 R4-1의 프롬프트 상한에서).
- **degraded 서술은 사실로**(1-4): `nodes.stopped_summary` — `조사 중단 — <이유>. N라운드 · 읽기 M회(성공 K) · 증거 E건 ·
  가설 h-1[open] …`. "조사가 돌지 않았다"는 사내 실측에서 거짓이었다.
- **미실행 태스크**(7-1): `diagnose`가 끝날 때 `pending`인 태스크를 `미실행 N개 — 끝날 때까지 안 돌았다(우선순위에 밀림): …`
  로 센다.
- **중복 질의 거부 사유에 기존 증거 id**(C): `_accept_tasks(evidence_of=)` — `이미 한 읽기를 또 냈다 … — 그 결과는 t-1.e1`.
  거부만 하면 리드는 "왜"를 모른 채 또 낸다(사내 실측에서 세 번).
- **`<열린 질문>` 블록**(D): `briefing.open_questions_block` — 잘린 증거(좁혀 다시 읽어라), 실패한 읽기(사유 그대로 —
  프록시 의심 안내가 거기 있다), 거부된 중복(결과는 이미 증거에 있다). integrate·conclude 프롬프트에 `{open}` 자리.
  R2-2b가 "선언됐는데 없는 키"를 더한다.
- 테스트 먼저(RED 6 → GREEN): `test_verdict` 2, `test_diagnose` 1, `test_nodes` 1, `test_briefing` 2(자리와 재료가 짝인지까지).
  기존 `test_조사가_안_돌았으면…`은 새 서술에 맞췄다. 스윕 +10, 옛 conclude 분기의 케이스 3건 재지정.

### R2-2b-1 (10-07) ✅ — 도구: 잘라 보지 말고 골라서 전부

사내 실측의 넷(라우터 파일이 400줄에서 잘려 핸들러를 못 봄 · 요약 키 값이 첫 항목에서 잘림 · config 통째 덤프가 첫 키에서
잘림 · 끝점 path grep이 README만 걸림)은 전부 같은 모양이다 — **큰 것을 잘라 보여 주니 리드가 조각을 전부로 알거나 같은
읽기를 또 냈다.** 고치는 방향도 하나다: 리드가 **좁혀 낼 수 있는 인자**를 주고, 좁힌 결과는 자르지 않는다.

- **`redis.get(key, path?)`**(3-3): `domain/jsonpath.select` — `record[0].data`처럼 점과 `[n]`. string 값은 JSON으로 풀고,
  hash·list는 그 구조대로. 실패하면 **있는 키·목록 길이**를 적는다 — "없다"만 돌려주면 리드는 경로를 지어내 또 낸다.
  실제 리더와 스텁이 같은 계약(자리 없음 error, 키 없음 None — 전처럼).
- **`code.read(service, path, offset?, limit?)`**(3-2): 범위를 주면 통째로 받아 그 줄들을 자르지 않는다. source에
  `L120-L220 / 전체 410줄`. `offset`만이면 기본 400줄이고 봉투가 더 있다고 말한다. `offset`은 `code.grep`이 준 줄 번호에서.
- **`code.config(service, key?)`**(5): `key`면 그 자리 통째. 없이 부르고 합친 설정이 2400자(증거 한 건의 기본 예산)를 넘으면
  **키 지도**(`경로(두 단계) → 무엇이 있나`)만 주고 `complete=False`에 "key=로 읽어라". `rules.r0…r299` 같은 큰 부채꼴은
  안 내려간다 — 지도가 덤프만큼 커지면 지도가 아니다.
- **`code.grep` 코드 줄 먼저**(4): 리더에서 4000줄로 받아 코드 줄을 앞에, 문서(`.md/.rst/.txt/.adoc`) 줄은 구분 줄 밑에
  뒤로 보낸 뒤 400줄에서 자른다. 리더가 먼저 자르면 트리 순서상 앞서는 README가 전부를 먹고 config 줄은 영영 안 온다.
- **좁힌 읽기는 증거 예산에서 안 잘린다**: `actions.narrowed` — 그 action의 **선택** 인자 중 `path`·`key`·`offset`이 왔을 때.
  실행기는 그 결과를 증거 한 건 예산(`evidence_chars`)이 아니라 전체 예산(`evidence_total_chars`)까지 싣는다(`narrowed_chars=`).
  `redis.get`의 `key`는 키 이름이지 좁히는 자리가 아니라 안 센다 — 처음엔 이름만 보고 셌고 테스트가 잡았다.
- **integrate 규칙 한 줄**(3-4) "큰 것은 잘라 보지 말고 골라서 전부 봐라"와 **예시 읽기 하나**(2-4): 사내 실측에서 리드는
  예시의 action을 그대로 베꼈다. 한 칸뿐이라 순서가 곧 선택이다 — 안 써 본 action 먼저(컨슈머 lag가 보이게), 좁혀 다시 낼
  수 있는 `mongo.find{filter}`는 그 뒤.
- 테스트 먼저(RED 8 → GREEN). 스윕 +19(438) — 전부 RED 확인.

### R2-2b-2 (10-07) ✅ — 증거·브리핑: 대상 행 먼저, 코드가 쥐는 사실

- **대상 행 먼저, 항목당 한 줄**(1-5/6): 문서 목록은 압축 JSON 한 줄씩이고, 케이스 `target`(`L1/Alarm` — 순찰 판정이 식별 값을
  `/`로 이은 것)의 값이 전부 든 행은 **앞에 통째로**(`[n]`은 원래 자리, 머리줄에 `대상 행 N건 먼저`). `rest.query`의
  `{request, status, response}`에서 `response`가 문서 목록이면 한 줄로 눕히지 않고 같은 모양으로 편다 — 사내 실측에서
  19개 항목이 첫 항목에서 잘려 리드가 대상 행을 못 봤다.
- **선언됐는데 없는 키**(5-4): 발견 읽기(`redis.scan`·`mongo.list_collections`·`kafka.list_topics`)의 이름을
  `TaskOutcome.found`에 구조로 남기고, `execute`가 `EngineDeps.declared`와 대조해 **State `facts`**에 적는다
  (`application/facts.py`). 선언은 흐름 그래프에서 — 접수 끝점이 읽는 키 템플릿(`flow.declared_keys`), 추적이 없으면 config의
  전부. 잘린 scan으로는 말하지 않고, `hb:*`는 `alarm:stats:{line}`에 대해 아무 말도 못 한다(패턴의 글자 접두와 템플릿의 `{`
  앞부분이 겹칠 때만). `<열린 질문>` 맨 위에 실리고(같은 이름은 한 줄) 태스크 요약 뒤에도 붙는다. c-1에서 r2의 리드가
  알아낸 "요약 키가 없다"를 r3에서 잊은 자리다 — 이제 하네스가 쥔다.
- **흐름 블록**(7): 접수 끝점 줄은 맨 앞에 예산 밖으로(`find_seeds`는 서비스를 먼저 두므로 작은 예산에서 끝점 줄이 먼저
  떨어졌다), 관계당 여덟 이름은 증상·target 단어가 든 것 먼저(`briefing.case_words` → `flow_text(prefer=)`).
- **측정판**: 변형 `cache-missing`(요약 키가 아예 없음), 배지 응답은 사내 모양의 행 목록(대상 행은 18개 중 16번째).
  실제 소비자로 확인 — 파일 턴 리드로 r1에 `rest.query`+`redis.scan alarm:*`+`redis.scan *`를 내니 r1 integrate 프롬프트의
  증거에 `[16] {"group":"L1","title":"Alarm",…}`가 `response:` 바로 아래 첫 줄로, `<열린 질문>`에 `선언됐는데 없는 키 1개
  (scan alarm:*, t-2): alarm:stats:{line}`가 실렸다. 프롬프트 크기 frame 3.4K · integrate 7.2K · conclude 5.6K.
- 테스트 먼저(RED 10 → GREEN): `test_runner_probe` 3, `test_graph` 2, `test_briefing` 3, `test_flow` 3, `test_local_case` 1.
  기존 둘은 압축 JSON 따옴표에 맞췄고 측정판 테스트 넷은 행 목록 접근으로. 스윕 +17(455). `__main__`의 `declared` 배선은
  단위 테스트가 없다 — 측정판 실행이 그 배선을 통째로 지난다.

### R2-2c (10-07) ✅ — 운영: 닫기와 종료 소음, NO_PROXY

- **LLM 어댑터를 닫는다**(7-2): `LlmPort.close()`(기본은 할 일 없음 — 포트 표면 테스트는 수명주기 메서드로 허용),
  `ChatModelAdapter`는 자기가 만든 httpx 풀 둘을 들고 있다가 닫는다. `case investigate`는 리드·판정 어댑터 둘 다(같은 객체면
  한 번), `llm ask/check`와 리포트 서술도 끝나면 닫는다. 사내 Windows의 `ConnectionResetError(10054)` 트레이스백은 안 닫은
  풀을 proactor가 종료 중 치우며 낸 것이다 — 원인부터.
- **종료 소음 거름망**: 모든 명령이 `_run`을 지난다(`asyncio.run`은 한 곳 — 테스트가 센다). 루프 예외 처리기는 **transport
  층**의 `ConnectionResetError`·`Event loop is closed`만 거르고 태스크의 예외와 다른 예외는 기본 처리기로 — 거름망이 진짜
  오류를 삼키면 조사가 왜 죽었는지 아무도 모른다. Windows에서는 `sys.unraisablehook`도 proactor transport의 `__del__`만.
  여기서는 재현이 안 되므로 합성 context로 단위 검증했다 — 사내 재측정에서 "종료 때 트레이스백 유무"를 받는다.
- **README "프록시와 NO_PROXY"**(7-3): 왜 대상 REST·LLM 게이트웨이 호스트를 넣는지, "프록시 경유 의심" 줄이 코드가 env를
  보고 붙이는 것임을, `trust_env_proxy`의 자리.
- **H(system/user 분리)는 미뤘다** — 재측정이 R2-1·R2-2의 효과를 재는 자리라 프롬프트 구조를 같이 바꾸면 효과가 섞인다.
  R4-1과 함께([plan-12a-r2-r4.md](plan-12a-r2-r4.md)).
- 테스트 먼저(RED 5 → GREEN): `test_llm_adapters` 1, `test_cli` 4, 역할 배선 CLI 테스트에 `close` 횟수. 스윕 +5(460).

### 재측정(sevt, 10-08)과 R2-3

역할 지정(lead 빠른 모델 · conclude 생각 모델 · `stream`)으로 리드 턴 4~14초, 판정 턴은 226초가 걸려도 성공 — **180초 벽은 유휴
끊김이었고 stream이 풀었다.** 판정이 나오기 시작했고(1-3), 종료 트레이스백 없음(R2-2c), 대상 행 먼저(1-5) 확인. 새 문제 둘:
빠른 모델의 JSON 문법 오류(태스크 `goal`의 여는 따옴표 누락, 4번 중 1번 이상)와 분당 할당량 429(모델을 가리지 않고 공유).
**지난 리뷰의 c-1 원인("요약 파이프라인 use:false")은 오판이었다** — 이름이 비슷한 다른 배지였고, 리드 둘 다 같은 오판을 했고
verify가 통과시켰다. 실제 c-1: 요약 키 data 0건 ← 도메인 키 0건 ← 입력 5개 중 원천 키 하나 부재(TTL -2). c-2: 원천 키 554행
전원 문제 컬럼 둘이 `-`. 항목과 순서는 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R2-3·R3.

#### R2-3 ① (10-08) ✅ — 회귀 둘과 kafka tail

- **`llm check`**(2-5): 질문마다 `_close_llms`를 불러(R2-2c) 둘째 질문부터 닫힌 클라이언트로 나갔다 — 모든 모델이 고장난
  것처럼 보였다. 질문 셋을 한 루프에서 묻고 끝에서 한 번만 닫는다. CLI 테스트가 `asked == 3 · closed == 1`을 본다.
- **stderr 머리줄**(2-6): `diagnose.llm_error_line` — `⚠ LLM 오류 N건 — 조사 중단(llm_error) · 판정 <종류>` 또는
  `리드가 계약을 어겼다(조사는 끝까지 돌았다)`. "이 조사는 안 돌았다"는 llm_error 뒤에도 판정을 묻는 지금 거짓이었다.
- **`kafka tail`**(지시 5): `getmany`를 한 번만 불러 첫 배치(2건)만 받았다 — aiokafka는 레코드가 조금이라도 오면 바로 돌아온다.
  끝에서 뒤로 간 자리부터 받을 수 있는 수(`wanted`)를 채우거나, 더 안 오거나, 15초가 다할 때까지 돈다. 모자라면 봉투가
  "N초 안에 M건만"이라 말한다. 가짜 `aiokafka`로 단위 검증(`test_kafka_inspector.py` 새 파일 — 실물은 live).
- 테스트 먼저(RED 4 → GREEN). 스윕 +3(463).

#### R2-3 ② (10-08) ✅ — 429는 기다렸다 한 번 더, 호출 간격은 게이트웨이가 쥔다

- **`llm_pacing.py`**(2-2): 429 본문의 `nextAccessTime`(ISO·naive는 now의 시간대·epoch 초·밀리초)까지 기다렸다 **한 번만**
  다시 묻고 실패로 안 센다. 없으면 `Retry-After`, 그것도 없으면 60초 — 전부 `llm.rate_wait_max_s`(기본 120) 안. 두 번째도
  429면 오류(더 안 기다림). 할당량은 모델을 가리지 않으므로 `llm.min_interval_s`는 **base_url 단위 `Pacer`**가 지킨다 — 리드와
  판정 어댑터가 하나를 나눠 쓴다(둘째 어댑터의 첫 호출도 간격을 기다린다). 어댑터 둘이 같은 `ask → _once` 모양.
- **`LlmReply.waited_s`·`rate_limited`** → `ask_json` → 트레이스 훅 일곱째 인자 → 파일 머리 `대기: N초(429)` → 요약 머리줄
  `· 대기 N초`와 끝줄 `429 대기: 합계 N초 · 호출 M회`(브리프의 새 보고 항목). 안 기다렸으면 안 적는다.
- 가짜 게이트웨이에 429 본문 큐(`recorder.rate_limit`)와 `Retry-After`. 테스트 먼저(RED 9 → GREEN): pacing 2, 어댑터 4×2,
  schema 1, tracer 1, digest 1. 스윕 +13(476).

#### R2-3 ③ (10-08) ✅ — 답 스키마를 서버가 강제한다

- **`LlmPort.ask(prompt, *, schema=None)`**(2-1): `ask_json`이 답 모델의 JSON 스키마(`lead.response_schema`)를 넘기고 어댑터
  둘이 OpenAI 규약 `response_format`으로 보낸다(`llm_format`). **`strict`는 스키마가 닫힐 때만**(`domain/llm_schema.is_closed`):
  액션 턴은 태스크 `params`·`filter`가 자유형이라 닫을 수 없어 `strict: false`(문법과 윗단 모양만 강제 — 깨진 것은 따옴표였다),
  판정 턴은 pydantic 스키마를 `strictify`(전부 required·`additionalProperties: false`·default 제거, Optional은 null)해 `strict: true`.
  지시의 "strict: true"를 그대로는 못 하는 이유가 이것이다.
- `llm.response_format: json_schema(기본) | json_object | none` — 게이트웨이가 `json_schema`를 거부하는 배치는 `json_object`.
  자유 질문(`llm ask`)에는 안 보낸다. chat_model은 호출 kwargs로 넘긴다(langchain-openai가 요청 본문에 합친다 — 모델 객체에
  박으면 자유 질문까지 JSON을 강요한다). 스트리밍에서도 나간다(가짜 게이트웨이로 확인).
- 가짜 어댑터 넷이 `schema=`를 받고(`ScriptedAdapter.schemas`에 기록), 테스트의 지역 가짜들은 `**kw`로.
- 테스트: 스키마 닫힘 2, 어댑터 2(×2), 리드 2, 설정 1. 스윕 +10(486).

#### R2-3 ④ (10-08) ✅ — stream 기본 켬, 역할 설정 확정

- `llm.stream`은 `None`이면 chat_model 켬·http 끔(명시가 이김, http에 켜 달라면 전처럼 거부). 재측정에서 판정 턴 226초도
  stream이면 살았다 — 180초 벽은 유휴 끊김이었다. 가짜 게이트웨이의 마지막 조각에 `finish_reason: "stop"` — langchain-openai는
  그 조각에서만 `model`을 올리므로 없으면 스트리밍 답의 모델 확인이 죽는다(테스트가 잡았다).
- 역할 설정은 브리프에 JSON 그대로(lead `max_tokens 1500`, conclude `timeout_s 600`). 리포의 `config/app.json`에는 안 넣는다 —
  CLI 테스트가 그 파일을 복사해 쓴다(넣었더니 둘이 깨졌다). README에 사내 실측으로 정해진 `llm` 설정 요약. 스윕 +1(487).
- **작업 방식**: 이 스텝부터 전체 스윕과 기계적 커밋·푸시는 haiku 서브에이전트가 `sweep_commit.sh`로 돈다.

#### R2-3 ⑤ (10-08) ✅ — 프롬프트 상한

- `investigation.integrate_prompt_chars 8000`·`conclude_prompt_chars 10000`(2-4): `lead.fit_prompt`가 상한을 넘으면 넘친 만큼
  증거 예산을 줄여 다시 만든다(오래된 증거부터 `id | 질의 | 한 줄`로 접히고 최신은 통째로 — `evidence_block`의 규칙 그대로),
  바닥(1500 — 최신 한 건은 통째로)까지 접어도 넘으면 끝난 태스크 줄을 접는다(`tasks_block(fold=True)`: id·상태·goal 앞머리,
  실패한 것의 질의는 남긴다). 그래도 넘으면 그대로 보낸다(자르는 것보다 낫고 크기는 트레이스 머리에 남는다). frame은 상한 없음.
  좁혀 읽은 증거도 같은 규칙이다. 측정판 r2 integrate는 7.2K라 안 접힌다 — 사내 22.8K가 접힐 자리다. 스윕 +5(492).

#### R2-3 ⑥ (10-08) ✅ — verify의 component는 서비스만, 규칙 두 줄

- **component는 토폴로지 서비스 이름만**(3-3(a)): c-2에서 원인 칸에 Redis 키 이름이 들어갔는데 "증거에 나온 이름"이라 통과했다.
  `_component_problem` — 토폴로지를 아는 조사(`components`가 비어 있지 않음)에서는 서비스만, 사유에 되는 이름을 같이 적는다.
  `external` 판정만 예외(바깥 시스템은 토폴로지에 없다 — 증거에 나온 이름이면 된다). 토폴로지가 없는 조사는 옛 규칙. (b)(c)는
  입구 매핑(R3)이 있어야 한다.
- integrate 규칙 두 줄: "값이 비었으면 다음 홉은 그 키를 쓰는 쪽(`code.uses`)과 그 파이프라인의 입력 키"(3-5), "인자는 그
  읽기의 것만 — 다른 읽기의 인자를 옮겨 붙이면 버려진다"(3-4의 싼 절반). 예시의 자유 칸을 자리표시자로 바꾸는 나머지 절반은
  R3-0으로 — 입구 매핑이 결정적 읽기를 frame 앞으로 옮기면 frame 예시 자체가 줄어서 그때 한 번에 바꾼다.
- 스윕 +4(496). **R2-3 끝 — 사내 측정 #3**([review-12a-4.md](review-12a-4.md) "R2-3 뒤 측정 #3에서 더 볼 것").

### 측정 #3(sevt, 10-08)과 R2-4

판정 턴(생각 모델)이 `json_schema`를 걸면 4/4 JSON이 깨졌다 — 같은 프롬프트를 스키마 없이 보내면 121초에 정상이었다. 리드 턴(빠른
모델)은 JSON 실패 0. 429는 매번 정확히 60.0초(기본값) — nextAccessTime이 `2026-Oct-08 02:09:00+0000 UTC`라 못 읽었다. integrate
고정부가 7.1~7.9K라 증거가 1.6~4.5K로 깎였다. 10054 트레이스백 재발, kafka tail은 파티션 1개에 0건/168건. 항목·순서는
[plan-12a-r2-r4.md](plan-12a-r2-r4.md) R2-4.

#### R2-4 ① (10-09) ✅ — 10054는 콜백 실패로 온다

R2-2c의 거름망은 context에 `transport`·`protocol` 키가 있을 때만 걸렀다. 그런데 proactor가 끊긴 소켓을 치우는
`_call_connection_lost`가 실패하면 asyncio `Handle._run`이 `message`·`exception`·`handle`만 실어 보낸다 — `transport` 키가 없다
(CPython 소스로 확인). 그래서 그대로 찍혔다. 콜백의 qualname이 `_ProactorBasePipeTransport._call_connection_lost`이고 예외가
연결 리셋일 때만 거른다 — 다른 콜백의 같은 예외, 같은 콜백의 다른 예외는 기본 처리기로. 테스트는 실제 `asyncio.Handle`로 그
context를 만든다(Windows 재현은 여기서 안 된다 — 측정 #4에서 트레이스백 유무를 받는다). 스윕 +2(498).

#### R2-4 ② (10-09) ✅ — 429는 게이트웨이의 시각까지, 근거를 남긴다

- 사내 게이트웨이의 `nextAccessTime`은 429 본문 최상위에 `2026-Oct-08 02:09:00+0000 UTC` 모양이다(월 영문 약어, 오프셋 뒤 `UTC`).
  ISO로 못 읽어 매번 기본값 60초였다. `_gateway_form`이 월 약어를 **표로** 숫자로 바꾸고(`strptime("%b")`는 로캘을 따르고 사내
  Windows는 한국어다) 끝의 `UTC`/`GMT`를 뗀다. 오프셋 없이 `UTC`만 있으면 UTC로 본다(KST 시계로 테스트). 모르는 약어는 그대로
  둬서 파싱이 실패하게 한다 — 지어낸 달로 기다리지 않는다.
- openai SDK는 429 본문에서 `error` 안쪽만 예외에 남긴다(`body.get("error", body)`) — 시각이 `error`의 형제여도 찾게 응답 원문도
  같이 본다(chat_model). 사내 본문은 `error` 키가 없어 이번 원인은 아니었다.
- `quota_wait`가 `(초, 근거)` — `nextAccessTime`·`Retry-After`·`기본값`. `LlmReply.rate_source` → 트레이스 `대기: N초(429·근거)` →
  요약 끝줄 `· 근거 nextAccessTime 1 · 기본값 1`. 브리프에 측정 #4 항목과 `min_interval_s: 15`. 스윕 +7(505), 옮겨진 앵커 셋.

#### R2-4 ③ (10-09) ✅ — kafka tail은 빈 배치 한 번에 멈추지 않는다

사내 원천 토픽은 파티션 하나인데 `--limit 300`이 0건(8초)/168건(44초)였다. R2-3 ①의 루프는 빈 배치(1초 기다림) **한 번**에
멈췄고, 새 컨슈머의 첫 fetch는 1초를 넘기기 쉽다. 이제 받을 수 있는 것(`wanted` — 끝에서 뒤로 간 자리부터 끝 오프셋까지)을 다
받거나, 빈 배치가 **연속** 세 번이거나(받을 때마다 센 것을 지운다), 15초가 다할 때까지 돈다. 모자라면 봉투가 `빈 응답 3번 뒤
N건만(받을 수 있던 것 M건)`처럼 말한다. 168건은 그 토픽에 남아 있던 전부였을 수 있다(보존 기간) — 그때는 완전한 결과다. 44초는
루프 상한 밖이라 접속·메타데이터 시간이다(측정 #4에서 다시 본다). 가짜 aiokafka에 첫 응답 지연·끝없는 빈 응답·드문드문 빈 응답을
더했다. 스윕 +3(508).

#### R2-4 ④ (10-09) ✅ — 판정 턴은 스키마 없이, 깨진 답의 재시도도 스키마 없이

- 측정 #3: 판정 턴(생각 모델)에 `json_schema`를 걸면 4/4 깨졌다(`{verdict{"verdict_type":…` 모양, 237~285초). 같은 프롬프트를 스키마
  없이 보내면 121초에 정상. 리드 턴(빠른 모델)은 JSON 실패 0 — 스키마가 따옴표 누락을 막았다.
- **역할 기본값** `_ROLE_DEFAULTS = {"conclude": {"response_format": "none"}}` — 기본 `llm`과 역할 덮어쓰기 사이에 깔린다(덮어쓰기가
  이긴다). 역할별 설정은 원래 됐다(`llm_roles.conclude.response_format`) — 바뀐 것은 기본값이다. 결과가 기본과 같을 때만 같은 객체를
  돌려주므로, 이제 판정 어댑터는 따로 하나 생긴다(`llm describe`에 판정 줄이 늘 보인다). CLI 테스트 셋은 `build_llm` 자리에 대본을
  어댑터마다 새로 줬다 — 둘이 각자 처음부터 읽어 판정 턴이 액션 턴의 답을 받았다. 대본 하나를 나눠 쓰게(`_one_script`) 고쳤다.
- **깨진 답의 재시도는 스키마를 뗀다**(모든 턴): 스키마를 건 답이 파싱에 실패했다면 모델이 그 강제에 약한 것이고, 같은 스키마로
  다시 물으면 같은 모양으로 또 깨진다(4분짜리 턴을 두 번). 호출 자체가 실패한 재시도는 스키마를 그대로 둔다.
- 테스트 먼저(RED 3 → GREEN). 스윕 +5(513), 옮겨진 앵커 둘.

**핫픽스(10-09, `b4e4c37`)**: 사내 `app.json`에 `llm_roles`(report·lead 339, conclude 581)가 들어가자 `test_lead.py`의 CLI 테스트 둘이
깨졌다 — 복사한 config 때문에 판정 어댑터가 따로 생기고, `build_llm` 자리의 대본이 어댑터마다 처음부터 읽혔다. 테스트 헬퍼가 복사한
`app.json`에서 `llm_roles`를 걷어낸다. 사내와 같은 역할 블록을 넣어 재현(RED 2) → 고친 뒤 통과. ④는 그 위로 올렸다(`a7093ac`).

#### R2-4 ⑤ (10-09) ✅ — 고정부를 줄이고, 증거는 4K 밑으로 깎지 않는다

측정 #3: integrate 10.4~14.5K 중 고정부만 7.1~7.9K, 8K 상한을 맞추려다 증거가 1.6~4.5K로 깎였다. 상한의 이유였던 지연은 빠른 모델이
13~17K를 4~14초에 처리해 약해졌다 — 증거를 굶기는 쪽이 더 큰 손해다.

- **서비스 설명은 첫 구절 40자**(`briefing._role_brief`): 읽기 목록의 `service 자리에 쓸 이름` 줄. 잘랐으면 `설명 전문은
  code.services`를 붙인다(안 적으면 리드는 잘린 것을 전부로 안다). 사내 고정부의 큰 몫이 긴 문단 열 개였다.
- **해당 없는 규칙 줄은 뺀다**(`lead._conditional`): 템플릿의 규칙 줄 머리에 `{?블록}` 표지 — 그 블록이 비었으면(`(없음)`·`(아직
  없다)`) 그 줄과 이어지는 들여쓴 줄까지 뺀다. 무엇을 뺄지는 템플릿(운영이 고치는 파일)이 정하고 코드는 블록이 비었는지만 본다.
  integrate는 잘린 증거·실패한 읽기·열린 질문 규칙(`{?open}`)과 버려진 태스크 규칙(`{?rejected}`), conclude는 앞의 둘.
- **끝점 줄도 흐름 예산에 센다**: R2-2b-2에서 예산 밖에 두었더니 흐름 블록이 그만큼 커졌다. 맨 앞에 늘 실리는 것은 그대로.
- **증거 바닥 4K**(`lead._EVIDENCE_FLOOR`): 상한보다 이긴다. 그래도 넘으면 끝난 태스크 줄을 접고, 그래도 넘으면 그대로 보낸다.
  예산이 원래 4K보다 작으면 그대로다(루프 조건이 이미 거짓 — 처음 넣은 `min`은 스윕이 초록으로 잡아 뺐다).
- **요약이 고정부를 쪼갠다**: `프롬프트 N자 = … + 읽기 목록 · 흐름 · 케이스 · 열린 질문 · 예시 · 나머지`(나머지는 템플릿 자체).
- 실제 소비자로: 측정판 `cache-missing` r1 integrate는 7,277자 = 증거 1,924 + 태스크 489 + 읽기 목록 928 + 흐름 833 + 케이스 227 +
  열린 질문 55 + 예시 742 + 나머지 1,982 — **고정부 약 4.0K**. 측정판의 서비스 설명은 원래 짧아 줄 것이 없고, 이 판은 열린 질문이
  있어 그 규칙은 남고 버려진 태스크 규칙만 빠졌다. 사내에서 줄어드는 몫(서비스 설명)은 측정 #4의 새 분해 줄로 본다.
- 테스트 먼저(RED 6 → GREEN). 흐름 테스트 둘은 "예산 밖"에서 "맨 앞, 예산에 센다"로. 스윕 +8(521), 옮겨진 앵커 넷.

#### R2-4 ⑥ (10-09) ✅ — 태스크 id 인용은 코드가 고치고, caveats는 문장으로

- **`nodes.resolve_task_citations`**(지시 7): 판정이 태스크 id(`t-8`)를 증거로 인용했고 그 태스크가 만든 증거가 **하나뿐**이면 그 증거
  id로 바꾸고 caveat에 `인용 정리: … t-8→t-8.e1`을 남긴다. 지금까지는 verify가 "없는 id"로 판정 턴을 다시 물었다 — 사내 판정 턴은
  한 번에 4분이다. 바꾼 id는 State에 실재하는 증거라 규율 3 안이다. 둘 이상이면 고르지 않는다(코드가 고르면 판정이 인용하지 않은
  것을 인용한 것이 된다) — 그대로 두고 verify가 전처럼 되묻는다. 판정이 나오는 두 길(평소·llm_error 뒤) 모두 `sanitize_verdict` 앞에서.
- **caveats는 문장으로**(지시 6): 판정 예시의 caveats 자리가 "증거 id를 적는다"였고, 사내에서 id 나열만 나왔다. "무엇이 잘리거나
  실패해서 무엇을 단정 못 하는가, 그 증거 id와 함께"로. verify의 검사(잘린 증거로 주장했으면 그 id가 caveat에 있어야 한다)는 그대로.
- 대안 component 칸의 키 이름(지시 6의 앞부분)은 `llm ask`로 손으로 보낸 답이라 verify를 안 거쳤다 — 엔진의 검사는 R2-3 ⑥부터
  대안까지 본다(사내 답 4).
- 테스트 먼저(RED 2 → GREEN). 스윕 +4(525), 옮겨진 앵커 하나. **R2-4 끝 — 측정 #4**([review-12a-4.md](review-12a-4.md) "R2-4 뒤
  측정 #4에서 더 볼 것").

### 측정 #4(sevt, 10-09)와 R2-5

R2-4가 겨눈 것은 다 들어왔다: 판정 턴 JSON 실패 0(30~76초 — 전엔 237~285초에 실패), 리드 JSON 실패 0, 두 케이스 3분 27초·4분 26초,
429는 c-2만 2회 합계 30초(근거 `nextAccessTime` — 시각을 읽었다), 10054 없음, 고정부 5.6~6.0K, kafka tail 300에 183/250/258건(15초
상한을 봉투가 말함; 명령당 29~55초 중 접속이 약 40초). 남은 것: c-1 r1에서 스트림이 조각 520개 뒤 멈춰 1라운드 판정(그래서 c-1의
어긋난 판정은 정확도의 재료가 못 된다), c-2 강등에 서비스 아닌 component가 남음, recompute 기대값이 첫 행, 흐름 블록 0.7K → 1.5K.
정확도(대상 행 → 키)는 R3. 항목·순서는 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R2-5.

#### R2-5 ① (10-09) ✅ — 멈춘 스트림: 받은 글을 남기고, 온전하면 쓰고, 아니면 한 번 다시

- 원인(코드로 확인): `StreamChunkTimeoutError`는 langchain-openai의 `stream_chunk_timeout`(기본 120초, 조각 사이 침묵 — 첫 조각 전도
  센다)이 낸다. 그 문구의 "timeout" 때문에 `lead._is_timeout`이 시간 초과로 분류해 재시도 없이 `llm_error`, 어댑터는 모은 조각을
  버려 트레이스엔 "(응답 없음)". 조각 520개는 리드 답 한 벌 크기라 **끝 표시만 빠진 답**이었을 가능성이 크다.
- (c) `LlmReply.partial_text` — 끊기기 전까지 받은 글(실패한 답에만; 성공한 답은 `text`). 트레이스 날것에 실린다.
- (a) `ask_json`: 받은 글이 있으면 시간 초과가 아니다. 답 모델로 검증되면 그대로 쓰고(`스트림: 끝 표시 없이 끊김 — 받은 글 N자로
  읽었다 · …`), 아니면 전송 실패처럼 같은 질문·같은 형식으로 한 번 더(`스트림: 답 도중 끊김 — …다시 묻는다`). JSON 객체는 닫는
  괄호까지 와야 읽히므로 잘린 답이 검증을 지날 수 없다. 조각 0개 멈춤은 전처럼 시간 초과. 오류 문구는 첫 문장만(라이브러리의 설정
  안내까지 400자 가까이라 손으로 옮기는 머리줄이 그것으로 찼다 — 첫 문장에 상한·모델·조각 수가 다 있다).
- (b) `llm.stream_idle_s` → `stream_chunk_timeout`(그 필드가 있는 langchain-openai일 때만 — 없으면 기본 상한 그대로). 코드 기본값은
  두지 않는다: 리드는 역할 설정(브리프 `llm_roles.lead.stream_idle_s: 30`), 판정의 생각 모델은 첫 조각까지 오래 걸릴 수 있어 기본.
- (d) `_run`이 그 WARNING 레코드(`source == "stream_chunk_timeout"`)만 거른다 — 같은 로거의 다른 경고는 그대로.
- P1 5(400 `filter server request failed` 뒤 재시도로 성공): 동작은 이미 그랬다(시간 초과 아닌 전송 실패는 2초 뒤 같은 질문으로
  한 번). 요약 끝에 `전송 실패: N회 — 사유`와 `스트림 끊김: N회 — 받은 글로 읽음 K · 다시 물음 M`을 더했다.
- 실제 소비자로: 진짜 HTTP 가짜 게이트웨이가 조각 둘을 보내고 끝 표시 없이 멈추게 해 `ChatModelAdapter`(유휴 0.3초) → `ask_json` →
  `_make_tracer` → `digest`를 이었다. 온전한 답은 요청 1번에 읽혔고, 깨진 답은 같은 메시지로 한 번 더 물어 성공했으며, 두 트레이스
  머리에 `스트림:` 줄과 받은 글이, 요약 끝에 `스트림 끊김: 2회 — 받은 글로 읽음 1 · 다시 물음 1`이 찍혔다. 거름망을 단 뒤 stderr의
  경고 줄이 사라진 것도 같은 판에서 봤다.
- 테스트 먼저(RED 8 → GREEN). 요약 테스트는 두 수가 같아(1·1) 둘을 뒤바꾼 변이가 초록이었다 — 2·1로. 스윕 +16(541), 옮겨진 앵커 하나.

#### R2-5 ② (10-09) ✅ — 강등은 검사와 같은 규칙으로 걷어낸다

- 원인(제 버그): R2-3 ⑥에서 verify에 규칙 3(component는 토폴로지 서비스)을 넣으면서 `demote_verdict`는 그대로 **인용만** 걸렀다.
  그래서 c-2의 `후보 external`(인용은 멀쩡)이 두 번 되물음 뒤 강등 출력에 그대로 남았다. 이제 verify가 쓴 그 검사(`component_problem`)를
  강등에 넘겨, 서비스 아닌 component의 다리도 뺀다. 최상위가 빠지면 `inconclusive`(근거 잃은 최상위와 같은 규칙), caveat에
  `서비스 아닌 component 제외: 후보 external, 기여 요인 …`.
- 판정 프롬프트 한 줄: 원인이 데이터(키·컬렉션·토픽)면 그 데이터를 **만드는** 서비스, 데이터 이름이나 판정 종류(`external` 등)는
  component가 아니고, 만드는 쪽이 목록 밖일 때만 `verdict_type: external`. c-2는 판정 종류 값을 component 칸에 넣었다 — 두 칸을
  헷갈린 것. 사내 서비스 이름 꼴(collector/processor)은 안 넣는다(⑮) — 목록은 `{components}`가 준다.
- 한계: 판정 모델에는 다리마다 종류가 없어 "최상위는 안, 후보 하나는 바깥"을 적을 수 없다 — 이번엔 걷어내고 caveat에 남긴다.
- 테스트 먼저(RED 2 → GREEN). 프롬프트 테스트는 "만드는" 한 단어만 봐서 같은 문단의 "만드는 쪽이…"로 초록이었다 — 구절로. 스윕 +4(545),
  옮겨진 앵커 하나(같은 줄을 지키던 새 케이스 하나는 겹쳐서 뺐다).

#### R2-5 ③ (10-09) ✅ — recompute 기대값은 대상 행

- 원인은 **우리 예시**였다: recompute 칸의 `expect.path`가 `"response.items[0].alarm 같은 모양"`이라 리드가 `[0]`(첫 행 — 다른 배지)을
  옮겼다. 그리고 하나 더 — 증거의 행 번호는 `[i + 1]`(1부터)인데 경로 문법(`redis.get`의 path·`expect.path`)은 0부터라, 리드가
  증거의 `[16]`을 그대로 옮겨도 옆 행이었다. R2-2b-2의 "그대로 옮겨 적을 수 있다"는 주석이 사실이 아니었다.
- 행 번호를 **0부터**(경로 문법과 같다). 증거 머리줄은 건수 대신 대상 행의 **경로**: `response: 18건 · 필드: … · 대상 행 response[15]
  먼저`(dict 안 목록이면 키를 붙인다). `runner_probe.target_rows`가 그 줄을 읽고(같은 모듈이 쓰고 읽는다), 브리핑이 케이스 블록에
  `대상 행: t-1.e1 response[15]`, recompute 예시에 `response[15].화면이 보여 준 그 숫자의 필드`를 싣는다. 모르면 `response[대상 행
  번호]` — 지어낸 번호를 보여 주지 않는다.
- 실행 전 검사(`runner_probe.target_row_problem`, 규율 3의 연장): `expect.path`가 문서 목록의 행을 지나면 그 행이 케이스 target 값을
  다 담는지 본다(증거에서 대상 행을 앞세운 것과 같은 기준). 아니면 `expect.path의 response[0]는 케이스 대상(L1/Alarm)의 행이 아니다 —
  대상 행은 response[15]. 그 경로로 다시 내라`로 거부 — 엉뚱한 "불일치"가 사실로 남지 않는다. 그 목록에 대상 값이 든 행이 없거나
  target이 없으면 가릴 수 없어 막지 않는다. 경로 걷기는 `domain/jsonpath.steps`(같은 문법).
- 실제 소비자로: 측정판 `cache-missing`(r25b3b, 그래프를 만든 뒤)에서 r1 integrate 프롬프트의 케이스 블록에 `대상 행: t-1.e1
  response[15]`, 증거에 `대상 행 response[15] 먼저`와 `[15] {"group":"L1","title":"Alarm",…}`, 예시의 recompute에 `"path":
  "response[15].화면이 보여 준 그 숫자의 필드"`가 실렸고, 일부러 낸 `response[0].alarm`은 r2 태스크 줄에 위 거부 사유로 남았다.
  (첫 판은 측정판이 대상 코드를 다시 만들어 그래프가 낡아 `code.trace`가 실패했다 — 케이스를 만든 뒤 그래프를 만든다.)
- 테스트 먼저(RED 5 → GREEN). 기존 둘은 0부터의 번호와 경로 머리줄로 고쳤다. 스윕 +7(552).

#### R2-5 ④ (10-09) ✅ — 흐름 블록의 고정 줄은 케이스 자신의 끝점만

- 재현 먼저(측정판 밖, 실제 `briefing.flow_block`): 끝점 넷(각자 읽는 컬렉션 10개)인 그래프에 접수 경로 `/summary/badge`, 증거로
  다른 끝점 셋이 든 grep 결과 하나. frame 917자 → integrate **1,457자**. 가설대로였다 — 끝점 줄은 예산 앞에 고정인데 씨앗을 증거
  본문에서도 찾아, 증거에 나온 다른 끝점 둘이 고정 줄이 됐고(줄당 ~450자) 고정 줄만으로 예산 800을 넘겨 **접수 끝점의 이웃(서빙
  서비스·읽는 자원)이 전부 밀려났다**(`… +31줄`). 하나 더: 끝점 씨앗은 자원 씨앗 셋 상한 안에서 이름순이라, 접수 끝점 이름이 뒤쪽이면
  증거의 끝점들에 밀려 씨앗에서 빠진다.
- `flow_block`이 케이스 자신의 끝점(증상·접수 경로에서 찾은 것)을 따로 구해 씨앗 맨 앞에 두고(상한과 무관) `flow_text(pin=)`으로
  그것만 고정한다. 다른 끝점 씨앗은 이웃을 펼치지 않고 **맨 뒤에** 예산 안에서. `pin`을 안 주면 전처럼 끝점 씨앗 전부가 고정.
- 같은 재현이 frame 917자 · integrate 917자 — 접수 끝점의 이웃이 남고 다른 끝점은 뒤에서 예산에 잘린다. 사내 방향("증거가 늘면 흐름은
  대상 관련 줄만")과 같다.
- 테스트 먼저(RED 2 → GREEN) — 브리핑 쪽은 접수 끝점 이름을 뒤쪽(`/summary/zeta`)에 둬 씨앗에서 빠지는 것까지 잡는다. 스윕 +4(556),
  옮겨진 앵커 하나. **R2-5 끝 — 측정 #5**([review-12a-4.md](review-12a-4.md) "R2-5 뒤 측정 #5에서 더 볼 것").

### 측정 #5(sevt, 10-13)와 R3

R2가 겨눈 운영 지표는 전부 목표 안이다 — 리드 턴 3.8~14.4초, 판정 31~38초, 케이스 1분 41초·3분 4초, 계약 위반 0, 스트림 끊김 0,
10054 없음, 전송 실패 1(403, 재시도로 성공), 429는 c-2만 2회 합계 32초(근거 nextAccessTime), 흐름 블록 730→586이고 첫 줄은 접수
끝점, 행 번호 0부터 OK. **R2 끝.** 남은 것은 정확도이고 이번 c-1이 가장 나쁜 종류였다 — 빠르고(1분 41초, 리드가 r2에서 스스로
conclude), `data_loss(high)`로 **틀렸다**. 흐름 줄의 키 순서를 `prefer=case_words`(증상·target 단어의 부분 문자열, R2-2b-2)가 정해
이름이 비슷한 다른 배지의 키가 첫 자리에 왔고, 리드가 그 키를 읽어 `None`을 유실의 증거로 삼았다. 이 계획 R3의 "이름 유사성은 쓰지
않는다"를 내가 어긴 자리다. 항목·순서는 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3.

#### R3-0 ① (10-13) ✅ — 대상 행의 링크 토큰 → 대상 키, 문장으로

- 토폴로지 `intake: {field, token}`(`knowledge/schema.py` `IntakeLink`) — 접수 끝점 응답의 대상 행에서 링크가 든 필드와, 그 값에서
  키의 이름 토큰을 뽑는 정규식(그룹 하나, 기동 검증). 리포 값은 자리표시자(`link`, `/summary/badge/([^/]+)/`) — 실제 필드와 모양은
  사내가 채운다(⑮). 측정판 배지 행에 같은 모양의 `link`(Alarm만 `stats`, 나머지는 어떤 키에도 안 드는 토큰).
- `application/intake_map.py`: 증거가 짚은 대상 행(R2-5 ③ `target_rows`)의 `[n] {…}` 줄을 다시 읽어 링크 값 → 토큰 → 접수 끝점이
  읽는 선언 키(`flow.declared_keys`) 중 토큰이 든 것. **하나일 때만 고른다.** 0개·2개 이상·토큰 못 뽑음·링크 필드 없음·행이 잘림은
  전부 그 사실 그대로(코드가 하나를 집으면 판정이 인용하지 않은 것을 코드가 인용한 것이 된다 — R2-4 ⑥과 같은 규칙).
- 케이스 블록에 **문장으로**: `대상 키: alarm:stats:{line} (대상 행 t-1.e1 response[15]의 링크 토큰 'stats'에서)` / `대상 키: 못 골랐다 —
  …`. 순서는 리드가 못 읽는 신호다. 흐름 줄의 `prefer`는 그 토큰뿐이고 `case_words`는 뗐다 — 토큰이 없으면 아무것도 앞세우지 않는다
  (알파벳순은 아무 주장도 아니다). frame은 접수 응답을 아직 안 봐 줄이 없다 — R3-1이 frame 전에 읽는다.
- 배선: `make_lead(intake=)` → 세 턴의 fields → `briefing.target_key`(한 함수 — ②의 verify도 이것을 쓴다). `DeployedCode.intake()`.
- 솔직한 한계: "토큰이 키 이름에 든다"도 부분 문자열 대조다. 다만 상대가 증상 문장이 아니라 토폴로지가 선언한 링크의 식별자다.
  R3-1의 선언된 사슬(토큰 → api config 경로 → 키 설정 → 접두+키)이 이것을 대체한다. 대소문자는 그대로 대조한다.
- 실제 소비자로: 측정판 `cache-missing`(r30b1, 그래프 생성 뒤) r1 integrate 프롬프트의 케이스 블록에 위 `대상 키:` 줄이 실렸고 끝점
  줄의 `reads(config키)`가 `alarm:stats:{line}`로 시작했다. `cmd_case_investigate`의 `intake=code.intake() if code else None` 한 줄은
  스윕 짝이 없다(코드 트리로 조사를 돌리는 테스트가 없다) — 이 판이 그 줄의 확인이다.
- 테스트 먼저(RED 7 + 새 모듈 3 → GREEN). 스윕 +12(568), 옮겨진 앵커 넷(그중 `case_words` 케이스는 `prefer=target.prefer`로).

#### R3-0 ② (10-13) ✅ — 대상과 연결 안 된 키로 high 금지

- `nodes.cap_unlinked_key`(verify 안, 코드만): 최상위 원인이 인용한 증거 중 **키 읽기**(`redis.get` — 증거 `source`의 `describe` 문자열을
  되읽는다, `intake_map.cited_keys`)가 있고 그 키가 ①의 대상 키(템플릿 — `facts.present`로 대조)가 아니면 confidence 상한 medium +
  caveat `대상과 키의 연결이 확인되지 않았다 — 최상위가 인용한 키 …; 대상 키 …`. 되묻지 않는다 — 한도다(R3 verify (b)의 싼 절반).
  대상 키를 모를 때(선언 없음·못 고름)도 건다 — 연결이 확인되지 않은 것은 같다. 키를 인용하지 않은 최상위는 이 규칙 밖(R3-2),
  scan 패턴은 키 읽기가 아니다, 대본 경로(`check_discovery=False`)는 안 건다(`_component_problem`과 같은 스위치). 이 규칙은 판정을
  맞게 만들지 않는다 — 거짓 확신을 막을 뿐이다.
- `EngineDeps.intake` — verify가 브리핑과 같은 재료(`declared["rediskey"]` + 토폴로지 `intake`)로 같은 대상 키를 본다. `__main__`이
  `code.intake()`를 넘긴다(①과 같이 스윕 짝 없음 — 아래 판이 확인).
- **곁다리(종료 판단에 필요)**: 측정판이 판정 턴에서 멈췄다. `FileTurnAdapter`가 번호를 메모리에 세서, R2-4 ④부터 따로인 판정 어댑터가
  리드의 `001-ask.md`를 덮어쓰고 이미 소비된 답을 기다렸다(R2-5 ③·R3-0 ①의 판에서 "004-ask 대기 시간 초과"가 그것이었다). 번호는
  폴더가 센다(`_next_turn`). 테스트는 어댑터 둘이 같은 폴더에서 001·002를 이어 쓰는지.
- 실제 소비자로: 측정판 `cache-missing`(r30b2b)에서 대본 리드가 `redis.get key=hb:sink`(대상 키가 아니다)를 읽고 그것만 인용해
  `data_loss(high)`를 내자 출력이 `판정 data_loss (medium)` · `주의 대상과 키의 연결이 확인되지 않았다 — 최상위가 인용한 키 hb:sink; 대상 키
  alarm:stats:{line}` · `검증 통과`였다.
- 테스트 먼저(RED 2 + 파일 턴 1 → GREEN). 스윕 +7(575).

#### R3-0 ③ (10-13) ✅ — 키 지도의 경로는 이름이 아니다 · `code.flow` 서비스 요약 · `code.uses` 서비스 안내

- P1 3: 키 지도(`code.config`가 상한을 넘겨 지도만 줄 때)의 첫 키가 `_주의` — "아래 경로는 설정 안의 위치이지 컬렉션·키 이름이 아니다
  — 그 자리의 값은 code.config key=<경로>로". 그리고 실행기(`ProbeRunner`)가 앞서 돌려준 키 지도의 경로를 기억해 두고, `collection`·`key`
  인자가 그 경로와 **정확히 같으면** 소켓 전에 거부한다(`… 설정의 경로(앞선 키 지도)이지 이름이 아니다 — code.config key='…'로`). 모양으로는
  못 거른다 — Mongo 컬렉션 이름에 점이 올 수 있다. 사내 c-2가 `mongodb_collection.<이름>`을 컬렉션으로 냈던 것.
- P1 4: `code.flow name=<서비스>`는 엣지 나열(40줄에서 잘림 — 사내 684줄) 대신 `flow.service_summary` — `api [service · dt-api]: 관계 N개`,
  관계별 `declares: 컬렉션 12 — c00, … 외 4개`, 끝에 "자원 하나의 배선은 code.flow name=<그 자원 이름>으로". 자원 이름은 전처럼 엣지.
- P1 5: `code.uses name=<서비스>`는 "서비스 이름이다 — 배선은 code.flow name='…', 자원을 쓰는 함수는 그 자원 이름으로"로 실패 사유.
- 실제 소비자로: 측정판에서 대본 리드가 r1에 `code.flow name=api`·`code.uses name=sink`를 내자 r2 태스크 줄이 각각 관계별 요약과 서비스
  안내였다(아래 확인 줄). 키 지도 거부는 측정판 config가 상한(2400자) 아래라 판에선 안 나온다 — 실행기 테스트(가짜 키 지도)와
  `deployed_code` 테스트(300키 config)가 각각 지킨다.
- 테스트 먼저(RED 4 → GREEN). 스윕 +6(581). **R3-0 끝 — 측정 #6**([review-12a-4.md](review-12a-4.md) "R3-0 뒤 측정 #6에서 더 볼 것").

#### R3-0 ④ (10-13) ✅ — 선언을 뺀다: 대상 키는 대상 행 자신의 값에서

- 결정(사람, 10-13): ①의 토폴로지 `intake: {field, token}` 선언은 끝점마다 사람이 적어야 한다 — 단기엔 특정 케이스를 다루지만 장기
  유지보수를 어렵게 하는 요소이고, 측정하고 정 안 되면 그때 더하는 것이 맞는 순서다. **선언 배선 전부를 걷어냈다**: `IntakeLink`·
  `Topology.intake`·`knowledge/topology/mx.json`의 `intake`·`DeployedCode.intake()`·`make_lead(intake=)`·`EngineDeps.intake`·`__main__`의
  두 줄. 사내가 토폴로지에 적을 것이 없다.
- 대신 `intake_map.map_target(state, declared_keys=)`가 **대상 행 자신의 값**으로 고른다: 행의 문자열 필드에서 영숫자 토큰(3자 이상,
  숫자만인 것 제외, 대소문자 그대로)을 뽑아 접수 끝점이 읽는 선언 키 이름과 맞추고, **정확히 하나의 키에만** 들 때 그 키(가장 긴 토큰이
  근거). 0개·둘 이상·행 잘림은 그 사실 그대로 `못 골랐다`. 케이스 블록 줄은 `대상 키: alarm:stats:{line} (대상 행 t-1.e1 response[15]의
  link 값 토큰 'stats'가 이 키에만 든다)` — 무엇을 근거로 골랐는지가 줄에 있다. 못 골랐으면 흐름 줄도 아무것도 앞세우지 않는다.
- ②의 상한은 그대로 — 못 골랐을 때 더 자주 걸리고 그게 맞다(`대상 키를 못 골랐다 — 고를 재료가 없다(접수 응답이나 선언 키)` / `… 값이
  선언 키 2개에 든다 — …`). ③·파일 턴 수정·측정판의 링크 필드(선언이 아니라 사내와 같은 데이터 모양)는 그대로.
- R3 계획의 전제도 바꿨다: "토폴로지 config가 사슬을 선언하고 코드가 걷는다" → "코드·config에서 뽑은 그래프와 실제 데이터에서 코드가
  걷는다, 새 선언 없음". 토폴로지의 기존 `flow.sources`(대상 config의 모양을 한 번 적는 것)는 케이스·끝점마다 늘지 않으므로 그대로.
- 정직한 대가(사람이 확인함): 추정은 선언보다 자주 실패한다. 그때 틀린 키를 집지 않고 "못 골랐다" + medium 상한으로 멈춘다. R3-1이
  그래프 사슬과 frame 전 읽기로 빈틈을 좁힌다.
- 실제 소비자로: 측정판 `cache-missing`(r30b4, 토폴로지에 `intake` 0건)에서 r1 케이스 블록에 위 줄이 실렸고, 대본 리드가 `hb:sink`만
  인용한 high 판정이 `data_loss (medium)` + caveat로 나왔다. 테스트 먼저(RED 5 + 모듈 함수 부재 → GREEN). 스윕 581 → 578(선언 케이스
  넷 제거, 추정 케이스 추가, 옮겨진 앵커 둘).

### 측정 #6(sevt, 10-13)과 R3-1

②(확신 상한)·③(키 지도 거부)은 작동했고, ④의 토큰 규칙은 두 케이스 다 틀렸다 — 유일성을 키 쪽에서만 봐서 무관한 라벨 필드의 조각이
한 키에만 들어 "유일"이 됐고 c-2는 틀린 키를 케이스 블록에 사실처럼 박았다. 영숫자·3자·부분 문자열은 config의 손 규칙을 코드로 옮긴
것일 뿐이었다. **정정(사내 10-13 재확인)**: c-1은 키 없는 케이스가 아니다 — 대상 요약 키는 있고 data가 빈 배열, 값의
`record[0].summary_info`에 대상 행의 identity가 그대로 있다(c-2도). 없는 키는 이름이 비슷한 다른 배지의 키였다. 측정판 `cache-missing`은
c-1형이 아니다. 항목·순서·B를 #7 뒤로 미루는 이유는 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3-1.

#### R3-1 ①-a (10-13) ✅ — frame 전 입구 노드: 값 안의 identity로 대상 키

- 그래프에 `intake` 노드(START → intake → frame). 재료는 `EngineDeps.intake`(`intake_map.intake_spec` — 점검이 본 프로브의 읽기와
  `identity` 필드, 전부 점검 config에서). 사람이 연 케이스·대본(`check_discovery=False`)·이미 고른 State는 안 돈다. 던지지 않는다.
- `intake_map.run_intake`: `t-0` 접수 읽기 → 응답 원본(`runner.raw` — 포트에 새로 둔 "원본" 조회; 렌더한 본문은 잘리고 모양이 바뀐다)에서
  identity 필드가 전부 같은 대상 행 → 후보 키(그래프의 리터럴 선언 키 + 템플릿은 머리로 `scan`, 상한 50) → 하나씩 `redis.get`(`t-0-N`) →
  값의 **같은 객체**에 identity 값 전부가 잎으로 **완전 일치**하는 자리(`holds_identity`, 필드 이름 안 봄) → 정확히 하나면 그 키. 결과는
  `State.target`(`domain.TargetPick` — key·basis·candidates·problem). 읽은 것은 전부 태스크·증거로 State에 남아 리드가 같은 읽기를 다시
  낼 필요가 없고 판정이 인용할 수 있다.
- 케이스 블록 줄 `대상 키: alarm:stats:L1 — 키 값의 record[0].summary_info에 대상 identity(L1/Alarm)가 그대로 있다 (t-0-2.e1)` /
  `대상 키: 못 골랐다 — 후보 3개 중 값에 대상 identity(L1/Alarm)가 든 키가 없다`. 브리핑은 고르지 않고 적기만 한다(`state.target`). 흐름
  줄은 고른 키만 앞세운다. ②의 상한은 `state.target`으로(못 골랐으면 그 이유가 caveat에).
- 토큰 규칙(`row_tokens`)과 행 본문 되읽기(`target_row` 옛 것)는 뺐다. `start_read`·`check_of`는 `intake_map`으로 옮겼다(브리핑과 노드가
  같이 쓴다).
- 실제 소비자로: 측정판(`cache-stale`, 아직 옛 값 모양)에서 r1 프롬프트에 `t-0`(접수)·`t-0-1`(scan `alarm:stats:*`)·`t-0-2~4`(get)가
  실렸고 케이스 블록은 `못 골랐다 — 후보 3개 중 … 든 키가 없다`(값에 identity가 없는 옛 모양이라 맞는 답), 대본 판정이 `hb:sink`를 인용하자
  medium + 그 이유가 caveat에. "골랐다"는 ①-b의 측정판(값에 identity)에서 본다.
- 테스트 먼저(RED → GREEN). 스윕 578 → 583(토큰 케이스 9 제거, 입구 케이스 14 추가, 옮겨진 앵커 둘). 초록으로 잡힌 변이 둘은 테스트를
  날카롭게 했다(부분 문자열 대조 / 모든 키를 hit로).

#### R3-1 ①-b (10-13) ✅ — 측정판: 요약 키 값에 identity, c-1형, 미끼

- 요약 키 값을 사내 모양으로: `{"record": [{"summary_info": {"group", "title", "source"}, "data": [...]}], "count_1h", "updated_at"}`.
  변형 `data-empty`(**c-1형** — 키 있음, `data: []`, 컬렉션엔 최근 문서 있음). `cache-missing`의 "c-1형" 라벨을 뗐다(키가 아예 없는 변형).
- 미끼 `alarm:scan:{line}` — 이름이 비슷하고 라벨(`source: MES`)은 같지만 identity가 다른 배지(Caution). api 핸들러가 둘 다 읽어 둘 다
  후보가 된다(측정 #6 c-2의 모양). `test_index_trace`의 측정판 핸들러 테스트에 그 읽기와 밀린 gap 줄 번호를 반영했다.
- 실제 소비자로(`data-empty`, 그래프 재생성 뒤): 입구 노드가 `t-0`(접수) → `t-0-1`·`t-0-2`(scan `alarm:scan:*`·`alarm:stats:*`) → `t-0-3~8`
  (get 여섯) 뒤 케이스 블록에 `대상 키: alarm:stats:L1 — 키 값의 record[0].summary_info에 대상 identity(L1/Alarm)가 그대로 있다 (t-0-6.e1)`.
  미끼 셋은 읽혔지만 안 골렸다. 대본 판정이 `hb:sink`를 인용하자 medium + `대상 키 alarm:stats:L1`이 caveat에.
- **`code graph` 재생성 규칙(사람 요청 10-13)**: 측정 안내마다 "필요/불필요"를 명시한다. 기준은 ① 번들을 만드는 코드(`graph_build`·`index`·
  `index_trace`·`trace`, `flow.extract/add_endpoints/add_trace/apply_site`)가 바뀌었나 ② 배포 커밋이 바뀌어 `code status`가 낡음을 말하나.
  측정 #3 이후 ①에 해당하는 변경은 없다 — 측정 #7은 ②일 때만 재생성.
- 테스트 먼저(RED 2 → GREEN). 스윕 +3(586).

#### R3-1 ② (10-13) ✅ — 태스크 id 입력 · 막힘 되묻기 · 미실행 사유

- 사내 c-2: 리드가 t-7의 입력을 `["t-6"]`(태스크 id, 그 태스크는 실패)로 내고 t-8이 t-7을 기다려 둘 다 영영 안 돌았고, 라운드는
  `no_runnable`로 끝났다(리드는 continue). 진단은 t-7을 "우선순위에 밀림"이라 적었다 — 틀린 말.
- (a) `_accept_tasks`가 받은 뒤 입력의 태스크 id를 증거 id로 바꾼다(`_resolve_inputs`, 판정 인용 정리 R2-4 ⑥과 같은 규칙): 끝난
  태스크면 그 증거 **전부**(입력은 "그 결과를 다 본 뒤"라 고를 것이 없다), 실패했거나 증거가 없으면 **의존을 떼고** 기록(셋째 묶음 —
  받았다는 기록이지 거부가 아니다), 아직 안 돈(같은 답에 같이 낸) 태스크면 첫 증거 id `t-7.e1` — `ProbeRunner`가 ok 태스크마다 증거를
  정확히 하나 남기므로 게이트가 그 태스크가 끝날 때 열린다. `expect.evidence`도 같은 규칙(하나일 때만).
- 같은 답에서 **거부되거나 접힌 id**도 입력으로 받는다 — 입구 노드가 접수를 먼저 읽으므로 리드의 "증상 재현" 읽기는 으레 중복으로
  거부되는데(보드에서 그랬다) 리드는 그 id를 다음 태스크의 입력으로 댄다. 거부된 읽기는 그 결과의 증거(`t-0.e1`)로, 대기 중인 같은
  읽기의 갱신으로 접힌 id는 그 태스크의 첫 증거로. 앞 라운드에서 거부된 id는 그 기록(`t-1: 이미 한 읽기를 또 냈다 … — 그 결과는 t-0.e1`)에서
  되읽는다(`_rejected_reads` — 기록이 이미 그 사실을 담고 있어 State에 따로 두지 않는다; 조각 `DUP_KIND`·`DUP_WHERE`를 바꾸면 같이 바꾼다).
- (c) 대기 태스크는 있는데 돌릴 것이 없으면 거부 되묻기와 같은 길로 **케이스당 한 번** 되묻는다(`BLOCKED_MARK`가 기록에 남아 표식 —
  모양은 다른 기록과 같은 `t-5: 막힘 — 대기 태스크가 못 돈다 — t-5(입력 t-9.e1 없음) — …`라 진단이 종류 `막힘`으로 센다).
  되물어도 막혔으면 `no_runnable`로 끝내되 무엇이 어느 입력에 막혔는지를 기록에 남긴다. (a)가 입력을 고치므로 드물지만 안전망이다.
- (b) 진단의 미실행 줄이 태스크마다 사유를 단다 — `t-7(막힘 — 입력 t-6 실패)`, `t-8(막힘 — 입력 t-7.e1 없음)`, `t-9(우선순위에 밀림)`
  (`nodes.unrun_reason`, 되묻기 줄과 같은 함수).
- 실제 소비자로(측정판 `data-empty`, 대본 리드): r1에 t-1(접수와 같은 읽기 → 거부)·t-2(없는 끝점 → 실패), r1 답에 t-3(입력 `t-1`)·t-4(입력 `t-2`)
  → r2 프롬프트에 t-3 `[ok]`(입력이 frame 기록의 `그 결과는 t-0.e1`로 — 처음 돌렸을 땐 `t-1.e1`을 기다리다 막혀 그 보완이 들어갔다), t-4 `[ok]` +
  `t-4: 입력 t-2은 태스크 id이고 그 태스크는 실패했거나 증거가 없다 — 의존을 뗐다`.
  r2 답에 t-5(입력 `t-9`, 없는 태스크) → 되묻기 프롬프트에 `방금 낸 답의 t-5: 막힘 — 대기 태스크가 못 돈다 — t-5(입력 t-9.e1 없음) — 입력
  없는 읽기를 내거나 conclude`, 대본이 conclude → 진단 `1× 막힘`·`미실행 1개 — 끝날 때까지 안 돌았다: t-5(막힘 — 입력 t-9.e1 없음)`.
- 테스트 먼저(RED 4 → GREEN, 보드 뒤 +2). 스윕 +13(599). 대본 예제(`case-dryrun.json`)의 t-9는 대본 실행기가 증거를 안 만들어
  막힌 채 끝나므로 그 기록이 남는다 — `test_dryrun`의 "이름 기록 없음" 단언을 이름 기록으로 좁혔다.

#### R3-1 ③ (10-13) ✅ — 받을 때 인자 검사 · 참고 재집계

- P1 3: 등재·인자 검사(`action_problem`)를 **받을 때**(`_accept_tasks` 맨 앞, `_accept_problem`) 한다 — 거부라 되묻기가 그 자리에서
  고쳐 받는다. 사내 측정 #6에서 `redis.scan limit`·`mongo.count expect`가 실행에서 죽어 라운드를 잃었다. 기록은
  `t-1: 받지 않는다 — redis.scan이 모르는 인자 — limit (인자: pattern, count?)` — 받는 인자를 같이 적는다("모르는 인자"만으로는 같은
  모양으로 다시 틀린다). action이 없는 태스크도 받지 않는다. 실행기의 같은 검사는 마지막 방어선으로 그대로.
- P1 4: 재집계 filter의 잎에 케이스 target 값이 **하나도** 없으면(`runner_probe.off_target`) 증거 요약·본문·태스크 줄 머리에
  `참고 — filter에 대상 identity(L1/Alarm)가 없다: 대상 행의 수가 아니라 그 filter 범위의 수다.`(`ASIDE_MARK`). 하나라도 있으면 그대로
  — 배지 이름은 문서 필드가 아닐 수 있어 전부를 요구하면 거의 모든 재집계가 참고가 된다. target 없는 케이스는 가릴 수 없다. 브리핑의
  사다리는 참고 재집계의 `match`를 사실로 쓰지 않고 다음 칸을 비운다(짐작하지 않는다). 사내 c-1 t-10(컬렉션 전체 987281 vs 화면 0)의
  모양이다.
- `case dryrun`은 받을 때 거부된 태스크를 `받지 않은 것·기록 N건` 아래 보여 준다 — 울타리를 보는 명령인데 거부된 것이 목록에서
  조용히 사라졌다(예제의 미등재 `mongo.aggregate`). README 표본·예제 설명도 그 모양으로.
- 실제 소비자로(측정판 `data-empty`, 대본 리드): frame 답의 `redis.scan pattern='hb:*' limit=5` → r1 프롬프트 `<버려진 태스크>`에
  `t-1: 받지 않는다 — redis.scan이 모르는 인자 — limit (인자: pattern)`. r1 답의 `recompute.count filter={'level': 'minor'}` → r2 프롬프트의
  증거 줄이 `참고 — filter에 대상 identity(L1/Alarm)가 없다: …`로 시작하고, `filter={'line': 'L1', …}`인 것은 그대로. 진단에 `1× 받지 않는다`.
- 테스트 먼저(RED 3 → GREEN; 받을 때 거부로 모양이 바뀐 기존 테스트 둘 — 소독 테스트의 태스크에 action, CLI 테스트는 거부 기록 —
  손질). 스윕 +7(606).

### 측정 #7(sevt, 10-13)과 R3-1b

A는 맞았다 — 두 케이스 다 `키 값의 record[0].summary_info에 대상 identity가 그대로 있다 (t-0-N.e1)`로 맞는 키를 골랐다. 그런데 판정은 둘 다
inconclusive(low): 입구 노드가 후보 29개 읽기를 전부 증거로 실어 integrate 프롬프트가 19.5K자(상한 8K)가 됐고, 증거 예산은 **뒤(최근)에서
부터** 채우므로 가장 오래된 입구 읽기부터 본문을 잃어 **대상 키 본문이 "예산에서 빠졌다"** — data 빈 배열을 아무도 못 봤다. 리드 첫 수가
입구 읽기와 같아 중복 거부 → 되물어도 중복 → `no_runnable`(c-1 r1, c-2 r2). 리드가 `t-0-19.e1`을 `t-0.19.e1`로 적어 "없는 증거" 7회.
세 실패는 한 뿌리다: 입구 노드가 자기 작업 과정을 결과처럼 리드 앞에 쏟았다. 항목과 순서는 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3-1b.
사내가 낸 `t-0.N.e1` → `t-0-N.e1` 정규화는 안 한다 — 뿌리는 우리 id 모양이고, 점·대시 교정은 코드가 LLM의 뜻을 짐작하는 두 번째 자리이며,
접고 나면 돌 일이 없다. B 미루는 이유 2(조립식 두 갈래)는 철회 — 남은 확인은 "펼친 키 ↔ 항목 이름 대응을 인덱스가 보관하느냐" 하나.

#### R3-1b ① (10-13) ✅ — 입구 노드는 결과만 보인다

- State(`plan_tasks`·`evidence`)에는 `t-0`(접수 읽기)과 `t-1`(고른 키를 다시 읽은 것)만 남는다. 후보 scan·get은 내부 번호(`t-0-N`)로만
  돌고(실행기의 원본 보관용) `TargetPick`의 집계(`read`·`absent`·`failed`·`hits`)로 접힌다 — 케이스 블록 한 줄
  `후보 29개 읽음 — 있음 20 · 없음 9 · identity 일치 1 (대상 키 …)`(`fold_line`). 후보 읽기의 **본문**은 어디에도 안 남는다: State에 접은
  채 두려면 증거를 읽는 소비자마다 "접힘"을 배워야 하고, 값은 `peek redis`로 다시 볼 수 있다(사내 안의 "원문은 저장소에 두고 id로만"과
  다른 점 — 저장소가 곧 State라 같은 말이 안 된다).
- 고른 키는 `t-1`로 **다시 읽는다** — 통째로이되, 후보 읽기 본문이 상세 예산에서 잘렸으면(`complete=False`) identity가 든 객체의 부모
  (`record[0]` — identity와 data가 같이 있는 자리, `_parent`)로 좁힌다. 근거는 `t-1.e1`을 인용하고 자리는 다시 읽은 값에서 다시 찾는다.
  다시 읽기가 실패하면 고른 키는 남기고 근거에 `(다시 읽기 실패: …)`를 적는다.
- id는 리드와 같은 한 단계 모양이라 frame 예시는 `next_task_number`가 `t-2`부터 보여 준다(바꾼 것 없음 — 번호 규칙이 이미 그랬다).
- 실제 소비자로(측정판 `data-empty`): r0 프롬프트 케이스 블록에 `대상 키: alarm:stats:L1 — … (t-1.e1)`과 `후보 6개 읽음 — 있음 6 · 없음 0 ·
  identity 일치 1 (대상 키 alarm:stats:L1)`, 예시 id `t-2`·`t-3`·`t-4`. r1 프롬프트의 태스크 줄은 `t-0`·`t-1`·`t-2`(리드의 것) 셋, 증거 줄 셋,
  크기 9.8K자(①-b 보드에서는 후보 여섯이 실려 13.5K자).
- 테스트 먼저(RED 7 → GREEN). 스윕 +7(613), 옮겨진 앵커 둘.

#### R3-1b ② (10-14) ✅ — 쓰는 쪽 엣지: 명령으로 쓰는 자원 (R3-3 앞당김)

- 사내 10-07 진단표 #8: 배치 파이프라인이 요약 키 이름을 kafka 명령에 실어 보내는데 `code.uses`가 그 함수를 "읽기"에 뒀다 — 그 줄엔 동사가
  없고(또는 `config.get`의 `get`뿐이고) 동사 없는 줄은 보수적으로 읽기였다. ③의 다음 홉(`code.uses <대상 키>`)이 쓰는 쪽을 보여 주려면 먼저
  고쳐야 했다.
- 인덱스(`attach_resources`): 자원 줄에 동사가 없고 **같은 함수의 뒷줄이 토픽으로 보내면**(`flow.produces` — `send`·`produce`·`publish`·`emit`)
  그 자원은 `writes`, `Resource.how = "command"`. 읽기 동사가 있는 줄(`redis.get(key)`를 읽어 보낸다)은 읽기 그대로, 뒤에 보내는 것이
  없으면 전처럼 읽기. `renamed` 사본도 `how`를 지킨다.
- `flow.direction`: `cfg`·`config`·`settings`가 붙은 `.get(`은 설정 조회라 동사로 안 센다(`_CONFIG_GET`) — `redis.get(key)`는 그대로 읽기.
- `code.uses`: 명령으로 쓰는 함수는 쓰기 목록에 `(명령 — 메시지에 자원 이름을 실어 보낸다)`를 달고 나온다.
- 흐름 그래프: `flow.add_commands(overlay, index, topology)` — 인덱스의 명령 자원마다 서비스 → 자원 `writes`(origin `command`, INFERRED,
  file:line) 엣지. `code graph`가 끝점 사슬 뒤에 단다. grep 줄만으로는 동사가 없어 `mentions`로만 남던 것이다.
- 측정판: **자기 토폴로지 사본**에 `batch`(dt-core, `SERVICE_ROLE=batch`; `local_case._board_topology`), `batch/refresh.py`가 요약 키 이름을
  명령에 실어 보낸다(직접 `set` 안 함). 리포의 `knowledge/topology/mx.json`은 사내에서 실제 서비스 지도로 바뀌는 파일이라 건드리지 않는다 —
  883175e가 거기에 적고 테스트가 그 파일을 읽어 사내에서 깨졌다(핫픽스 10-14: 파일 되돌림, `test_portability`가 `__file__` 기준 `knowledge`
  경로를 잡는다).
  **번들을 만드는 코드가 바뀌었다 → 측정 #8은 `code graph` 재생성 필요.**
- 실제 소비자로(측정판 다시 만들고 `code graph`): `명령 쓰기 엣지 1개`, `code uses 'alarm:stats:{line}'` 쓰기 2 — `batch.refresh.run
  (batch/refresh.py:L6) [dt-core · batch] … (명령 — 메시지에 자원 이름을 실어 보낸다)`와 `sink.writer.run`, 읽기 1 `api.alarms.badge`.
  graph.json·overlay.json에 `service_batch → rediskey_alarm_stats_line writes INFERRED batch/refresh.py L6`. 처음 돌렸을 땐 표시가 없었다 —
  번들(symbols.json)의 자원 직렬화가 다섯 칸이라 `how`를 잃었다. 여섯 칸으로(옛 다섯 칸 번들도 그대로 읽힌다).
- 테스트 먼저(RED 6 → GREEN, 보드 뒤 +1). 스윕 +9(622). `__main__`의 배선(`add_commands` 호출)은 짝 테스트가 없다 — 보드가 본다.

#### R3-1b ③ (10-14) ✅ — 이미 읽었다 + 다음 홉

- 측정 #7의 "첫 수 중복 → 되물어도 중복 → `no_runnable`"의 뿌리는 코드에 있었다: 입구 노드가 접수를 읽었는데 **frame 예시의 첫 칸이 여전히
  접수 읽기**였다(`example_block`의 `first_read`). 예시가 곧 출력이라 리드는 그대로 베꼈다. 입구가 돌았으면 접수 읽기는 예시에 없고
  (`intake_done`), 첫 칸은 다음 홉이다.
- **다음 홉은 입구 결과로 코드가 정한다**(`intake_map.next_hop`): 고른 키가 있으면 `code.uses name=<선언 이름>` — 화면이 읽는 키이니
  값이 어디서 오는지가 다음 질문이다. 인덱스는 템플릿 이름으로 답하므로 `TargetPick.declared`(고른 키가 나온 선언)를 쓴다. 심볼 인덱스가
  없으면 없는 문이라 홉이 없다(옛 사다리 — 접수 끝점의 사슬 — 그대로).
- 케이스 블록 입구 줄(`intake_lines`): `입구 노드가 이미 읽었다: 접수 읽기(t-0.e1) · 대상 키 <키>(t-1.e1) — 같은 읽기를 다시 내지 마라` /
  `값: record[0].data가 비었다`(`TargetPick.empty` — identity 옆의 빈 목록, 사내 c-1의 모양을 코드가 사실로) / `다음 홉: …`.
- 사다리(`_ladder_step`): 입구가 키를 골랐으면 첫 칸 `code.uses <선언 이름>`(입력 `t-1.e1`), 그다음 그 증거의 첫 "쓰기" 함수로
  `code.callers`, 그 뒤는 접수 끝점의 옛 사다리.
- 중복 거부 기록: 입구 노드가 한 읽기(`t-0`·`t-1`의 증거)의 중복이면 `… — 입구 노드가 이미 읽었다. 다음 홉: …`를 붙인다(`_accept_tasks`의
  `hint`·`hint_for`, integrate·frame이 `EngineDeps.code_index`로 넘긴다). 리드 자신의 읽기 중복엔 안 붙는다.
- 되물어도 중복이면 코드가 그 홉을 직접 내는 안은 보류 — #8에서도 안 먹히면 그때.

### 측정 #8(sevt, 10-14)과 R3-1c

①·③은 사내에서 그대로 작동했다(케이스 블록 다섯 줄, 첫 칸 `code.uses`, r1 9.8K자, `no_runnable` 0, 없는 증거 0). 판정은 둘 다 "요약 키 data 빈
배열"을 첫 나쁜 홉으로 잡고 거기서 멈췄다 — 실제 원인은 그 파이프라인의 입력 쪽 한두 홉 위다. **②의 쓰는 쪽 엣지는 사내에서 안 잡혔다**:
사내 모양은 발행 명령 DTO에 자원 이름을 `f"{config.get(…)}:{config.get(…)}"`로 싣고 **다음 줄**에서 `storage.save(command)`한다 — 뒷줄 동사가
`save`라 produce 목록에 없고, `Publish`는 같은 문장의 **앞줄** 클래스 이름에 있다. 동사 목록이라는 손 규칙은 다음 모양에서 또 틀린다. 대신
데이터로 간다: 사내 요약 키 값의 `metadata.event_type`이 쓴 파이프라인 클래스 이름과 완전 일치한다(c-1·c-2 둘 다). 항목·순서는
[plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3-1c.

#### R3-1c ①-a (10-14) ✅ — 쓴 쪽은 데이터로: 값이 이름을 대는 클래스, `code.resources`

- 입구 노드가 고른 키 값의 **문자열 잎** 중 심볼 인덱스의 **클래스 이름**과 완전 일치하는 것이 정확히 하나면 그 클래스가 쓴 쪽이다
  (`intake_map.writer_of` — `holds_identity`와 같은 종류: 닫힌 집합과 완전 일치, 대소문자 그대로). 둘 이상 다른 클래스면 `못 골랐다`, 없으면
  `모른다`(클래스 집합을 받았을 때만 — 인덱스가 없으면 말이 없다, `writer_searched`). `TargetPick.writer`·`writer_at`·`writer_problem`.
  엔진은 인덱스를 들지 않고 클래스 이름 집합만 받는다(`EngineDeps.classes` ← `DeployedCode.class_names()`).
- 케이스 블록 줄 `쓴 쪽: SummaryRefresh — 값의 metadata.event_type과 인덱스의 클래스 이름이 완전 일치`(`writer_line`), 그다음 홉.
- 다음 홉은 쓴 쪽을 알면 **그 클래스가 읽는 자원**: 새 action `code.resources name=<클래스>`(`DeployedCodePort.resources`,
  `query.resources_lines` — 그 클래스 메서드들의 자원을 읽기·쓰기로 나눠 메서드·줄과 함께, 자원이 없으면 "메서드 N개, 키를 조립식으로
  만들면 텍스트로는 못 찾는다"; 이름이 여럿이면 `callers`처럼 후보만). 모르면 `code.uses <선언 키>` 그대로(인덱스 데이터라 남긴다). 인덱스가
  없으면 목록에서 숨긴다(`_hidden`). 이름이 `inputs`가 아닌 이유: 등재 목록 검사가 `put` 부분 문자열을 막는다(규율 9) — 검사를 느슨하게 하지
  않고 이름을 바꿨다. 등재 목록의 메서드 이름이 포트에 있는지 보는 테스트를 하나 더 뒀다(이름을 바꾸다 실제로 어긋났다).
- 사다리: `code.uses` 홉 뒤의 `code.callers`(쓰는 함수)는 그대로, `code.resources` 뒤(입력 키마다 읽기 한 칸)는 ③에서.
- 측정판: 배치를 사내 모양대로 `_run`을 가진 클래스(`SummaryRefresh`)로, 요약 키 값에 `metadata.event_type`으로 그 이름, 원천 키
  `alarm:source:{line}`을 읽는다. 미끼 키의 `event_type`은 클래스 이름이 아닌 문자열(`refresh-job`) — "모른다"가 뜨는 쪽.
- 실제 소비자로(측정판 재생성 + `code graph`): r0 케이스 블록 `쓴 쪽: SummaryRefresh — …`·`다음 홉: code.resources name='SummaryRefresh'`,
  예시 첫 칸 `code.resources`. 대본 리드가 그대로 내자 r1 증거 `t-2.e1 | code.resources name='SummaryRefresh' | batch.refresh.SummaryRefresh
  (batch/refresh.py:L4) [dt-core · batch] / 읽기 1: alarm:source:{line} [rediskey] — …_run (…)`. r1 10.8K자. CLI `code resources <이름>`도 같은 출력.
- CLI `python -m src code resources <이름>`도 같은 조립 — 사내에서 손으로 확인하는 자리(`code uses`로 B를 보던 그 자리).
- 테스트 먼저(RED 7 → GREEN, 이름 바꾼 뒤 +1, CLI +1). 스윕 +13(650; 옮긴 앵커 둘).

#### R3-1c ①-b (10-14) ✅ — 동사 목록 걷어내기

- R3-1b ②의 "자원 줄에 동사가 없고 같은 함수의 뒷줄이 토픽으로 보내면 쓰라는 명령"(`PRODUCE_VERBS`·`produces`·`Resource.how`)을 걷어냈다 —
  사내 모양(뒷줄 `save`, 앞줄 클래스 이름)에서 틀렸고, 목록을 늘려도 다음 모양에서 또 틀린다. 쓴 쪽은 ①-a의 데이터 링크로 안다.
- 같이 걷어낸 것: 흐름 그래프의 명령 엣지(`flow.add_commands`와 `code graph`의 호출), `code.uses`의 "(명령 — …)" 표시, 인덱스 자원 튜플의
  여섯째 칸. 남긴 것: `config.get`·`cfg.get`·`settings.get`의 `get`을 읽기 동사로 안 세는 것(`_CONFIG_GET`) — 규칙이 아니라 오분류 수정이다.
- 옛 번들 호환: ②로 만든 번들(사내 측정 #8의 것)은 자원 튜플이 여섯 칸이다 — `Index.from_dict`가 다섯 칸만 받는다. 못 읽으면 `code graph`를
  다시 만들기 전까지 `code uses`·`code resources`가 전부 막힌다.
- 동사 없는 줄은 다시 "읽기(보수적)"다. 그래서 측정판 `code resources SummaryRefresh`의 쓰기 목록에서 `alarm:stats:{line}`이 빠지고 읽기에
  든다 — 틀린 분류지만 규칙으로 맞추지 않는다. 쓴 쪽은 키 값이 말한다.
- 테스트: ②의 테스트 넷을 걷어내고 번들 호환 테스트 하나(RED → GREEN). 스윕 -8 +1(643).

#### R3-1c ② (10-14) ✅ — 코드가 보라고 한 증거는 예산에서 빼지 않는다

- 측정 #8 c-1 r2: 다음 홉(`code.uses`)의 결과 `t-2.e1`이 "예산에서 빠졌다". 증거 예산은 뒤(최근)에서부터 채우는데 r2에는 더 새 증거가 있어
  홉의 결과가 밀렸다 — 코드가 보라고 한 것을 코드가 안 보여 주는 모순.
- 받을 때 코드가 지정한 홉(`next_hop`)과 action·params가 **정확히 같은** 태스크에 `PlanTask.pinned`를 단다(`_accept_tasks(hop=)`, frame·
  integrate 둘 다). 리드가 실어 보낸 `pinned`는 수명주기 필드처럼 `_sanitize_task`가 지운다(규율 4).
- 브리핑(`pinned_evidence`·`evidence_block`): 입구 노드의 읽기(`t-0`·`t-1`, 입구가 돌았을 때만)와 pinned 태스크의 증거 본문은 예산과 무관하게
  남는다. 고정 증거가 먼저 예산을 쓰고 나머지는 전처럼 최근 것부터 — 고정만으로 넘으면 나머지는 최근 하나만 본문이 남는다. 둘 다 테스트가 고정한다 — 첫 스윕에서 `continue`를 빼는 변이가 초록이라(고정은 이미 `detailed`에 있어 두 번 세기만 했다) 변이를 둘로 갈랐다. 줄(id·출처·요약)은
  전처럼 전부 남는다. `fit_prompt`의 상한 맞추기는 그대로 — 고정 본문은 줄이지 않으므로 상한을 조금 넘을 수 있고, 그건 자르는 것보다 낫다.
- 테스트 먼저(RED 3 → GREEN). 스윕 +7(650).

#### R3-1c ③ (10-14) ✅ — 예시는 사다리 칸 하나, `code.resources` 뒤는 입력 자원 읽기, 중복 기록에 늘 홉, `code.read` 안내

- **integrate 예시**(P1 3): 입구가 홉을 정한 케이스에서 사다리 칸이 있으면 예시는 **그 칸 하나**다 — 측정 #8에서 둘째 칸 `mongo.find`를 리드가
  그대로 베껴 무관한 컬렉션으로 샜다. 홉 칸이 다 끝나 사다리가 없으면 전처럼(빈 예시는 형식을 못 보여 준다).
- **사다리 — `code.resources` 뒤**: 그 클래스가 **읽는** 자원마다 읽기 한 칸(`_input_step`). 증거 본문의 읽기 구간만 파싱한다(쓰기 구간은 입력이
  아니다). 키 템플릿은 대상 키에서 안 자리를 채운다(`alarm:source:{line}` ← 선언 `alarm:stats:{line}`·실재 `alarm:stats:L1` → `alarm:source:L1`),
  못 채우는 자리가 있으면 글자 앞부분으로 `redis.scan`, 컬렉션은 `mongo.find filter={} limit=5`, 토픽은 `kafka.tail`. 이미 낸 것(이름만 같으면 —
  `limit`을 바꿔 낸 것까지 새 칸으로 치면 같은 칸이 매 라운드 돌아온다)과 이 사이트에 없는 시스템은 건너뛴다. 대상 키 자신은 입구가 읽어 같은
  규칙에 걸린다(동사 없는 줄은 읽기로 분류돼 쓴 쪽의 출력도 입력 목록에 든다 — ①-b). 다 읽었으면 옛 사다리(접수 끝점의 사슬)로. 그다음 "있나·
  비었나·값 분포"는 R3-3.
- **중복 거부 기록**(P1 4): 리드 자신의 읽기 중복에도 홉 줄을 붙인다(입구 읽기 중복은 전처럼 `입구 노드가 이미 읽었다.`까지). 홉 **자체**를 또 냈으면 홉 줄은 제자리걸음이라(보드에서 그렇게 나왔다) `그 홉은 이미 돌았다. 예시의 첫 칸(…)을 내라`. 같이 잡은 것: 거부
  기록 되읽기(`_rejected_reads`)가 `그 결과는 ` 뒤를 전부 증거 id로 봐서 홉 안내가 붙은 줄에서는 마지막 id에 안내문이 섞였다(R3-1b ③ 이후 입구
  중복에서 이미 그랬고, 이제 모든 중복에 붙으니 늘 그렇게 된다) — id는 다음 ` — ` 앞까지.
- **`code.read`**(P1 5): git이 실패했을 때 심볼 인덱스가 그 경로를 **다른 레포**의 모듈로 알면 꼬리에 `이 경로는 <서비스>(<레포>)에 있다 —
  service='<서비스>'로 다시 내라`. 같은 레포에서 없는 경로는 git 말 그대로(인덱스와 배포 커밋이 다를 수 있어 꾸미지 않는다). 측정판은 서비스
  넷이 한 레포라 이 꼬리가 안 나온다 — 단위 테스트로만.
- 측정판(`data-empty`, `code graph` 재생성): r1 예시가 `redis.get key='alarm:source:L1'` 한 칸(입력 `t-2.e1`), 리드가 그대로 내면 r2 증거에 원천
  키 값이 실린다. 중복 거부 기록 `… — 그 결과는 t-2.e1 — 다음 홉: code.resources …`.
- 테스트 먼저(RED 4 → GREEN). 스윕 +11(661). **R3-1c 끝.**

### 측정 #9(sevt, 10-14)와 R3-3 — 코드가 상류를 걷는다

쓴 쪽 링크·pinned·예시 한 칸은 작동했다. 그러나 c-1은 원천 키까지 세 홉이 걸렸고, c-2는 r1에 첫 나쁜 값(입력 키 554행, 두 필드 전부 `'-'`)을
읽고도 못 봤다 — 본문이 접혀 같은 읽기를 8회 냈다. 리드가 한 홉씩 걷는 구조의 한계다. 입구 노드의 고리(키 값의 잎 = 클래스 → `code.resources` →
입력)를 **코드가 키마다 반복**한다(R3-3, 옛 triage의 걷기를 앞당긴 것). 항목과 사람 결정은 [plan-12a-r2-r4.md](plan-12a-r2-r4.md) R3-3.

#### R3-3 ① (10-14) ✅ — 행 목록 요약 · frame 예시 한 칸 · `code.uses <클래스>` 안내

- **행 목록 값은 코드가 요약한다**(P0 2): 문서 목록의 `profile` = `행 N · 필드 M · 모든 행이 같은 값: f='-'`(행이 둘 이상일 때만 — 한 행이면
  모든 필드가 그렇다; 필드 여섯까지, 나머지는 "외 k개"). 본문 머리줄(`N건 · 필드: …`)에 붙고, 요약 줄 머리에 `[행 N · …]`로 실린다 —
  요약 줄은 접혀도 남는 자리라 "554행 두 필드 전부 `'-'`"가 거기 있어야 리드가 본다. Redis 값은 JSON **문자열**이라 그대로 눕히면 안의 목록이
  첫 행에서 잘렸다 — 한 겹 풀어(`value: (JSON 문자열) 키 2개: record, metadata` / `  record: 554건 · 필드: … · 모든 행이 같은 값: …`) 목록과 같은
  모양으로, 요약 머리에는 `[value.record: 행 554 · …]`. JSON이 아닌 문자열은 전처럼. 값 분포 액션(`data.value_counts`)은 안 만든다 — 이것이
  그 자리다.
- **frame 예시도 홉이 있으면 그 한 칸**(P1 5): 넷 중 셋(`code.grep`·`code.config`·`mongo.list_collections`)을 리드가 그대로 내 라운드를
  낭비했고 그 잘린 증거가 끝까지 예산을 먹었다.
- **`code.uses name=<클래스>`**(P1 6): "클래스 이름이다 — `code.resources name=…`"(서비스 이름 때와 같은 꼴). 원인 하나가 프롬프트에
  있었다 — integrate 규칙 문장이 ①-a 이후에도 "값이 비었으면 `code.uses(name)`"이었다. 쓴 쪽 기준으로 고쳤다(`code.resources(name)`,
  쓴 쪽을 모르면 `code.uses(<키 이름>)`).
- 측정판: r0 예시 태스크 1개, r2 증거 줄 `[value: 행 4 · 필드 2] {'type': 'string', …}`, 본문 `value: (JSON 문자열) 4건 · 필드: …` + 행.
- 테스트 먼저(RED 4 → GREEN). 스윕 +8(669).

#### R3-3 ②-a (10-14) ✅ — 걷기 본체: 코드가 상류를 걷는다

- 노드 `intake → walk → frame`(`application/walk.py`). 입구가 키와 쓴 쪽을 골랐고 인덱스가 있으면 돈다. 입구의 고리를 키마다 반복한다: 쓴
  클래스의 `code.resources` → 읽는 자원마다 읽기(키 템플릿은 대상 키로 채움, 못 채우면 scan 뒤 다섯 개까지; 컬렉션 `mongo.find limit=5`, 토픽
  `kafka.tail limit=5`) → 상태 — **없음·0행·빈 배열만 나쁘다**(사람 결정: 손 규칙 없음; 정상이면 행 요약을 같이) → 값이 그 클래스를 대는 키는
  **출력**(표에 남기되 입력에서 뺀다, P0 3) → 나쁜 입력의 쓴 쪽(값의 잎)을 알면 한 홉 더, 모르면 거기서 멈춘다(다음 홉 `code.uses <그 키 선언>`),
  입력이 다 정상이면 멈춘다(다음 홉 없음 — ④가 채운다). 상한 깊이 4·읽기 15·30초(주입 시계) — 상한에서 멈추면 다음 홉은 그 자리의
  `code.resources`(이미 읽은 것이면 ③의 입력 칸 사다리가 이어 받는다). 대상 키 자신(선언 이름이 읽기 목록에 든다 — ①-b)은 다시 안 읽는다.
- State: 읽기마다 태스크 `t-1-N`과 증거(판정이 인용한다), `Walk`(홉 표·멈춘 이유·다음 홉·그 입력 증거). 케이스 블록 **홉 표**
  (`키 | 쓴 쪽 [서비스] | 상태 | 증거`), `입구 노드가 이미 읽었다` 줄에 `걷기 읽기 N건`, `다음 홉:`은 걷기가 멈춘 자리. 태스크 블록은 걸은 읽기를
  한 줄로, 증거 블록은 나쁜 홉만 본문(pinned)이고 나머지 걸은 읽기는 접는다(예산도 안 쓴다 — 홉 표가 상태를 말한다). 걸은 읽기는 중복 집합에
  들어 리드가 또 내면 "입구 노드가 이미 읽었다 + 걷기의 다음 홉"을 받는다. 받을 때의 pinned 홉도 걷기의 것.
- 클래스 → 서비스(`DeployedCode.class_services`, `EngineDeps.class_services`)는 표의 `[서비스]`용 — 같은 이름이 두 레포면 둘 다 적힌다. 가르기는 ②-b.
- 측정판 변형 `source-missing`(원천 키 없음 → `없음`)·`source-blank`(빈 배열 → `0행`): r0 케이스 블록에 홉 표 두 행과 `다음 홉: code.uses
  name='alarm:source:{line}' — 걷기가 멈춘 자리(쓴 쪽을 모른다 …)`, 예시 첫 칸 `code.uses`. `data-empty`는 `멈춤: 입력이 다 정상 — SummaryRefresh`
  이고 다음 홉이 없어 예시가 옛 모양(넷)으로 돌아간다 — ④의 자리.
- 테스트 먼저(RED 6 → GREEN; 걷기 4·노드 2·브리핑 1·인덱스 1·측정판 1). 스윕 +25(694), 옮긴 앵커 7.

#### R3-3 ②-b (10-14) ✅ — 같은 클래스 이름이 두 레포

- 측정 #9 P1 4: 같은 클래스 이름이 수집기·처리기 두 레포에 있고 `파일:qualname`도 같아 "그걸로 골라라"는 안내가 제자리였다. 사람 결정: 대상
  키를 config로 선언한 서비스로 가른다 — 후보끼리 가를 때만, 표에 근거; 둘 다 선언이면 둘 다.
- 걷기(`walk.branches`): 클래스가 한 곳이면 그대로(`service` 인자도 안 단다 — 리드의 중복이 같은 질의여야 잡힌다). 두 레포면 **그 키를 선언한
  서비스**(흐름 그래프 `declares` 엣지 → `flow.declaring_map`, `EngineDeps.declared_by`)로 가르고 홉 표 아래 `주:`에 근거를 적는다. 둘 다
  선언이거나 선언이 없으면 둘 다 걷는다(가지마다 `code.resources service=`, 같은 입력은 한 번만; 판정의 component 후보도 둘 다). 깊은 홉은
  대상 키가 아니라 **그 입력 키의 선언 이름**으로 가른다.
- `code.resources name=… service=…`(등재 목록의 선택 인자, 포트·스텁·실제): 서비스의 레포로 좁혀 찾는다. 서비스 없이 물어 여럿이면 후보 뒤에
  `같은 이름이 서비스 N곳에 있다 — service= 인자로 고른다: a, b`. CLI `code resources <이름> --service <서비스>`도 같은 조립(없는 서비스는 그 자리에서).
- 테스트 먼저(RED 5 → GREEN). 스윕 +10(704), 옮긴 앵커 3.

#### R3-3 ③ (10-14) ✅ — 단일값 필드의 나쁨은 코드 줄이 정한다

- 측정 #9 c-2: 입력 키 554행의 두 필드가 전부 `'-'`였고 읽는 쪽 코드에 `["<필드>"] != "-"` 줄이 있었다 — 코드가 그 값을 걸러 아무것도 안 남는다.
  사람 결정: `'-'` 같은 자리표시자 목록은 두지 않는다(손 규칙). 입력을 읽는 쪽(걷고 있는 클래스)의 레포에서 **필드 이름과 그 값이 한 줄에 둘 다
  따옴표 리터럴로** 있을 때만 나쁨이고 그 줄이 근거다(`walk.literal_lines`; 변수 이름으로 쓰인 필드는 안 센다).
- 걷기: 정상인 입력의 단일값 문자열 필드(행 요약의 `모든 행이 같은 값`)마다 `code.grep patterns=[필드] service=<읽는 쪽>`(가지의 서비스, 없으면
  클래스가 한 곳에만 있을 때 그곳, 그래도 없으면 전체; 한 홉에 셋까지, 읽기 상한에 센다). 리터럴 줄이 있으면 `나쁨 — 모든 행이 f='-', 코드가
  거른다: 파일:L줄 \`본문\` (grep 증거)`. 나쁨이 잡히면 그 `(필드, 값)`을 위로 들고 가 입력에 같은 필드=같은 값이 있는 동안 grep 없이 나쁨
  (`같은 단일값 … (아래 홉과 같다)`). 나머지 단일값은 표시만(행 요약에 남는다).
- 멈춘 자리: 리터럴 줄이 있었으면 멈춘 이유가 무엇이든("입력이 다 정상"이든 "쓴 쪽을 모른다"든) 다음 홉은 그 줄 둘레 `code.read service= path=
  offset= limit=40`(사람 결정 "리터럴 줄이 있으면 그 함수" — 지금은 줄 둘레, 함수 전체는 ④). 읽는 쪽 서비스를 모르면 `code.read`를 못 만들어
  쓴 쪽을 모르는 입력의 `code.uses`가 남는다.
- 측정판에서 둘을 잡았다. ① grep 줄의 머리가 커밋 SHA가 아니라 `main:`(선언 없는 서비스는 `default_ref`로 읽는다)이라 리터럴 줄을 못 읽었다 —
  머리는 "경로 앞의 무엇이든"으로. ② 케이스 블록의 다음 홉 줄이 홉 인자를 `name` 하나로 가정해 `code.read` 홉에서 **frame 노드가 KeyError로
  죽었다**(규율 1 위반) — `describe`로 그린다. 둘 다 단위 테스트로는 안 보였다.
- 측정판 변형 `source-filtered`(c-2형: 원천 행은 있고 모든 행의 `state`가 `'-'`, batch 코드에 `r.get("state") != "-"`): r0 홉 표
  `alarm:source:L1 | — | 나쁨 — 모든 행이 state='-', 코드가 거른다: batch/refresh.py:L11 …`, `다음 홉: code.read … path='batch/refresh.py'
  service='batch'`, 예시 첫 칸 `code.read`.
- 테스트 먼저(RED 3 → GREEN). 스윕 +8(712), 옮긴 앵커 1.

#### R3-3 ⑤ (10-14) ✅ — 클래스 이름 component는 서비스로

- 측정 #9 P1 7(c-2): 리드가 쓴 쪽 **클래스 이름**을 원인 칸에 적었고 verify가 "서비스 아닌 component"로 걷어냈다. 클래스는 서비스 안에 있으니
  걷어낼 것이 아니라 번역할 것이다 — `translate_classes`: 검사 전에 `EngineDeps.class_services`로 서비스로 바꾸고 caveat `component <클래스>는
  클래스 이름 — 인덱스로 서비스 <서비스>로 바꿨다`. 두 레포면 걷기가 가른 서비스(홉 표의 쓴 쪽), 못 갈랐으면 첫 것 + "둘 다 후보". 바뀐 판정은
  State에 둔다(통과·상한·강등 어느 길이든). R2-5 ②의 "서비스만" 규칙은 그대로 — 넓힌 것이 아니라 번역이다.
- 테스트 먼저(RED 1 → GREEN). 스윕 +5(717).

#### R3-3 ④-a (10-14) ✅ — 멈춘 자리의 다음 홉 (1): 리터럴 줄을 품은 함수 전체

- 사람 결정 "리터럴 줄이 있으면 그 함수". `code.read`에 `line=`(등재 목록의 선택 인자) — 인덱스의 심볼 줄 범위(시작·끝)로 그 줄을 품은 **가장
  안쪽** 함수·메서드·클래스를 통째로(옛 계획의 "함수 전체 모드"); 출처에 `L5-L7 / 전체 N줄 — <qualname> 전체`. 줄 둘레 40줄은 함수가 길면
  잘리고 짧으면 옆 함수를 섞는다. 인덱스에 그 줄을 품은 심볼이 없으면 줄 둘레(`— … 줄 둘레`). 걷기의 리터럴 홉은 `code.read service= path=
  line=`을 가리킨다.
- ④-b(리터럴 줄이 없을 때 `_run` + `get("X")`↔`register(component="X")`로 등록된 클래스 본문; 원천에서 멈췄으면 토픽 lag/tail + 같은 이름의
  수집기 클래스)는 "같은 이름"의 뜻(값의 잎 = 수집기 클래스 이름인가, 토픽 문자열 = 등록 문자열인가)을 답 받은 뒤.
- 테스트 먼저(RED 1 → GREEN). 스윕 +5(722).

#### R3-4 ① (10-14) ✅ — 레포 단위 가르기·가지 격리·`code.uses service=`·`code.resources repo=`

- 측정 #10 P0 2: 처리기 레포는 서비스 5개가 `path` 없이 한 레포·한 config를 공유한다 — `flow.owner`가 못 가르고(`AMBIGUOUS`) `class_services`가
  그 파일을 **버려서** 같은 이름의 클래스가 "수집기 한 곳"으로 보였다 → 원천 키 셋이 수집기로 붙고, `code.resources`에 인자 없이 물어 "여럿"으로
  실패하고, 그 실패 하나가 걷기 전체를 끊었다. 사람 결정: 레포 단위로 가르고 표에 `<레포>(서비스 N개 공유)`, component 후보는 그 전부, 가른
  레포를 `code.resources`에 넘긴다.
- `class_services`는 못 가른 파일을 그 레포의 서비스 전부로 잇고, 어댑터가 `service_repos()`(서비스 → 레포)를 내며 엔진(`EngineDeps.service_repos`)이
  걷기에 넘긴다. 걷기는 클래스의 서비스들을 레포로 묶어 **레포끼리** 선언 서비스로 가른다 — 한 서비스 레포는 `service=`, 공유 레포는 `repo=`(새
  선택 인자 — 서비스 하나를 대표로 대면 표와 기록이 거짓이 된다), 한 레포뿐이면 인자 없이. 홉에 `candidates`(판정의 component 후보)를 두고
  verify 번역(⑤)은 그 후보로(공유 레포면 첫 것 + caveat에 전부; 표의 `service` 글자에서 되읽지 않는다). 주의 모양: `W는 레포 2곳(a, dt-proc(서비스
  3개 공유))에 있다 — <키>을 선언한 dt-proc(서비스 3개 공유)로 골랐다`.
- **가지 격리**: 한 가지의 `code.resources` 실패는 여기로 오게 한 행에 `· W[꼬리표]의 자원 못 읽음 — 사유`로 적고 다른 가지는 계속 걷는다. 모르는
  쓴 쪽이 없으면 멈춘 이유는 그 실패(다음 홉 없음) — 멈춘 자리의 재정의(가장 깊은 나쁜 홉)는 ②.
- `code.uses service=`(등재 목록·포트·스텁·어댑터·CLI `--service`)를 받아 그 서비스의 레포 안으로 좁힌다(P1 7). CLI `code resources <이름>`의 안내는
  레포 단위(`query.repo_hint` — 어댑터·CLI 공용): `같은 이름이 레포 N곳에 있다 — --repo(또는 그 레포의 서비스로 --service)로 고른다: <레포>(<서비스들>)`
  (P1 6). `--repo`도 받는다.
- 측정판: 변형 `palette-empty` — batch가 읽는 공용 팔레트 키의 쓴 클래스(`PaletteLoader`)가 서비스 디렉터리 밖(`common/`, 세 서비스 공유)과 dt-api에
  같은 이름으로 있다. 보드: CLI `code resources PaletteLoader`가 `같은 이름이 레포 2곳에 있다 — --repo(또는 그 레포의 서비스로 --service)로 고른다: dt-api(api), dt-core(batch, processor, sink)`를 내고 `--repo dt-core`로 읽기 목록이 나오며 `code uses alarm:palette --service batch`가 레포 안으로 좁힌다. r0 홉 표 `alarm:palette | PaletteLoader [dt-core(서비스 3개 공유)] | 빈 배열 (colors)` + 주 `PaletteLoader는 레포 2곳(api, dt-core(서비스 3개 공유))에 있다 — alarm:palette을 선언한 dt-core(서비스 3개 공유)로 골랐다`, 걷기가 `palette:source`까지 이어 `입력이 다 정상 — PaletteLoader`에서 멈춘다(다음 홉 없음 → 예시 네 칸 — ②의 몫). source-filtered는 팔레트 행이 `정상`으로 끼고 전처럼 리터럴 줄과 `code.read line=`을 가리킨다. r0 6.4K.
- 테스트 먼저(RED → GREEN). 스윕 +26(748).

#### R3-4 ② (10-14) ✅ — 멈춘 자리 = 가장 깊은 나쁜 홉, 다음 칸은 늘, pinned는 사슬만, 걷기 id 한 단계

- 측정 #10 P0 3: 멈춘 이유가 "마지막 실패"(다른 가지의 일)였고, 입력이 다 정상에서 멈추면 다음 홉이 없어 frame 예시가 네 칸으로 돌아갔다. P0 4:
  나쁜 홉 전부를 고정하니 r1이 22~28K. P1 5: `t-1-N` 때문에 리드가 `t-1`을 다시 냈다.
- 멈춘 자리는 **가장 깊은 나쁜 홉**(`Walk.stop_at`; 같은 깊이면 먼저 읽은 것)이고 사유와 다음 칸은 그 홉의 일로 만든다 — 쓴 쪽 모름 → `code.uses
  <선언 이름>`, 자원 못 읽음 → `code.resources`(같은 인자), 걸었는데 입력이 다 정상 → **읽는 메서드 전체**(`code.read line=`, 자원 줄의 메서드 자리),
  입력이 0 → `입력을 모른다 — W(인덱스 자원 0 — 메시지 입력일 수 있다)`와 클래스 본문(머리 줄). 리터럴 줄이 있으면 그 함수가 첫 칸, 멈춘 자리의
  질의가 둘째 칸 — `Walk.rungs`(차례)로 두고 사다리(`_ladder_step`)가 **아직 안 낸 첫 칸**을 밟는다(낸 칸은 실패했어도 또 안 낸다; 다 밟았으면
  마지막 칸의 결과로 옛 사다리). 받을 때의 pinned도 그 칸(`nodes._hop` — 돈 태스크만 "낸 것"으로 센다: 되묻기의 base에는 첫 답의 태스크가 대기로
  실려 있다). 칸을 못 만들면(읽는 쪽 서비스 모름) 입구 홉으로 돌아가지 않는다. 이은 컴포넌트 함수 칸은 ③의 조회가 생긴 뒤 그 뒤 칸으로.
- pinned 본문은 **멈춘 홉까지의 사슬**(`Hop.parent`로 되짚는 `Walk.chain_ids`)만 — 다른 가지의 나쁜 홉은 표의 상태로 족하고 본문은 접는다.
- 걷기 읽기의 id는 리드와 같은 한 단계(입구 뒤 다음 빈 번호부터 `t-2`…)이고 `PlanTask.walked`(코드만 단다 — `_sanitize_task`가 지운다)로 식별한다.
  `WALK_PREFIX`는 없앴다. `next_task_number`가 그 뒤부터 보여 준다(보드: 걷기 5건 뒤 예시 `t-7`).
- 보드: palette-empty r0 `멈춤: 입력이 다 정상 — PaletteLoader`, `다음 홉: code.read line=9 path='common/palette.py' service='batch'`, 예시 한 칸 `t-7`.
  source-filtered r0 첫 칸 `code.read line=12`(리터럴 함수, `t-6`), 리드가 그대로 내자 r1 예시 첫 줄은 둘째 칸 `code.uses`(멈춘 자리 — 쓴 쪽 모름),
  태스크 블록 `- 걷기 읽기 4건 (t-2…t-5)`, 접힌 증거 3(사슬 밖의 자원·팔레트·grep), r1 14.0K.
- 테스트 먼저(RED → GREEN). 스윕 +20(768).

#### R3-4 ③ (10-14) ✅ — 단일값 나쁨 좁히기: 어댑터 안의 조회(범위·짝)

- 측정 #10 P0 1: 단일값 검사가 레포 전체 `code.grep`(400줄 상한, 첫 리터럴에서 멈춤)이라 사이트 상수 config 줄과 다른 처리기의 dict 줄을 가짜로
  잡고 진짜 `["<필드>"] != "-"` 줄은 놓쳤다. grep 5번이 읽기 상한 15를 먹고 증거로 실려 r1이 14~19K였다(P0 4).
- 사람 결정: **범위** = 그 입력을 읽는 클래스의 파일 + 거기서 `get("X")` 리터럴로 부르는 컴포넌트의 등록 파일(`register(component="X")`, `.py`만 —
  config 제외), **짝** = 필드와 값이 한 비교식의 양쪽(`x["f"] != "v"`·`r.get("f") == "v"`·뒤집힌 순서; 사전 리터럴·주석·변수는 아님). X가 변수면
  "못 이음 — 변수"(새 데이터 링크는 만들지 않는다). 통과한 필드는 전부 적는다.
- `DeployedCodePort.filter_lines(name, field=, value=, service=|repo=) → FilterScan`(등재 항목이 아니다 — 리드가 못 내고 걷기 노드만 부른다;
  `nodes.EngineDeps.filter_lines`, `__main__`이 어댑터의 메서드를 꽂는다). 어댑터는 인덱스로 클래스 파일을 고르고(가지의 `service=`/`repo=`로 같은
  이름 둘 중 그 레포), 배포 커밋 **스냅샷**(이미 받아 둔 것)에서 등록 줄과 비교식 줄을 찾는다 — runner를 안 거치므로 읽기 상한·증거 밖. 던지지 않는다
  (`problem` — 인덱스·클래스·스냅샷). 순수 조각 `comparison_lines`·`component_names`.
- 걷기: 첫 거르는 줄에서 나쁨(`… 코드가 거른다: <경로>:L<줄> \`<본문>\` (이은 컴포넌트 파일)`), 리터럴 칸의 입력 증거는 그 입력 키의 읽기. 통과하면
  `· 단일값 f='v' — 거르는 줄 없음(N파일, 이은 컴포넌트 X)` / `(1파일 — 못 이음: 변수 name)` / `— 검사 못 함(<문제>)`. 이은 컴포넌트의 등록 줄은 ②의
  사다리에서 `_run` 전체 다음 칸들(`code.read line=` — 등록 줄을 품은 심볼 전체). 조회가 없으면(인덱스 없음·대본) 표시만.
- 측정판: `batch/refresh.py`의 `_run`은 조립뿐(`self.components.get("state_filter")`), 거르는 줄은 `batch/components.py`의 `@register(component=
  "state_filter")` 클래스에; 미끼 둘(사이트 config `badge.state: "-"`, processor의 `EMPTY = {"state": "-", …}`). 보드 source-filtered r0: 입력 행
  `나쁨 — 모든 행이 state='-', 코드가 거른다: batch/components.py:L7 \`return [r for r in rows if r.get("state") != "-"]\` (이은 컴포넌트 파일)`, 미끼는
  안 잡혔고 걷기 읽기 3건(grep 없음), 첫 칸 `code.read line=7 path='batch/components.py'` → r1 증거가 `apply` 함수 전체, r1 13.1K(②의 14.0K).
- 테스트 먼저(RED → GREEN). 스윕 +17(785).

#### R3-5 ① (10-15) ✅ — 핫픽스: 중첩 함수 이름 가림, 던진 걷기도 보인다

- 측정 #11: 두 케이스 다 걷기 없이 돌았는데 아무도 몰랐다. 원인은 R3-4 ③의 단일값 분기가 문자열 `where = …`를 두어 R3-4 ①의 중첩 함수 `where()`를
  덮은 것 — 파이썬은 함수 안의 대입을 그 함수 전체의 지역 이름으로 잡으므로, "단일값 통과 뒤 두 레포 가르기" 순서에서 `branches()`가 문자열을 불러
  TypeError. 걷기 노드의 마지막 방어선이 `Walk(stopped="걷기 노드가 던졌다…")`로 삼켰지만 홉이 비어 `Walk.lines()`가 빈 목록을 돌려줘 케이스 블록·진단
  어디에도 안 떴다. 보드(palette-empty)는 가르기가 통과보다 **먼저**라 못 잡았다 — 순서를 테스트에 넣었다.
- 고침: 중첩 함수를 `params_for`로, 분기의 문자열을 `linked_note`·`scope_note`로 갈랐다(이름 충돌 회귀 테스트: 통과 뒤 가르기, 거르는 줄 뒤 가르기).
  `Walk.lines()`는 홉 0이어도 멈춤 사유가 있으면 머리줄 한 줄을 낸다(걷기 자체가 없으면 전처럼 빈 목록). 진단(`diagnose` — CLI 출력과 trace의
  `summary.md`)에 `걷기 홉 N · 읽기 M — 멈춤: …` 줄. 아무것도 못 읽은 걷기의 다음 홉은 입구 홉 그대로(`code.resources <쓴 쪽>`) — 맞는 동작이라 그대로.
- 엔진 수준 테스트: 조회가 던지는 걷기 → `walk.stopped == "걷기 노드가 던졌다 — RuntimeError: boom"`, 케이스 블록에 그 줄, 진단에 그 줄.
- 테스트 먼저(RED 3 → GREEN). 스윕 +3(788). 보드 두 변형은 전과 같다(회귀 순서는 ④의 측정판 모양으로).

#### R3-5 ② (10-15) ✅ — 측정 도구 `case walk`: LLM 없이 입구 + 걷기만, 케이스 블록만, 읽기 전용

- 측정 #12는 걷기의 홉 표를 정답 표와 대조한다 — LLM 조사(한 케이스 3~4분, 판정이 끼어든다) 없이 걷기만 봐야 한 판에 배지 19행을 돌 수 있다.
- `src/application/walk_only.py`: 그래프 대신 두 노드(`intake`·`walk`)를 직접 부르고 패치를 **그래프의 reducer와 같은 규칙**(`plan_tasks`·`evidence`·
  `hypotheses`는 id 병합, `llm_errors`·`facts`는 이어 붙이기, 나머지 교체)으로 합친다 — 여기서 어긋나면 `case walk`의 표와 조사의 표가 다른 걷기를 말한다.
  리드는 안 부른다(`_no_lead`는 불리면 던진다). 엔진 기능이 아니다.
- CLI `case walk <id>` / `case walk --target "<identity 문자열>" --check <점검> --gbm --fct [--stub-seeds]`: 조사(`cmd_case_investigate`)와 같은 재료
  (`_code_if_ready`·`build_adapters`·`ProbeRunner`·`EngineDeps`)에 리드만 뺀다. `--check`는 기본값 없이 필수(틀리면 점검 목록), `--target`은 순찰이
  만드는 문자열 그대로(쪼개지 않는다 — 제목에 `/`가 든 행이 있다). 출력은 리드가 받는 케이스 블록 그대로 + 꼬리 한 줄(걷기 읽기 수·초, 그래프 상태,
  읽기 전용). 저장소·보고서·트레이스에 아무것도 남기지 않는다(테스트가 디렉터리 상태로 확인). 코루틴은 CLI의 단일 `_run`을 지난다(`asyncio.run` 한 곳 규칙).
- 보드(palette-empty 번들): `--target "L1/Alarm"` → 조사 r0와 같은 홉 표·주·다음 홉, 꼬리 `걷기 읽기 5건`; `--target "L9/Nope"` → `대상 키: 못 골랐다 — 접수
  응답에 대상 행이 없다`와 `걷기 없음(…)`; `--check nope` → 점검 목록; 저장된 케이스 id로도 같은 표; 전후 `cases.json`·출력 디렉터리 변화 없음.
- 테스트 먼저(RED → GREEN: 응용 2 + CLI 2). 스윕 +7(795).

#### R3-5 ③ (10-15) ✅ — 단일값 검사 재설계: AST 등록·클래스 파일 범위·상한 없음·일부만 검사·행 0·사실만

- 측정 #11 P0 3·4: c-2의 진짜 줄(`<처리기B 파일>:L50`)을 못 잡은 것은 R3-4 ③의 범위가 등록 **줄**의 파일(등록 모음 파일)이었기 때문이고, 필드 상한 6이
  7번째 필드를 가렸고, 못 본 것을 "정상"이라 적어 판정이 그걸 믿었다. 빈 배열은 요약 자리에 안 보였다.
- **등록은 AST로**(`deployed_code.registrations`): `register` 호출의 `component` 상수 + 바깥 호출 인자(Name, 또는 Attribute의 끝 이름 — 별칭은 import한
  모듈), 데코레이터 형도 같은 모양. 네 모양((a) 한 줄, (b) 사이트 인자, (c) 점 표기, (d) 여러 줄)을 읽고 문서 문자열 속 예시는 안 센다. 레포 스냅샷마다
  한 번 캐시. 사이트 선택: 명시한 사이트 인자(`gbm`·`factory`·`fct`)가 전부 이 사이트 값과 같은 등록만 후보, 그중 명시 인자가 많은 것, 수가 같으면 여럿.
- **범위** = 읽는 클래스의 파일 + 등록이 가리키는 **클래스를 인덱스로 푼 파일**(`qy.find("<레포>:<클래스>")`, 별칭이면 그 모듈의 것). 등록이 아예 없는
  이름(사전 `cfg.get("kind")`)은 컴포넌트가 아니라 못 이음도 아니고, 등록은 있는데 이 사이트 것이 없거나 인덱스에 없거나 여럿이면 못 이음. 변수
  `get(<변수>)`는 **같은 수신자**에 리터럴 get이 있을 때만 "변수 x"(사전 get까지 세면 어느 파일이나 못 이음이 된다).
- **비교식을 먼저 뽑아**(`comparison_pairs`) 입력의 문자열 단일값 **전부**와 맞춘다(상한 없음; 문자열 아닌 단일값은 `대조 안 함 K개(문자열 아님)`). 링크는
  단일값과 무관하게 클래스마다 한 번 묻는다(`fields={}` — 자원 0인 클래스도) → 멈춘 자리의 뒤 칸 = 이은 컴포넌트 **클래스 본문**(`code.read line=<클래스
  정의 줄>`, 나쁜 필드 이름이 리터럴로 든 파일 먼저, 최대 3).
- **문구는 사실만**: `나쁨 — {행 수}행 전부 f='-' g='-' · 이 필드 값이 든 비교식 <파일>:L<줄> '<줄 원문>'`(원인 말 없음). 통과: `· 단일값 … — 거르는 줄
  없음(N/M 대조, P파일, 이은 컴포넌트 X)`. 못 이음이 하나라도 있으면 `미확인 — … · 단일값 … — 일부만 검사(N/M, 못 이음: …)`, 조회 실패는 `일부만 검사(0/M):
  <문제>` — 둘 다 멈춤이 `입력을 다 못 봤다 — <클래스>(일부만 검사)`. 빈 배열은 요약 머리 `[value.record: 행 0]`(`profile([]) == "행 0"`, JSON `"[]"`도).
- 보드: source-filtered r0 입력 행 `나쁨 — 4행 전부 state='-' · 이 필드 값이 든 비교식 batch/components.py:L7 'return [r for r in rows if r.get("state") != "-"]'`(미끼 둘은 안 잡힘), 멈춤 꼬리 `(단일값이 든 비교식 batch/components.py:L7)`, 첫 칸 `code.read line=7`; palette-empty는 전과 같다. 측정판의 등록은 아직 데코레이터 형(호출형·사이트 인자·점 표기·여러 줄은 ④에서).
- 테스트 먼저(RED → GREEN). 스윕 +11(806).

#### R3-5 ④ (10-15) ✅ — 측정판 모양 + 정답 홉 표 테스트 (+ 표가 드러낸 고침 둘, `case walk`의 칸 목록)

- 측정판(`tools/local_case.py`)에 사내 c-1·c-2의 사슬을 세웠다: 요약 키 ← 도메인 키(`alarm:domain:{line}`, `DomainBuilder`) ← 원천 묶음
  (`alarm:raw:{line}`). 변형 `chain-empty`(c-1형 — 셋 다 빈 배열; 원천의 쓴 쪽 `SourceCollector`는 메시지 입력이라 인덱스 자원 0이고 같은 이름이
  dt-api에도 있다)와 `chain-filtered`(c-2형 — 도메인·원천 행 전부 `state='-' wg='-'`, 같은 값인 문자열 일곱 필드 뒤; 원천의 쓴 쪽 `SourceMerger`의
  입력 셋 `feed:*`은 정상). 다른 변형의 도메인·원천 묶음은 정상이라 그 측정은 행이 하나 늘 뿐이다.
- **등록 모음 파일**(`common/registry.py`) 하나에 호출형 네 모양 — (a) 한 줄, (b) 사이트 인자(기본 `StateFilter`는 거르지 않고 이 사이트 전용
  `GumiStateFilter`가 비교한다; 다른 사이트 전용은 다른 파일의 미끼), (c) 점 표기 별칭, (d) 여러 줄 — 과 문서 문자열 속 `@register` 예시(세면 이
  사이트의 state_filter가 둘이 돼 못 이음이 된다). 컴포넌트 파일엔 데코레이터가 없다. 원천 키 행에 `unit='ea'`를 넣어 "단일값 통과 뒤 두 레포
  가르기" 순서를 측정판이 탄다 — 이제 측정판이 P0 1(중첩 함수 가림)을 잡는다(스윕으로 확인).
- **정답 홉 표 테스트**(`tests/test_board_walk.py`): 트리는 테스트가 세우고(리포 `config/`·`knowledge/`를 베끼지 않는다 — 사내에서 실제 값으로 바뀌는
  칸) 대상 레포 둘은 측정판 파일 그대로, `code graph`(graphify 없음) 한 번 뒤 `case walk --target L1/Alarm`을 c-1형·c-2형·정상 시드로. 행(증거 칸
  뺌)·주·멈춤·칸을 통째로 대조한다.
  - c-1형: `alarm:raw:L1 | SourceCollector [dt-core(서비스 3개 공유)] | 빈 배열 (rows)`, 주 `… alarm:raw:{line}을 선언한 dt-core(서비스 3개 공유)로
    골랐다`, 멈춤 `입력을 모른다 — SourceCollector(인덱스 자원 0 — 메시지 입력일 수 있다)`, 칸 `SourceCollector` 본문 → `RowParser` 본문(그 안의
    `row.get("kind") == "event"`). 다른 입력은 정상(가짜 나쁨 0).
  - c-2형: `alarm:domain:L1 | DomainBuilder [batch] | 나쁨 — 5행 전부 state='-' wg='-' · 이 필드 값이 든 비교식 batch/components.py:L11 '…' · 대조
    안 함 1개(문자열 아님)`, `alarm:raw:L1 | SourceMerger [dt-core(서비스 3개 공유)] | 나쁨 — 같은 단일값 state='-' (아래 홉과 같다)`, 입력 셋 정상,
    멈춤 `입력이 다 정상 — SourceMerger (단일값이 든 비교식 batch/components.py:L11)`, 칸 그 줄의 함수 → `SourceMerger._run` → `RowFiller` 본문 →
    `RefJoiner` 본문.
  - 정상 시드: 가짜 나쁨 0(단일값 검사는 돌고 다른 사이트 전용 클래스의 `unit != "ea"`에 안 걸린다).
- 표가 드러낸 것(고침):
  - **같은 줄의 짝 둘을 "외 1줄"로 셌다** — `r.get("state") != "-" and r.get("wg") != "-"`는 한 줄인데 짝 수로 세어 없는 줄을 말했다. `(경로, 줄)`로 센다.
  - **뒤 칸 정렬이 걷기에선 안 먹었다** — ③ 항목은 "나쁜 필드 이름이 리터럴로 든 파일 먼저"라 적었지만 걷기는 링크를 `fields={}`로 물어 어댑터가
    정렬하지 않았다(코드 차례 그대로 — 뒤 칸 셋에서 잘릴 수 있다). 이어 온 단일값이 있으면 그 필드로 묻는다. c-2형은 빈 칸을 채우는 컴포넌트
    (`RowFiller`)가 코드 차례로 뒤인데 칸에서 먼저 온다.
  - `case walk`가 **칸 전부**를 찍는다(`칸(멈춘 자리부터 차례대로):` 번호 목록) — 케이스 블록은 첫 칸(다음 홉)만 보여 측정 #12가 "다음 칸"의 차례를
    대조할 수 없었다. 측정 도구의 출력이지 리드가 받는 것은 아니다.
- 남긴 것(측정 #12가 볼 것): 범위는 사람 결정대로 등록이 가리키는 클래스의 **파일**이다 — 다른 사이트 전용 클래스가 **같은 파일**에 있으면 그
  비교식도 범위에 든다(측정판은 다른 파일에 두었다). 채우는 자리에 필드 이름이 리터럴로 안 나오면 정렬이 안 먹어 코드 차례(최대 3)다.
- 보드: chain-empty·chain-filtered의 `case walk`가 테스트의 표 그대로(행·주·멈춤·칸), source-filtered·palette-empty는 멈춤·첫 칸 그대로(행
  `alarm:domain:L1 … 정상`이 하나 늘었다), 다른 배지 행 `L1/Caution`은 `걷기 없음`, 넷 다 읽기 전용(저장소·출력 변화 없음).
- 테스트 먼저(RED → GREEN: 측정판 2·걷기 1, 측정판 걷기 3은 엔진 수정을 빼고 실패 확인). 스윕 +10(816), 앵커 재지정 4.

#### R3-5b ① (10-16) ✅ — 입구: 대상 행은 순찰과 같은 함수로 통째로, 쓴 쪽은 후보 읽기의 전체 값에서

- 측정 #12: 19행 중 걷기가 c-1·c-2에서만 돌았다. **행 9**(제목에 '/')는 입구가 대상 문자열을 '/'로 쪼개 필드 수와 맞춰 보다 `접수 응답에 대상 행이
  없다`였다 — R3-5 ②의 CLI 테스트는 입구 줄만 보고 주석에 "골랐다"고 적었다(단정이 약했다; 이번에 대상 행 줄까지 단정한다). **16행**은 대상 키를 골랐는데
  `쓴 쪽: 모른다`였다 — data가 커서 후보 본문이 잘린 키는 identity의 부모(`record[0]`)로 좁혀 다시 읽고, 쓴 쪽을 **그 좁힌 값**에서 찾아 형제 자리
  (`metadata.event_type`)를 못 봤다. c-1·c-2는 data가 빈 키라 안 잘려 피했다.
- 대상 문자열은 **한 함수**(`domain.patrol.target_of` — identity 값을 `/`로 이은 것)를 순찰(`rules`)과 입구가 같이 쓴다. 입구는 행마다 이어 케이스 대상과
  **통째로** 비교하고(identity 필드가 없는 행은 대상이 아니다), identity는 그 행의 값이다. 입구는 `focus_of`를 더 안 쓴다 — 나머지 호출부(증거 머리의
  대상 행, recompute 검사)는 부분 문자열 비교라 '/' 제목에서도 행을 찾으므로 동결 그대로.
- 쓴 쪽은 **후보 읽기의 전체 값**에서 찾는다(실행기가 원본을 잘리지 않은 채 들고 있다). 다시 읽기가 실패해도 쓴 쪽은 안다. 안 잘린 키는 전에도 전체 값이라
  "데이터 행 안의 클래스 이름이 둘 이상 → 못 좁힌다"는 새 위험이 아니다.
- 측정판: 제목에 '/'가 든 배지(`Up/Down Rate`)와 그 요약 키 `alarm:rate:{line}` — data 150행이라 후보 본문(기본 2400자)이 잘리고, 쓴 쪽 이름(`RateRefresh`,
  배치 클래스)은 data 밖 `metadata`에 있다. api 핸들러가 그 키를 읽어 입구 후보가 된다(지식 테스트의 getattr 줄이 한 줄 밀렸다). 정답 홉 표 테스트에
  `--target "L1/Up/Down Rate"` 한 판 — 대상 키 줄이 `summary_info`(좁힌 값 안의 자리)라 잘린 키임이 보이고, 쓴 쪽 줄과 걷기 표가 나온다. 쓴 쪽만 옛 방식으로
  되돌리면 측정판이 16행의 `쓴 쪽: 모른다`를 재현한다(변이로 확인).
- 보드: `case walk --target "L1/Up/Down Rate"` → `대상 행: t-0.e1 response[18]`, `대상 키: alarm:rate:L1 — 키 값의 summary_info에 …`, `쓴 쪽: RateRefresh`, 걷기
  홉 2 · 멈춤 `입력이 다 정상 — RateRefresh`.
- 테스트 먼저(RED 7 → GREEN). 스윕 +6(822), 앵커 재지정 4.

#### R3-5b ② (10-16) ✅ — "비었다"는 한 판정, `입력이 다 정상`은 전부 읽고 전부 정상일 때만

- 측정 #12의 걷기 틀린 사실 둘: `<입력 키>`의 `record {}`를 `정상`이라 했다 — 걷기의 상태(`status_of`)는 빈 목록만, 대상 키 홉(`_empty_lists`)도 빈 목록만
  보며 따로 놀았다. `<클래스>`는 인덱스 자원이 자기 출력뿐인데 `입력이 다 정상`이었다 — 입력 수를 자원 줄 수로 셌다. 같은 자리에서 읽기 실패도 나쁨이
  아니라서 `입력이 다 정상`에 섞였다(리뷰에서 찾았고 사람이 넓히기로 했다, 10-16).
- **판정 하나**(`intake_map.empties` — 사람 결정 10-16): 객체 바로 아래에 행이 든 목록이 하나라도 있으면 정상, 없을 때만 빈 목록·빈 객체 자리를 적는다.
  대상 키 홉은 identity의 부모에(`empties_at`, 후보 읽기의 전체 값 기준 자리), 다른 홉은 값의 맨 위에(`status_of`) 쓴다. 문구도 하나(`empty_text`):
  `빈 배열 (a) · 빈 객체 (b)`; 맨 위가 `{}`면 `빈 객체`. `TargetPick.empty_objects`를 더했다(빈 목록 `empty`는 그대로 — c-1 대상 키의 문구가 안 바뀐다).
- **`입력이 다 정상`의 조건**(사람 결정 10-16): 나열된 입력을 전부 실제로 읽었고, 전부 정상이고, 단일값 검사도 완전할 때만. 걸은 클래스마다 실제로 읽은
  입력 수와 못 본 입력을 센다 — 읽기 실패(`읽기 실패 <키>`), 못 채우는 템플릿의 scan 실패(`읽기 실패 <템플릿>(scan)`)·상한·0개(`<템플릿> scan N개 중
  M개`). 멈춤은 못 본 입력이나 일부만 검사가 있으면 `입력을 다 못 봤다 — <클래스>(<그것들>)`, 실제로 읽은 입력이 0이면 `입력을 모른다 — <클래스>(인덱스
  자원 0 — 메시지 입력일 수 있다 | 인덱스 자원이 자기 출력뿐)`, 아니면 `입력이 다 정상`. 키 없음(None)은 읽은 것이다 — 그 행의 사실 `없음`(나쁨)이고 읽기
  실패와 안 섞인다.
- 자기 출력의 판정: 값이 그 클래스를 대면 입력이 아니다 — 대상 키는 입구가 읽었으니 처음부터 `(읽음, 대상의 쓴 쪽)`으로 둔다. 이미 읽은 키를 다른 클래스가
  또 나열하면 다시 안 읽고 그 읽기 결과(정상·실패)를 따른다(안 따르면 두 번째 클래스가 "자기 출력뿐"이 되거나 실패를 놓친다).
- 다음 칸: 읽기가 있었으면(실패한 읽기도) 읽는 메서드, 읽은 입력이 없으면("모른다") 클래스 본문 — 처음엔 실패도 클래스 머리로 갔고 보드에서 보고 고쳤다.
- 측정판: `chain-objects`(도메인 키 `record {}` ← 원천 묶음 빈 배열, 그 쓴 쪽 `RawAppender`는 그 묶음만 읽어 덧붙여 다시 쓴다)·`palette-unread`(palette-empty에
  원천 색 키 읽기 실패). stub Redis는 시드 값이 `{"__error__": …}` 하나면 읽기 실패로 돌려준다(실서버의 WRONGTYPE 자리 — 키 없음과 다른 사실). 엔진 수정을
  빼고 돌리면 측정판이 `record {}`를 `정상`으로 재현한다. 기존 테스트 하나가 읽기 실패 뒤의 `입력이 다 정상`을 단정하고 있어 기대값을 바꿨다.
- 보드: chain-objects `alarm:domain:L1 | DomainBuilder [batch] | 빈 객체 (record)` → `alarm:raw:L1 | RawAppender […] | 빈 배열 (rows)` → 멈춤 `입력을 모른다 —
  RawAppender(인덱스 자원이 자기 출력뿐)`, 칸 클래스 본문. palette-unread `palette:source | — | 읽기 실패 — redis.get key='palette:source' — WRONGTYPE …` → 멈춤
  `입력을 다 못 봤다 — PaletteLoader(읽기 실패 palette:source)`, 칸 그 읽기가 든 메서드. chain-empty·chain-filtered는 그대로.
- 테스트 먼저(RED 7 + 측정판 2 → GREEN). 스윕 +18(840), 앵커 재지정 9.

#### R3-5b ③ (10-16) ✅ — 측정 도구 `case walk --key <키>`

- 측정 #12: 배지 밖 끝점은 입구에서 막힌다 — 라우트가 리터럴 → config로 키를 정해 접수 응답의 행과 키 값의 identity로 고르는 입구가 할 일이 없다(B는
  아직 안 만든다). 사람이 키를 대면 그 키부터 걷는다. 엔진 기능이 아니라 측정 도구다(읽기 전용 — 저장소·보고서·트레이스 없음).
- `case walk --key <키> --gbm --fct [--stub-seeds]`(`walk_only.walk_from_key`): 그 키를 `t-1`로 읽어 대상 키로 삼는다 — 쓴 쪽은 값에서(`writer_of`), 빈 자리는
  걷기와 같은 판정(`empties`, 값의 맨 위), 선언 이름은 흐름 그래프의 선언 키와 자리가 맞는 **하나**(`declared_for`; 없거나 여럿이면 키 그대로 — 입력 채우기는
  scan으로). 키가 없거나 읽기가 실패하면 그 사실만 적고 걷지 않는다. 대상 키 줄은 `대상 키: <키> — --key로 댄 키 (t-1.e1)`. 케이스 id·`--target`·`--key`는
  셋 중 하나만이고 `--key`는 점검을 안 쓴다.
- 보드: chain-objects 시드로 `case walk --key alarm:domain:L1` → `alarm:domain:L1 | DomainBuilder [batch] | 빈 객체 (record)` → `alarm:raw:L1 | RawAppender
  […] | 빈 배열 (rows)` → 멈춤 `입력을 모른다 — RawAppender(인덱스 자원이 자기 출력뿐)`.
- 테스트 먼저(RED → GREEN). 스윕 +7(847).

#### R3-5c ① (10-16) ✅ — 쓴 쪽은 문서 목록(행) 밖의 잎에서만, identity는 개수까지

- 측정 #12b P0 1: 쓴 쪽 링크가 행 안의 값까지 봐 문서 속 화면 라벨이 인덱스의 스키마 클래스로 붙었다(38회). `<알람 전체 키>`는 metadata의 쓴 쪽 + 행 안
  이름 둘로 "3개 — 못 고른다". R3-5b ①에서 쓴 쪽을 후보 읽기의 전체 값에서 찾게 바꿀 때 "행 안의 클래스 이름은 새 위험이 아니다"라고 적었는데, 걷기가
  모든 행에서 돌자 그 위험이 드러났다. 쓴 쪽은 **문서 목록(dict들의 목록) 밖의 잎**에서만 찾는다 — 측정한 사슬은 전부 그 밖(`metadata.event_type`)이었다.
  입구·걷기의 입력·`--key`가 같은 함수라 한 번에 고쳐진다. 쓴 쪽 이름이 행 안에만 있는 키는 "모른다"가 된다(틀린 사실보다 모름).
- P0 2: identity를 집합으로 비교해 그룹=제목 배지가 그 값이 한 번 든 키 셋과 맞았다. 값마다 **개수**까지 센다.
- 측정판: 증감 배지 키의 행 안 화면 라벨 `Overview`와 같은 이름의 dt-api 스키마 클래스, 그룹=제목 배지 `ALL/ALL`과 그 값이 한 번 든 미끼(Caution 키의
  `scope`). 입구만 되돌리면 측정판이 둘 다 재현한다(쓴 쪽 "2개 — 못 고른다", `ALL/ALL` "3개 — 못 고른다").
- 보드: `--target "ALL/ALL"` → `대상 키: 못 골랐다 — 후보 9개 중 값에 대상 identity(ALL/ALL)가 든 키가 없다`, `--target "L1/Up/Down Rate"` → `쓴 쪽: RateRefresh`.
- 테스트 먼저(RED 5 → GREEN). 스윕 +5(852), 앵커 재지정 3.

#### R3-5c ② (10-16) ✅ — 판정 턴: 조각 뒤 멈춤·빈 응답·유휴 상한, 판정 프롬프트의 사슬 중간 홉 접기

- 측정 #12b P0 3: 판정 턴이 664조각 뒤 120초 멈춤을 시간 초과로 끝냈다(재시도 없음). 판정 턴도 리드와 같은 `ask_json`이라 받은 글이 있으면 읽어 보고
  끊긴 답이면 한 번 더 묻게 돼 있었다 — 시간 초과로 끝났다는 것은 받은 글이 비었다는 뜻이다(본문 없는 조각 — 생각 모델의 추론 조각으로 보인다). 빈
  응답 2회(220초씩)는 토큰 상한 탓인지 알 수 없었다.
- 답(`LlmReply`)에 **조각 수**(라이브러리가 넘긴 조각, 끝 조각 포함)와 **종료 사유**(`finish_reason`)를 — 실패한 답에도.
- **조각이 온 뒤의 멈춤**은 받은 글이 없어도 시간 초과가 아니다 — 같은 질문으로 한 번 더(트레이스 메모 `조각 N개 뒤 끊김(받은 글 없음)`). 조각도 없이
  났으면 지금처럼 시간 초과(같은 상한을 또 기다리지 않는다). 받은 글이 있으면 전처럼 읽어 보고 온전하면 쓴다.
- **빈 응답**은 형식 오류가 아니다 — 사유를 붙인 재질문이 아니라 같은 질문·같은 형식으로 한 번 더. 종료 사유가 토큰 상한(`length`)이면 같은 질문도 같은
  상한에 걸리니 다시 안 묻고 `빈 응답(조각 N개, 종료 사유 length)`을 적는다.
- **판정 역할의 유휴 상한** 기본 170초 — 게이트웨이 유휴 끊김(~180초, 10-08) 바로 아래(라이브러리 기본 120초에 끊겼다). 역할 설정에 적으면 그 값이 이긴다.
- **판정 프롬프트의 사슬 중간 홉 접기**(사람 결정 10-16): 고정 증거(사슬)는 예산 축소 밖이라 걷기가 모든 행에서 돌며 판정 프롬프트가 16.7~24K였다.
  판정 턴에서는 대상 키(`t-1`)와 멈춘 홉을 뺀 사슬의 본문을 접는다 — 행 상태·단일값 비교식 줄은 걷기 표에 있고, `- id | 출처 | 요약` 줄이 남아 인용할 수
  있다. 리드 턴은 그대로. 실패는 크기와 무관했으니(사람 확인) 이건 곁고침이다. t-0 배지 응답을 대상 행만 남기는 것, 멈춘 홉을 요약 머리 + 몇 행으로
  줄이는 것은 이번에 안 했다(본문 모양을 바꾼다).
- 테스트 먼저(RED 5 → GREEN; 조각 수는 라이브러리가 끝 조각까지 넘겨 SSE 조각 수보다 하나 많다 — 단정을 그 뜻으로). 스윕 +9(861), 앵커 재지정 1.

#### R3-5c ③ (10-16) ✅ — 인용한 코드 증거의 레포가 component의 레포와 다르면 caveat

- 측정 #12b P1-4: 서술은 배치 레포의 `<요약 처리기>`인데 component가 processor였고, 서비스 이름이라 검증을 지났다. c-9가 근거로 인용한 t-11은
  `code.read service=<배치 서비스>`였다(사람 확인: 둘은 다른 레포).
- verify가 클래스 이름 번역(R3-3 ⑤) 뒤에 `caveat_code_repos`를 건다: component(서비스)의 근거로 인용한 **코드 증거**(`code.*`)를 만든 태스크의 `repo`·
  `service` 인자로 그 레포를 정하고, component 서비스의 레포와 다르면 `component <서비스>(레포 <r1>)의 근거로 인용한 <증거>은 레포 <r2>의 코드다 — 그 레포의
  서비스 <…>도 후보`. component는 안 바꾼다(코드는 사실만 적는다), 검증 문제도 아니다. 인자가 없는 코드 증거(레포 하나)와 코드 아닌 증거는 말하지 않는다.
- 측정판: 이 판정은 LLM 판정 턴 뒤라 `case walk`로는 안 보인다 — 단위 테스트(verify 노드 포함)로 잰다.
- 테스트 먼저(RED → GREEN). 스윕 +4(865).

#### R3-5d ①-a (10-19) ✅ — 레포 가르기는 모든 홉에, 값 없는 홉의 멈춤 문구

- 측정 #13 고침 1의 원인은 걷기 쪽이다: 키 선언으로 레포를 가르는 일(`branches`)이 **나쁜 홉에서만** 돌았다. 정상 홉의 쓴 쪽은 두 레포의 서비스 전부가
  후보로 실렸고, 판정 번역(`translate_classes`)은 홉의 후보를 "가른 결과"로 믿어 첫 것(`<수집기>`)을 고르고 "레포를 …가 공유"라고 적었다(거짓).
- `split(writer, template, walking)`이 가르기 하나를 모든 홉에 적용한다 — 정상 홉의 쓴 쪽 칸·후보·주 줄이 같은 근거를 갖는다(걷지는 않는다). 못 가르면
  주 줄 꼬리가 걸을 때 `둘 다 걷는다`, 정상 홉이면 `둘 다 후보`. 같은 주 줄은 한 번만. 번역의 "공유 vs 못 가름" 구분은 ①-b.
- 추가분 4: 키가 없거나(`없음`) 컬렉션·값이 0행인 홉에서 멈추면 `키가 없다 — K` / `0행 — K(값이 비어 쓴 쪽을 알 수 없다)` — "값에 인덱스의 클래스 이름이
  없다"는 값이 있을 때의 말이다. 다음 칸은 셋 다 `code.uses`(그 키를 누가 쓰나).
- 보드: chain-empty의 `alarm:palette | PaletteLoader [dt-core(서비스 3개 공유)] | 정상 …`과 주 줄 `PaletteLoader는 레포 2곳(api, dt-core(서비스 3개 공유))에
  있다 — alarm:palette을 선언한 dt-core(서비스 3개 공유)로 골랐다`가 SourceCollector 주 줄 앞에 선다. 측정판 테스트의 기대값도 그렇게.
- 테스트 먼저(RED 5 → GREEN; 옛 문구를 단정하던 걷기 테스트 셋은 새 문구로). 스윕 +5(870), 앵커 재지정 5.

#### R3-5d ①-b (10-19) ✅ — 번역의 공유/못 가름, 연결 확인에 걷기 키, 걷기와 어긋남 caveat, 후보의 토픽

- 고침 1(번역): 후보의 레포가 하나면 "레포를 …가 공유 — 첫 것, 전부 후보", 둘 이상이면 "…에 다 있다 — 못 가른다, 전부 후보"(서비스→레포 지도로;
  지도가 없으면 전처럼 걷기의 후보만 공유로). ①-a가 정상 홉도 갈라 두니 c-9형은 가른 레포의 서비스가 후보로 오고, 못 가른 것은 그렇게 적힌다.
- 고침 2(연결 확인): 걷기 홉 표의 키는 걷기가 대상 키에서 이은 것이라 연결된 것으로 — 그 키를 인용한 최상위는 상한에 안 걸린다.
- 고침 4(걷기와 어긋남): 최상위 component(서비스)가 걷기가 멈춘 홉의 쓴 쪽 서비스가 아니면 caveat `판정의 component X는 걷기가 멈춘 자리(<키>, 쓴 쪽 Y
  [서비스들])의 서비스가 아니다 — <서비스들>도 후보`, 걷기가 정상으로 본 홉의 쓴 쪽이면 `(걷기는 <키>을 정상으로 봤다 — 그 쓴 쪽이 X)`. 걷기가 그 클래스의
  입력까지 본 멈춤(`입력…`)에서만 — 쓴 쪽을 모르거나 상한에 걸린 걷기, `external`은 밖. component는 안 바꾼다.
- 추가분 5(후보의 토픽, 사람 결정 10-19): 이 케이스에 나온 토픽(kafka 읽기 태스크의 `topic`)과 **완전 일치**하는 component는 허용(최상위도). 서비스도
  토픽도 아닌 **후보**는 되묻지 않고 그 후보만 빼고 `후보 제외(서비스도 이 케이스의 토픽도 아닌 component): …` — 최상위·기여 요인은 전처럼 재작성.
  옛 테스트 둘(후보의 외부 이름이 재작성·강등을 부르던 것)은 그 규칙대로 기대값을 바꿨다.
- 측정판: 판정 뒤의 검증이라 `case walk`로는 안 보인다 — 단위 테스트(verify 노드 포함).
- 테스트 먼저(RED 4 → GREEN). 스윕 +9(879).

#### R3-5d ② (10-19) ✅ — `length`도 1회 다시, usage, 트레이스 머리의 턴 줄

- 측정 #13 추가분 1: `length`는 고정 상한이 아니었다 — 같은 판정 질문 재전송 7번 전부 stop(출력 3.1K~22.5K 토큰), 판정 20번 중 2번만 length(생각 폭주).
  R3-5c ②의 "토큰 상한이면 다시 안 묻는다"를 되돌린다 — 빈 응답은 종료 사유와 무관하게 같은 질문으로 한 번 더, 사유는 오류 문구에 남는다.
- usage(사람 확인 10-19): 게이트웨이는 `stream_options` 없이도 마지막 조각 하나에 usage를 싣고 langchain-openai가 `usage_metadata`로 옮긴다 — 요청은
  그대로, 어댑터가 스트림 조각·비스트림 응답의 `usage_metadata`만 읽어 `LlmReply.input_tokens`·`output_tokens`에 둔다(0이면 모른다 — 끊긴 스트림엔 없다,
  생각 토큰 구분도 없다).
- 트레이스 머리에 턴 줄 — 성공한 턴도: `턴: 조각 N · 종료 <사유> · 토큰 입력 I · 출력 O`(토큰을 모르면 `토큰 모름`, 셋 다 모르면 줄 없음). 리드가 트레이서에
  넘기는 열째 위치 인자(`stats`)다. `case trace` 요약 머리줄에도 같은 글이 붙는다.
- 테스트 먼저(RED → GREEN; 가짜 게이트웨이가 마지막 조각·비스트림 응답에 `usage`를 싣는다). 스윕 +8(887), 재지정 1(length 사례는 "빈 응답을 다시
  안 묻는다"로).

#### R3-5d ③ (10-19) ✅ — 상속: 부모 클래스의 자원과 파일

- 측정 #13 추가분 3: `code.resources`가 부모 `_run`의 읽기를 하위 클래스에 안 붙여 `<BMS 배지>` 5종이 "인덱스 자원이 자기 출력뿐"이었고, 단일값 검사 범위에
  부모 믹스인 파일이 없었다(믹스인 셋, 상속 38파일).
- 인덱스는 처음부터(6a) `inherits` 엣지를 저장한다 — **`code graph` 재생성 불필요.** `query.ancestors`가 그 엣지를 끝까지(가까운 것부터, 순환은 한 번만)
  따라가고, `resources_lines`가 부모들의 멤버 자원까지 센다(자기 것이 앞; 줄의 메서드 자리가 부모의 것이라 어느 부모인지 보인다) + 둘째 줄
  `부모 클래스의 자원 포함: <부모 qualname들>`. 걷기의 읽는 메서드 자리(`reader_at`)도 그 줄을 따라 부모 파일로 간다.
- 단일값 검사(`filter_lines`)의 범위 = 클래스 파일 + **부모 클래스 파일들** + 이은 컴포넌트 클래스 파일. 부모의 `_run`이 부르는 `get("X")`도 링크다.
- 측정판: `DomainBuilder`가 읽기를 부모 `LineReader`(`common/readers.py`)의 `_run`에서 받고 쓰기만 자기 것이다 — 이 수정 없이는 chain-* 걷기가 거기서
  "인덱스 자원 0"으로 멈춘다(측정판 걷기 테스트 넷이 그걸 잰다).
- 테스트 먼저(RED → GREEN). 스윕 +6(893).

#### R3-5d ④-a (10-19) ✅ — Kafka 포인터 읽기: 포트·stub·실어댑터·등재·증거는 세기만

- 측정 #13 추가분 2(사람 결정 10-19): 처리기가 쓴 키 값의 `metadata.source`(토픽·파티션·오프셋)가 그 키를 만든 메시지 **한 건**을 가리킨다(법인 둘
  122/122키), 보존 범위 밖 2개가 둘 다 진짜 원인 자리. `tail`은 끝에서 몇 건이라 그 메시지가 아니다.
- 포트 `KafkaInspectorPort.message_at(topic, partition, offset)` — `assign` 뒤 `seek` 한 건, 그룹 미참여·커밋 없음. 범위 밖(앞은 지워진 것, 뒤는 아직
  없는 것)과 압축·삭제로 빈 오프셋(seek이 다음 레코드를 준다)은 `found=False`에 `note`(사실이지 실패가 아니다), 범위 안인데 빈 응답 셋이면 실패(모른다).
  이름이 `fetch`가 아닌 이유: `tests/domain/test_ports.py`의 WRITE_VERBS(레포 동사)가 막는다.
- stub: 같은 모양. 토픽 시드는 메시지 목록(오프셋 = 차례, 파티션 0 하나)이거나 `{"begin": n, "messages": […]}`(보존이 n부터) — 측정판이 "키를 만든
  메시지가 토픽에 없다"를 심는 자리.
- 등재 `kafka.message_at`(필수 `topic`·`partition`·`offset`) + `SUMMARY_ONLY`: 실행기가 원본은 들고(걷기가 행을 본다) 증거의 요약 줄·본문은
  `<토픽>[<파티션>]@<오프셋> — 있음 · [rows: 행 N · 필드 M · 모든 행이 같은 값: …] · K바이트 · 보존 b~e` / `… — 없음 · <note>` 한 줄뿐이다(메시지는
  10.4MB까지 — 세기만). 리드의 읽기 목록에는 없다(`briefing._WALK_READS`) — 오프셋을 옮겨 적게 하면 그 수의 전사 실수를 검증하게 된다(recompute의
  `expect`와 같은 이유); 걷기 홉 표와 그 증거로 받는다.
- 걷기·입구·발행 선언·측정판은 ④-b.
- 테스트 먼저(RED 8 → GREEN; 목록 테스트는 action이 없을 때 당연히 통과라 스윕 변이로 효력을 봤다). 스윕 +12(905).

#### R3-5d ④-b (10-19) ✅ — 걷기의 메시지 포인터 홉, 발행 선언, 측정판

- 걷기: 걸은 클래스를 댄 키 값의 포인터(`TargetPick.pointer` / 아래 홉은 그 키 값에서 `pointer_of`)가 있으면 `kafka.message_at` 한 건을 그 클래스의
  입력으로 읽는다 — 표 한 행(`<토픽>[<파티션>]@<오프셋>`, kind `message`, 쓴 쪽 칸은 `발행 선언: <서비스들>` 또는 `발행 선언 없음(우리 밖)`). 값 판정은
  키 값과 하나(`status_of` — 봉투 없는 목록은 맨 위 목록), 단일값 판정도 하나(`judged` — 키 값 블록을 함수로 뺐다). 정상이면 읽은 입력으로 세어
  `입력이 다 정상 — X`(메시지 홉 포함), 비었으면 `입력 메시지가 나쁘다 — X의 <포인터>(<발행 선언>)`, 보존 범위 밖·압축 구멍이면 `키를 만든 메시지가 토픽에
  없다 — X의 <포인터>(보존 범위 b~e · <발행 선언>)`(나쁨 — 키 없음과 같은 종류), 읽기 실패면 `입력을 다 못 봤다 — X(읽기 실패 <포인터>)`. 포인터가 없고
  읽은 입력도 없으면 `입력을 모른다 — X(… · 포인터 없음)` — 토픽을 짐작하지 않는다(사람 결정 10-19). 발행 쪽으로는 걷지 않는다.
- 다음 칸: 나쁨이면 그 메시지를 받는 클래스 본문(메시지만 읽은 클래스는 읽는 메서드 줄이 없어 본문) → 이은 컴포넌트 → `kafka.tail <토픽>`; 없음이면
  `kafka.tail`이 먼저. 단일값 비교식이 잡히면 그 줄의 함수가 맨 앞(③과 같다).
- 포인터의 필드 이름은 `topic`·`partition`·`offset`으로 **가정**(값 안 문서 목록 밖의 객체, 숫자 문자열 허용) — 사내 실제 이름이 다르면 "포인터 없음"이
  뜬다 → 측정 #15에서 확인할 것. 입구(후보 읽기의 전체 값)와 `--key`가 같은 함수로 적는다.
- 발행 쪽: `flow.producing_map`(토픽 → `produces` 엣지 중 config 출처의 서비스) → `EngineDeps.topic_producers` — `case walk`·`case investigate` 둘 다
  넘긴다. verify의 어긋남 caveat는 메시지 홉이 멈춘 자리면 `(<포인터>, 발행 선언: …)`로 적고 발행 서비스를 후보로.
- 측정판 변형 셋(`message-empty`·`message-gone`·`message-blank`): 원천 묶음 키 값에 `metadata.source`, stub 토픽 시드에 포인터 메시지(gone은 발행
  선언이 있는 가공 토픽의 `begin: 100` 앞). `RowParser`의 비교식은 `ws != '-'`로(메시지 행의 단일값 자리). 다른 변형엔 포인터가 없어 정답 표가 그대로이고,
  포인터 없는 "모른다" 멈춤 둘(chain-empty·chain-objects)에 ` · 포인터 없음`이 붙는다.
- 테스트 먼저(RED → GREEN). 스윕 +18(923).

#### R3-5d ⑤ (10-19) ✅ — 결함 아님(`not_a_defect`)은 걷기가 지킨다

- 측정 #13 추가분 6: 판정 유형에 "결함 아님"이 없었다 — 정상 공백(비어 있는 것이 그 코드의 의도된 결과)을 `inconclusive`나 상류 탓으로 적었다. 사람 결정
  10-19 (3): "증거 id 하나 이상"은 모든 판정이 지나 구분력이 없다 → (a)~(d).
- 어휘: `VerdictType`·`ConcludeReply`에 `not_a_defect`. 원인이 없는 판정이라 `root_cause`가 없고(있으면 모델이 거부 — 리드면 수리 재시도) 근거는 새 필드
  `basis`(증거 id 목록)에. 리드 어휘는 `basis`가 비면 거부한다.
- verify(`not_a_defect_problems`, 대본 경로는 밖): (a) `walk.stopped`가 `입력이 다 정상`(포인터 메시지 홉 포함) (b) 홉 표에 상태가 `나쁨`으로 시작하는 행 없음
  (단일값이 거르는 줄에 걸린 것 — `빈 배열`·`0행` 홉은 아니다: `<ATR 배지>`형이 (a)(b)를 지나는 것이 사람 결정의 전제) (c) `basis`가 멈춘 클래스의 코드 증거
  (`code.resources name=<클래스>` 또는 칸의 `code.read`)와 그 클래스의 비지 않은 입력 증거(멈춘 홉의 자식 중 `정상`)를 **함께** 인용 — 하나라도 아니면 되묻고,
  재작성 뒤에도면 `inconclusive`(low)로 강등(근거 없는 "정상"을 내보내지 않는다). `basis`의 없는 id는 인용 검사에, 태스크 id는 인용 정리에 같이 든다.
  (d) 지났으면 확신 상한 medium + caveat(걷기는 나열된 입력과 메시지 한 건만 봤다 — 조인으로 거르는 처리기는 못 본다, P1-5).
- 프롬프트: 유형 목록에 `not_a_defect`(결함 아님 — 정상 공백)와 조건 한 줄, 예시의 `basis`는 **빈 목록**(자리표시 문장을 두면 다른 판정도 베껴 "없는 id"가 된다).
- 보고서·벤치는 이 리포에 없다(12b 범위) — 진단 줄은 유형을 그대로 찍는다.
- 테스트 먼저(RED → GREEN). 스윕 +15(938).

### 측정 #14·#15(10-19)와 R3-5e — 고침 여덟

결과·사람 결정·구현자 제안(동의)은 [review-12a-4.md](review-12a-4.md)와 계획 문서 R3-5e.

#### R3-5e ① (10-19) ✅ — 사이트가 덮은 같은 토픽 값의 둘째 행도 그 관계로 config 엣지

- 측정 #15 P0-1: 발행 선언 16행 전부 "없음(우리 밖)". 사내 사이트 층은 소비 토픽과 발행 토픽을 **같은 값**으로 덮고 GBM 층엔 그 값이 없다 —
  `flow.apply_site`가 첫 행(소비 key_path)으로 노드를 만든 뒤 둘째 행(발행 key_path)은 `노드가 이미 있다 → continue`로 엣지 없이 넘어갔다. 측정판은 토픽을
  사이트 층이 안 덮어(GBM 층의 config `produces` 엣지로) 못 잡았다.
- 고침: 같은 값을 다른 key_path로 또 만나면 노드는 하나, 엣지는 **그 행의 관계로** 더 단다. 같은 (출발, 도착, 관계)의 config 엣지는 한 번 — 도착은 바뀐
  이름으로 견줘 GBM 노드를 이름만 바꾼 자리(그 엣지가 따라온다)에 또 안 붙고, 두 번 입혀도 같다.
- 측정판: gumi 층이 감사 토픽을 소비(`topic3`)·발행(`topic2`) 같은 값으로 덮고(GBM 층엔 없다 — `code graph`가 `gumi 덮은 값 3`), message-gone의 포인터가
  그 토픽의 보존 앞을 가리킨다 → `case walk`의 메시지 홉 행이 `발행 선언: batch, processor, sink`(사이트 행에서). 코드에 안 나오는 config 이름이라 흐름
  요약의 "config에만 있는 이름"이 하나 는다(테스트 기대값 1 → 2).
- 테스트 먼저(RED 3 → GREEN). 스윕 +3(941).

#### R3-5e ② (10-19) ✅ — 진입에서 호출 그래프로 닿는 부모 메서드의 자원만

- 측정 #15 P0-2: ③이 부모 멤버 자원을 전부 붙이니 다른 자식만 부르는 믹스인 메서드의 `<근무일 키>` 읽기가 홉 29/33에 실렸고(그 메서드를 부르는 파일은
  75개 중 6개) 한 법인의 정상 배지에 가짜 멈춤 `키가 없다 — <근무일 키>`가 났다.
- `query.reachable_members`: 진입 = 자기 메서드 전부 + 부모 메서드 중 `calls` 엣지가 하나도 안 들어오는 것(프레임워크가 부르는 `_run` — 사람 동의: 토폴로지에
  진입 이름을 적게 하지 않는다). 거기서 `calls`(exact·candidate — 템플릿 메서드의 `self.handle()`은 하위 클래스들로 candidate)로 닿는 부모 메서드만, 이
  클래스와 부모들의 메서드 안에서. `resources_lines`는 자기 메서드 + 닿은 부모 메서드의 자원만 세고 둘째 줄에 ` · 진입에서 안 닿은 부모 메서드 N개 뺌`.
  `filter_lines`의 범위도 닿은 부모 메서드의 파일만(P0-3의 절반 — 안 부르는 믹스인의 `get(<변수>)`가 "못 이음"으로 세어지던 것).
- 측정판: `DomainBuilder(LineReader)`는 그대로(부모 `_run`은 호출 없음 → 진입). 단위 픽스처에 다른 자식만 부르는 부모 메서드(`workday`)와 다른 자식만 부르는
  믹스인(`Audit`)을 더했다.
- 테스트 먼저(RED → GREEN). 스윕 +4(945), ③ 사례 셋 재지정.

#### R3-5e ③ (10-19) ✅ — `get(<변수>)`를 인자 기본값 리터럴로 잇는다

- 측정 #15 P0-3: 부모 파일의 `get(<변수>)` 둘이 "못 이음 — 변수"로 세어져 N/N 대조에도 `미확인` 59행, `입력을 다 못 봤다(일부만 검사)` 6건(정상 배지 3).
- `deployed_code.default_links`(AST): 변수가 그 호출을 품은 함수의 **인자**이고 기본값이 문자열 리터럴이면, 범위 파일 안의 같은 이름 호출들이 그 인자를
  안 넘기면 기본값, 리터럴을 넘기면 그 리터럴(전부 같은 하나일 때만), 넘긴 것이 또 그런 인자면 한 단계 더(깊이 3). 변수·식을 넘기거나 값이 갈리면 못
  잇는다(지금처럼). 실행이 아니라 AST 사실이다. `filter_lines`는 이은 리터럴을 컴포넌트 이름에 더하고(그 클래스 파일이 범위에 든다) 남은 변수만 못 이음.
- 테스트 먼저(RED → GREEN). 스윕 +4(949), 옛 `unlinked` 줄의 사례 하나 재지정.

#### R3-5e ④ (10-19) ✅ — 잘린 인용은 되묻지 않고 코드가 caveat

- 측정 #15 P0-4: verify 규칙 2("잘린 표본을 인용했으면 caveat에 그 id")로 여섯 번 되물었고, c-2는 맞는 첫 답(external, 원천 토픽)을 버린 뒤
  두 번이 length로 죽었다. 사실을 적는 일은 리드에게 되물을 일이 아니라 코드가 할 일이다.
- `nodes.caveat_truncated`: 다리·`basis`가 인용한 잘린 표본(`complete=False`) 중 caveat에 아직 없는 id마다 `잘린 표본 <id>을 인용했다 — 그
  표본으로는 '없다'를 단정할 수 없다`를 **코드가** 단다(토큰 경계 `_id_mentioned` 그대로). verify 노드가 검사 전에 거치므로 되묻지 않고 첫 답을
  쓰며, 강등돼도 caveat는 남는다. `verify_verdict`에서 규칙 2와 `incomplete` 인자를 뺐다.
- 테스트 먼저(RED → GREEN). 스윕 +3(952), 옛 규칙 2의 사례 둘 재지정.

#### R3-5e ⑤ (10-19) ✅ — 조각 메타데이터는 비지 않은 값만 덮는다

- 측정 #15 P1-6: 리드 턴 종료 사유 30/30 "모름" — `_once`가 조각마다 `response_metadata`를 통째로 덮어, 끝 표시 뒤에 오는 조각(usage만 실은 것
  등)의 비어 있지 않은 메타데이터(langchain-openai가 조각마다 붙이는 값)가 `finish_reason`을 지웠다. 리드는 max_tokens 1500이라 `length`를 알아야 한다.
- `llm_chat_model.merge_metadata`: 비지 않은 값만 덮는다(마지막 비지 않은 종료 사유가 남는다). 가짜 게이트웨이는 usage를 끝 표시 **뒤** 본문 없는
  뒷조각으로 보낸다 — 그 모양에서 옛 코드가 종료 사유·모델 이름을 잃는 것을 RED로 먼저 봤다. 사내 게이트웨이가 usage를 어느 조각에 싣는지는 사람
  확인(10-19 "마지막 조각")뿐이라 어느 모양이든 같은 결과가 되게 했다.
- 테스트 먼저(RED → GREEN). 스윕 +2(954).

#### R3-5e ⑥ (10-19) ✅ — 레포 이름 번역 · 못 본 멈춤 뒤의 확신 상한 · 메시지 읽기 시간

- P1-7: `translate_classes`가 **레포 이름**(레포 지도의 값 — 서비스가 곧 레포면 제외)과 홉 표의 쓴 쪽 글자 `<레포>(서비스 N개 공유)`(걷기 홉의
  `service`·`candidates`)도 그 레포의 서비스 전부 후보로 — 첫 것으로 바꾸고 caveat `component X는 서비스가 아니라 레포 — 그 레포의 서비스 Y로
  바꿨다 (레포를 …가 공유 — 첫 것, 전부 후보)`. 측정 #15 c-4(최상위 강등)·c-7(후보 제외)의 모양.
- P1-8: `cap_unseen_stop` — 걷기가 멈춘 자리를 못 본 멈춤(키가 없다·입력을 모른다(포인터 없음)·입력을 다 못 봤다(읽기 실패)·자원을 못 읽었다·
  깊이/읽기/초 상한) 뒤의 high → medium + caveat `걷기가 멈춘 자리를 못 봤다 — <멈춤>; 확신 상한 medium`. 연결 상한과 같은 모양(되묻지 않는다).
  본 멈춤(다 정상·메시지가 나쁘다·토픽에 없다·쓴 쪽을 모른다/0행)은 밖. 대본 경로는 안 건다.
- 메모: 걷기의 30초 상한에서 `kafka.message_at` 읽기에 쓴 시간을 뺀다(`aside`) — 읽기 수 상한과 `Walk.seconds`(실제 시간)는 그대로.
- 테스트 먼저(RED → GREEN). 스윕 +6(960), 옛 사례 둘(시간 상한·번역의 걷기 후보) 재지정. **R3-5e 끝** — 다음은 측정 #16 브리프(`code graph` 재생성 불필요).

### 측정 #16(10-20)과 R3-5f

측정 #16(걷기 36·LLM 15): ②·④·⑤·⑥ 작동, `not_a_defect` 1/15, length 2/18. 틀린 것 셋 — 발행 선언이 `<처리기>` 5개로 잘못(P0-b), `default_links`가 실코드
모양에서 `{}`(P0-3), 부모 메서드의 `self.<속성>` 키가 다른 하위 클래스 값으로(P0-c). 원인·결정은 리뷰 문서 "측정 #16 결과"와 계획 문서 R3-5f.

#### R3-5f ① (10-20) ✅ — 사이트 행의 정체는 (종류, key_path, 서비스): base 있는 행만 이름을 바꾼다

- 사람 답(10-20): 사내 사이트 행 17개는 전부 base 없음(GBM 그래프에 토픽 노드 0). `…producer.topic.default_topic`에 처리기·배치의 데이터 토픽 행과 수집기의
  원천 토픽 행이 차례로 와서, key_path로 노드를 찾던 `apply_site`가 데이터 토픽 노드의 이름을 원천 토픽으로 바꿨다 — 발행 선언 "처리기 5개", 수집기 없음,
  데이터 토픽 노드 사라짐. 결정: base 없는 행은 만들거나 붙이기만, 이름 바꾸기는 하지 않는다.
- `flow.apply_site`: `base`가 있는 행만 **그 값의 노드**를(key_path가 아니라) 이름 바꾸고(`by_label`), 사이트 값이 이미 다른 노드면 옛 노드를 빼고 엣지를
  옮긴다(id가 둘인 노드를 안 만든다). base 없는 행은 새 노드 또는 기존 노드에 config 엣지만. `flow.site_rows`(순수 함수, `site_overrides`가 쓴다): 서비스마다
  그 서비스의 GBM 값과 견주고 base가 갈리면 행을 나눈다 — key_path 하나에 GBM 값 하나로 견주면 같은 key_path를 다른 값으로 쓰는 두 레포 중 한쪽이 덮지
  않았는데도 덮은 행이 됐다.
- 측정판: dt-api의 gumi 층이 dt-core와 같은 key_path(`producer.topic.topic2`)로 사이트 전용 토픽 `gumi.api.audit`를 선언한다 — 옛 코드에서는 이 행이
  `gumi.alarm.audit` 노드 이름을 바꿔 보드의 message-gone 홉이 `발행 선언 없음(우리 밖)`이 됐다(RED). `code graph`의 gumi 덮은 값 3 → 4.
- 테스트 먼저(RED → GREEN). 스윕 +4(964), 옛 앵커 넷(rename 둘·`site_overrides` 둘) 재지정. **측정 #17 전에 `code graph` 재생성 필요**(`sites/<fct>.json`을
  다시 쓴다).

#### R3-5f ② (10-20) ✅ — `get(<변수>)`를 이름 단위로 잇는다

- 측정 #16 P0-3(실코드): `default_links`에 `<배치 레포>`의 base.py + 하위 클래스 파일을 넣으면 `{}` — `get(<변수>)`를 품은 부모 함수에는 기본값이 없고 리터럴
  기본값은 재정의(super()로 위치 인자 전달)에 있다. 함수 단위 `resolve`는 부모에서 "기본값 없음"으로 바로 None이었고, 호출을 이름만으로 맞춰 재정의 안의
  `super()._run(rows, shape)`를 재정의 자신의 호출로도 세어 자기 인자로 되돌았다. 못 이음 두 변수 50번씩, `미확인` 50행, `일부만 검사` 11건.
- `default_links.resolve(name, param)`: 같은 이름의 정의들과 호출들을 한 묶음으로 — 호출이 넘긴 값(리터럴, 호출한 쪽의 인자면 그 이름에서 한 단계 더),
  안 넘긴 호출이 쓸 기본값(같은 이름 정의들의 문자열 기본값, 하나일 때만), 호출이 없으면 그 기본값 — 전부 같은 하나여야 잇는다. 재정의가 자기 인자를
  `super()`로 넘기는 것은 호출이 아니라 전달이다. 정의마다 인자 자리가 다르면 못 잇는다. 수신자에 리터럴 `get("…")`이 하나도 없는 범위(뼈대의 `get(<변수>)`뿐)에서는
  `component_names`가 그 변수를 안 세므로(사전 get과 못 가른다), 이은 리터럴이 등록된 컴포넌트면 그 변수도 컴포넌트 변수로 센다.
- 측정판: 보드의 `SourceCollector`가 `MessageJob._run(message, parser)`(기본값 없음, `components.get(parser)`)를 잇고 재정의 `_run(message, parser="row_parser")`가
  super()로 넘긴다 — 옛 코드는 "못 이음 — 변수 parser"라 parsers.py의 `ws != '-'` 비교식을 못 봐 message-blank·source-blank 행이 깨졌다(RED). 단위 fixture에도
  `Based`/`Overrider`와 순수 함수 사례(부르는 쪽 없음·리터럴 넘김·재정의 둘의 기본값이 다름·기본값이 어디에도 없음).
- 테스트 먼저(RED → GREEN). 스윕 +4(968), 옛 앵커 둘 재지정. `code graph` 재생성과 무관(질의 때 스냅샷 AST).

#### R3-5f ③ (10-20) ✅ — 클래스 속성 리터럴은 그 클래스의 것

- 측정 #16 P0-c: 부모 메서드가 `config.get("redis_key", self.<속성>)`으로 키를 고르는데 인덱스가 다른 하위 클래스의 속성 값 키까지 이 클래스 입력으로
  붙였다 — `<배송 처리 클래스>`에 `<ATR 키>`가 붙어 c-10 걷기가 `키가 없다 — <ATR 키>`에서 멈추고 판정이 그걸 근거로 data_loss. 원인: `index._walk_body`가
  클래스 수준 `NAME = "리터럴"`을 모듈의 `string_consts`에 넣고 `attach_resources`가 그것을 모듈 전체의 별칭 표(식별자당 첫 모듈이 이긴다)로 만들어 그
  식별자가 보이는 모든 함수에 붙였다(`via=alias`).
- 인덱스: 클래스 속성 리터럴은 `_Class.attr_consts`(그 클래스의 것). `self.<속성>`을 읽는 메서드에는 그 속성을 정의한 **가족**(자기·조상·후손) 클래스마다
  그 리터럴의 이름을 `attr:<속성>:<클래스>`로 붙인다(`attr_literals`·`_self_reads`). 질의(`resources_lines`): 질의 클래스의 MRO에서 **가장 가까운 정의**의 것만
  남기고, MRO에 리터럴이 없으면 `self.<속성>: 이 클래스와 부모에 그 속성의 리터럴이 없다 — 못 이음(값을 가진 하위 클래스: …)` 한 줄(입력으로 안 센다). 걷기는
  `code.resources` 줄을 읽으므로 그대로 따라온다.
- 측정판: 보드 `batch/keyed.py` — `KeyedJob._run`이 `self.cfg.get("redis_key", self.redis_key)`, `PaletteSync`(alarm:palette)·`FeedRefSync`(feed:ref). 옛 인덱스는
  마지막 속성(feed:ref)을 부모에 박아 `code resources PaletteSync`가 feed:ref를 보였다(RED).
- 테스트 먼저(RED → GREEN). 스윕 +4(972). **측정 #17 전에 `code graph` 재생성 필요**(인덱스 자원이 바뀐다 — ①과 같은 이유로 한 번이면 된다).

#### R3-5f ④ (10-20) ✅ — length 뒤 재질문에 "짧게" 한 줄

- 측정 #16: 판정 호출 18번 중 length 2 + 유휴 1(c-14는 두 번 다 실패 → degraded), 성공 출력 3.1K~10.6K. 사람 결정 (2)는 답이 없어 구현자 제안을 기본값으로
  — 판정 역할 `max_tokens`는 동결(상한을 둬도 끊긴 답이기는 마찬가지), 대신 length 뒤 재질문에 답의 모양을 말한다.
- `lead.brief_prompt`: `## 짧게 — 앞의 답이 길이 상한에서 끊겼다. 같은 형식으로, 서술은 핵심 몇 문장으로 짧게, 후보(alternates)는 둘 이내로 내라`를 **맨 뒤에**.
  빈 긴 답(같은 질문 재전송)에도, 깨진 긴 답(사유 재질문 `## 다시`)에도 붙는다. `stop`·시간 초과 뒤에는 안 붙는다.
- 테스트 먼저(RED → GREEN). 스윕 +2(974), 옛 앵커 하나(호출 실패 재시도의 스키마) 재지정. **R3-5f 끝** — 다음은 측정 #17 브리프(`code graph` 재생성 **필요**).

### 측정 #17(10-20)과 R3-5g

측정 #17(걷기 36·LLM 15): R3-5f ①~④ 전부 작동, `not_a_defect` 1/15, length 5/20. 작은 결함 하나(자원 아닌 리터럴의 자기 속성이 못 이음으로)와
사람 결정 둘(판정 `max_tokens` 16K 시험은 사내 config, P1-5 조인 동결 해제 — 병합식은 pandas `merge`). 원인·결정은 리뷰 문서 "측정 #17 결과"와 계획 문서 R3-5g.

#### R3-5g ① (10-20) ✅ — 속성 리터럴은 자원이 아니어도 정의다

- 측정 #17 작은 결함: `<배송 클래스>` 조회에 `self.<역할 속성>: … 못 이음(값을 가진 하위 클래스: <ATR 클래스>)` — 그 클래스엔 `"material"` 리터럴이 있고
  `<ATR 클래스>`는 형제다. R3-5f ③이 config 이름과 같은 리터럴만 후보로 붙여 자원 아닌 정의가 "없음"으로 보였고, 가족의 후보를 "하위 클래스"라 적었다.
- 인덱스: 클래스 수준 문자열 리터럴 전부를 `Symbol.consts`에(빈 문자열은 자리표시자라 뺀다; JSON 왕복). 질의: MRO에서 그 속성을 **정의한** 가장 가까운
  클래스를 `consts`로 찾고, 그 정의가 자원이면 그 줄, 자원이 아니면 풀린 것(줄 없음), MRO에 정의가 없을 때만 `못 이음(자원 값을 가진 다른 클래스: …)`(자원 아닌 값으로 정의한 형제는 후보가 아니라 거기 안 보인다). `consts`가
  없는 옛 번들은 전처럼 후보 중 가장 가까운 것.
- 측정판: 보드 `KeyedJob._run`이 `self.mode`도 읽고 `PaletteSync.mode = "material"`, 형제 `FeedRefSync.mode = "feed:ref"`(키 이름) — 옛 코드는 PaletteSync 조회에
  `self.mode … 못 이음(값을 가진 하위 클래스: FeedRefSync)`를 냈다(RED).
- 테스트 먼저(RED → GREEN). 스윕 +3(977). **측정 #18 전에 `code graph` 재생성 필요**(심볼에 `consts`가 는다).

#### R3-5g ③ (10-20) ✅ — 메시지 읽기가 한 번 실패하면 그 걷기의 다음 메시지는 안 읽는다

- 측정 #17 메모: kafka 접속 실패는 메시지 한 건에 50~60초이고 걷기 시간 상한 밖(R3-5e ⑥)이라 c-9 걷기가 135초였다.
- `walk`: 한 걷기에서 메시지 읽기가 처음 실패하면 사유(첫 줄 80자)를 들고, 그 뒤 포인터 홉은 `읽기 실패 — 앞 메시지 읽기가 실패해 건너뜀(<사유>)`로만
  적는다 — 읽기 수·증거에 안 세고, 멈춤은 전처럼 `입력을 다 못 봤다`. 접속 실패만 가려내지 않는다(오류 문구 규칙을 두지 않는다) — 한 걷기의 메시지 읽기는
  많아야 몇 건이고, 두 번째도 실패할 확률이 높은 쪽에 베팅한다.
- 테스트 먼저(RED → GREEN). 스윕 +1(978). `code graph`와 무관.

#### R3-5g ④-a (10-20) ✅ — pandas 병합식을 어댑터가 뽑는다

- 사람 결정(10-20): P1-5 조인의 동결을 푼다, 사내 병합식은 pandas `merge`. 비교식(`comparison_pairs`)과 같은 자리에서 **코드가 무엇으로 잇나**를 AST로 —
  `deployed_code.merge_pairs`: `x.merge(y, on=…)`·`pd.merge(x, y, on=…)`, `left_on`/`right_on`(문자열·문자열 목록), `how`(없으면 inner). 키가 변수면 모른다.
- `FilterScan.merges`(`MergeHit`: 경로·줄·본문·왼쪽 필드들·오른쪽 필드들·how) — `filter_lines`가 단일값 범위(클래스 파일 + 닿는 부모 파일 + 이은 컴포넌트
  파일)에서 뽑는다. 걷기는 ④-b에서 쓴다.
- 테스트 먼저(RED → GREEN). 스윕 +3(981). `code graph`와 무관.

#### R3-5g ④-b (10-20) ✅ — 걷기의 조인 검사: 두 입력의 키 값이 겹치는가

- P1-5(동결 해제, 사람 결정 10-20): 코드 비교식이 아니라 양쪽 데이터의 키 차이로만 보이는 거름 — 사내 작업자 배지 5건(원천의 빈 작업대 코드가 기준표에
  없어 inner 병합이 0건, 입력 둘은 각각 정상). 손 규칙 없음: 병합식은 AST 사실(④-a), 겹침은 걷기가 읽은 두 입력의 값.
- `walk.join_check(merges, inputs)`: 병합식마다 왼쪽 키 필드를 가진 행이 있는 입력과 오른쪽 키 필드를 가진 다른 입력의 값 집합(여러 필드면 묶음)을 견줘
  하나도 안 겹치면 짝 없음 — 변수를 따라가지 않는다(필드 이름이 사실). 한쪽이 비었거나 하나라도 겹치면 아니다. 걷기는 한 클래스의 입력을 다 읽은 뒤
  `FilterScan.merges`로 세고, 짝 없는 두 홉을 `나쁨 — 병합 짝 없음: <A>.<f> {…} ↔ <B>.<g> {…} 겹침 0 (<how> 병합) (<파일>:L<줄>) · <원래 요약>`으로 바꾸며,
  읽을 때는 정상이라 안 낸 가지(아는 쓴 쪽)를 그때 낸다. 멈춘 자리가 그 홉이고 쓴 쪽으로 더 못 걸었으면(쓴 쪽 모름·메시지) 사유는 `병합이 0건 — <클래스>: …`,
  첫 칸은 병합 줄(그 클래스의 레포), 그다음은 전처럼 그 입력의 칸(메시지면 `kafka.tail`, 키면 `code.uses`); 쓴 쪽으로 걸었으면 멈춤은 전처럼 그쪽(`입력이 다 정상 —
  <쓴 쪽>` 등)이고 병합은 홉 상태에 남는다. 어느 쪽이 틀렸는지는 걷기가 정하지 않는다 — 두 홉 다 나쁨이고 판단은 리드의 것.
- 측정판: 변형 `join-empty` — `SourceJoiner`(`common/joiner_pd.py`, pandas `merge(left_on="alarm_code", right_on="code", how="inner")`)가 원천 묶음을 쓰고
  이벤트 행의 `alarm_code`가 전부 `''`(쓴 쪽 없음). 정답 표: 두 입력 홉이 `병합 짝 없음`, 멈춤 `병합이 0건 — SourceJoiner: …`, 첫 칸 병합 줄.
- 테스트 먼저(RED → GREEN). 스윕 +4(985). `code graph`와 무관. **R3-5g 끝** — 다음은 측정 #18 브리프(`code graph` 재생성 **필요** — ①).

### R3-5h — 측정 #18 뒤 (10-21)

#### R3-5h ① (10-21) ✅ — 병합 짝 없음은 inner만, 나머지는 주

- 측정 #18 P0-b: `병합 짝 없음 … (left 병합)` 6행이 가짜 나쁨 — left 병합은 겹침 0이어도 왼쪽 행이 남는다(c-1이 `키가 없다` 대신 읽기 15 상한까지 갔다).
  ④-b가 `how`를 안 가렸던 것. 나쁨은 inner(과 남는 쪽이 빈 경우 — 그건 이미 `0행` 홉)만.
- 걷기: inner 아닌 병합의 겹침 0은 사실이라 주(`주:` 줄)로만 — `<클래스>: <짝> 겹침 0 (<how> 병합) — <how> 병합이라 행은 남는다 (<파일>:L<줄>)`. 홉·멈춤은
  그대로. ②가 여기에 채움값 조회를 얹는다.
- 키 필드를 가진 입력 행이 어느 쪽에도 없는 병합식(`join_unmatched`)은 주 `<클래스>: 병합식 <파일>:L<줄>의 키 필드(<f> ↔ <g>)를 가진 입력 행이 <왼쪽·오른쪽·양쪽>에
  없다 — 겹침을 못 센다` — 측정 #18에서 작업자 배지의 병합식이 왜 안 세어졌는지(변환 뒤 이름이 다른가)를 다음 판이 보이게. 읽은 입력이 없으면 이 주는 없다
  ("입력을 모른다"가 말한다).
- 테스트 먼저(RED → GREEN). 스윕 +4(989). `code graph`와 무관.

#### R3-5h ② (10-21) ✅ — 이어진 호출의 채움값을 거르는 줄

- 측정 #18 P0-a: ④가 작업자 배지를 못 잡았다 — 핵심 병합이 outer이고 결과에 바로 이어진 호출이 짝 없는 칸을 `'-'`로 채우며 같은 파일의 비교식(L50)이 그
  값을 거른다. 결과가 비지 않으니 "빈 결과"가 아니라 "짝 없는 행의 그 열이 전부 채움값"이 사실이고, 그것이 비교식과 이어진다.
- 어댑터: 병합식 결과에 바로 붙은 `.<이름>(…)` 중 문자열 인자가 꼭 하나인 것을 `MergeHit.chained`(이름, 그 문자열)로 — 채움값 **후보**다. 호출 이름은
  정하지 않는다(사내 어휘를 안 쓰고, `.to_dict("records")` 같은 흔한 꼬리도 후보가 되지만 그 값이 비교식에 없으면 아무 일도 없다). 문자열 인자가 둘이면 모른다.
- 걷기: inner 아닌 병합의 겹침 0 + 후보가 있으면 채워지는 열(`fill_fields` — 보존 안 되는 쪽 입력의 열: left면 오른쪽, right면 왼쪽, outer면 양쪽; 양쪽 이름이
  같은 키는 합쳐지니 뺀다)을 그 값으로 단일값 조회(`lookup(fields={열: 값})` — 단일값 검사와 같은 조회, 읽기 상한 밖). 거르는 줄이 있을 때만 두 홉
  `나쁨 — 병합 뒤 채움값: <짝> 겹침 0 (<how> 병합) → <how> 병합이라 행은 남고 짝 없는 행의 <열>(<쪽> 열) 값이 <값>(<호출>(<값>)) · 이 값을 거르는 줄 <파일>:L<줄>`,
  멈춤(쓴 쪽으로 더 못 걸었을 때) `병합 뒤 채움값을 거른다 — <클래스>: …`, 칸은 거르는 줄 → 병합 줄 → 입력 칸. 거르는 줄이 없으면 ①의 주뿐.
- 측정판: 변형 `join-outer` — `SourceOuterJoiner`(`common/joiner_outer.py`: outer 병합 → `.pipe(fill_blanks, "-")` → `code`·`alarm_code`가 `'-'`인 행을 거른다).
  정답 표: 두 입력 홉 `병합 뒤 채움값`, 멈춤 `병합 뒤 채움값을 거른다 — SourceOuterJoiner: …`, 첫 칸 거르는 줄, 둘째 칸 병합 줄.
- 테스트 먼저(RED → GREEN). 스윕 +5(994). `code graph`와 무관(인덱스 심볼은 그대로 — 측정판의 새 파일은 그 보드의 `code graph`가 읽는다).

#### R3-5h ③ (10-21) ✅ — 결함 아님의 root_cause를 코드가 basis로

- 측정 #18 P0-c: c-10·c-12(정상 공백)가 두 번 다 `not_a_defect`에 root_cause를 같이 실어 실패 → degraded(`root_cause.component: Field required` →
  `root_cause 없이 basis에`). 지난번엔 둘 다 통과. 수리 재질문이 같은 모양을 또 낸다 — 뜻이 하나인 실수(결함 아님에는 원인이 없고, 거기 적힌 증거 id가
  곧 근거다)라 코드가 옮긴다.
- `ConcludeReply`의 사전 검증(`mode="before"`): `not_a_defect` + root_cause → root_cause의 증거 id(있으면)를 basis 뒤에 붙이고(중복 없이) root_cause를 비운다.
  component가 없는 반쪽 root_cause도 같다. 조용히 고치지 않는다 — caveat `CAUSE_MOVED` 한 줄(코드가 더하는 caveat, `caveat_truncated`와 같은 자리 —
  보고서의 주의 줄에 남는다). 증거 id가 어디에도 없으면 사후 검증이 전처럼 거르고 수리 재시도.
- 테스트 먼저(RED → GREEN). 스윕 +3(997). `code graph`와 무관. **R3-5h 끝** — 다음은 측정 #19 브리프(`code graph` 재생성 **불필요**).

### R3-5i — 측정 #19 뒤 (10-21)

#### R3-5i ① (10-21) ✅ — 양쪽 키 필드를 가진 행이 한 입력에만 있으면 못 센다

- 측정 #19 P0-a: ②가 작업자 배지를 못 셌다 — 오른쪽 키 필드를 왼쪽 입력(기준표)의 전 행이 None으로 가져 `_keyed`가 양쪽에 같은 입력을 대고, 짝은
  `a_ev == b_ev`로 건너뛰고, `join_unmatched`는 양쪽 다 "있다"라 주도 안 남겼다. 진짜 오른쪽은 원천 토픽 메시지인데 열 이름이 변환 함수(camel → snake)를
  거쳐 AST 사실로는 못 잇는다 — 사람 결정(10-21): 이름 규칙 금지, "못 센다 주"까지. 작업자 배지 판정의 정확도는 메시지 홉의 공백값 증거에 달린다.
- `join_unmatched`가 까닭 문장을 돌려준다: 한쪽에 없으면 전처럼 `키 필드(<f> ↔ <g>)를 가진 입력 행이 <쪽>에 없다`, 양쪽을 가진 입력이 하나뿐이면 `… 행이 한
  입력 <라벨>에만 있다(<쪽> 값 전부 None)` — 그 입력에서 한쪽 키 값이 전부 None이면 그 사실도(열은 있으나 비어 있다). 걷기의 주는 `<클래스>: 병합식 <파일>:L<줄>의
  <까닭> — 겹침을 못 센다`.
- 테스트 먼저(RED → GREEN). 스윕 +2(999, 기존 사례 하나 앵커 옮김). `code graph`와 무관.

#### R3-5i ② (10-21) ✅ — basis는 그 케이스 증거 id의 enum, 설명이 붙은 인용은 id만으로

- 측정 #19 P0-c: "없는 id" 되묻기 11회 — basis 원소가 `<id>: <설명>` 문장. 판정 턴 한 번에 분 단위라 뜻이 하나인 실수에 그 값을 치를 이유가 없다.
- 리드: `conclude_schema(증거 id들)` — 판정 턴 스키마의 `basis`와 다리의 `evidence_ids` 항목을 그 케이스 증거 id의 `enum`으로(서버가 스키마를 강제하면
  리드는 그 밖을 못 쓴다; 증거가 없으면 열린 문자열 그대로, 닫힘은 그대로). `ask_json`이 스키마를 인자로 받는다 — 판정 턴만 케이스마다 다르다.
- 노드: `resolve_described_citations` — 인용의 앞 토큰이 그 케이스 증거 id(또는 태스크 id — `resolve_task_citations`가 이어 받는다)이고 뒤에 설명이 붙었으면
  id만으로, caveat `인용 정리: 설명이 붙은 증거 id를 id만으로 바꿨다 — …`. 모르는 id는 그대로 두어 verify가 전처럼 거른다. 두 conclude 경로 다 태스크 id
  정리 앞에 둔다(스키마가 강제되지 않는 경로의 안전망).
- 테스트 먼저(RED → GREEN). 스윕 +5(1004). `code graph`와 무관.

#### R3-5i ③ (10-21) ✅ — config로 푼 이름은 쓰임새로 흐를 때만 자원

- 측정 #19 P0-b: `키가 없다 — <임시 알람 키>` 틀린 사실 2건(`<ATR 케이스>`, #18의 `<배송 케이스>`) — 부모 메서드가 `config.get`으로 이름만 풀고
  `if <명령> and <변수>:` 참거짓에만 쓴다. `key` 표식(`_key_at`: 토큰이 따옴표로 있는 줄)은 쓰임새를 안 봤다.
- 인덱스(`attach_resources`): `key` 표식의 자원은 `_key_flows`가 True일 때만 — 토큰 상수를 푸는 식(`cfg.get("tok")`·`cfg["tok"]`와 그 위에 이어진
  호출·첨자·f-string)의 바로 위가 다른 호출의 인자·return·yield면 자원; 지역 변수 대입이면 그 변수(와 대입·f-string·반복 변수로 번진 이름)가 호출 인자·
  return·self 속성·첨자 대입에 닿을 때만(`_tainted_reaches_sink`, 고정점); 조건식(`if`·`while`·`assert`·비교)뿐이면 아니다. 토큰을 못 찾거나 모르는 모양
  (사전 안 등)이면 자원으로 둔다 — 자원을 잃는 쪽이 더 나쁘다. `alias`·`literal`·`attr` 표식은 그대로.
- 테스트 먼저(RED → GREEN). 스윕 +3(1007). **`code graph` 재생성 필요**(자원 표식이 바뀐다). **R3-5i 끝** — 다음은 측정 #20 브리프.

### R3-5j — 측정 #20 뒤 (10-22)

#### R3-5j ① (10-22) ✅ — None 꼬리는 필드별

- 측정 #20: 작업자 배지의 `못 센다` 주 5/5에 None 꼬리가 없었다 — 키 튜플 전체가 None일 때만 달았는데 오른쪽 3필드 중 하나만 전 행 None이다.
- `join_unmatched`: 한 입력뿐일 때 쪽마다 필드별로 전 행 None인 필드를 모아 `(오른쪽 <f> 값 전부 None)`, 양쪽이면 `(왼쪽 <a>·오른쪽 <b> 값 전부 None)`.
- 테스트 먼저(RED → GREEN). 스윕 +1(1008, R3-5i ① 사례 하나 앵커 옮김). `code graph`와 무관.

#### R3-5j ② (10-22) ✅ — 길이 재질문은 스키마를 두고, 원소 안의 증거 id들로 나눈다

- 측정 #20: "없는 id" 11 → 1, 인용 정리 1 — 둘 다 판정 역할의 `## 짧게` 턴. 깨진 답 뒤 재질문은 스키마를 떼는데(측정 #3의 형식 깨짐) 길이 상한에서 끊긴
  답은 형식 탓이 아니다 — 떼면 R3-5i ②의 증거 id enum이 그 턴에 안 걸린다.
- 리드(`ask_json`): 직전 답이 `length`로 끊겼으면 재질문에 스키마를 그대로 둔다. 형식이 깨진 답 뒤는 전처럼 뗀다(기존 시험 그대로).
- 노드(`resolve_described_citations`): 원소가 id가 아니면 그 안에 **완전일치**로 든 케이스 증거 id들(앞뒤가 식별자 글자가 아니고 뒤의 점은 문장 끝일 때만 —
  `t-1.e10`은 `t-1.e1`이 아니다)로 나눈다; 앞 토큰만의 경우도 여기 든다. 하나도 없으면 태스크 id 머리 규칙, 그다음은 그대로(verify가 거른다). caveat은 전처럼.
- 테스트 먼저(RED → GREEN). 스윕 +2(1010). `code graph`와 무관.

#### R3-5j ③ (10-22) ✅ — 속성으로 푼 토큰도, 받는 함수의 매개변수까지

- 측정 #20: `키가 없다 — <임시 알람 키>` 그대로 — (a) 그 줄의 토큰이 리터럴이 아니라 `self.<속성>`(값은 하위 클래스, `attr:` 표식)이라 R3-5i ③의 검사 밖,
  (b) 리터럴이어도 람다 안 `self.<리셋>(…, <인자>=<변수>)` 키워드 인자라 "호출 인자 = 쓰임새"로 끝났는데 받는 함수 안은 `if <명령> and <인자>:`뿐.
- 인덱스: `_key_flows` → `_flows(fn, resolve, line·token | attr)` — 출발이 토큰 상수거나 그 함수의 `self.<속성>` 읽기 전부(`attr:` 표식도 검사, 하나라도
  흐르면 자원). 호출 인자로 가면 `_arg_sink`: 받는 함수를 `resolve`(자기·조상의 메서드, 같은 모듈 함수)로 풀어 그 매개변수(위치·키워드)의 쓰임새를 같은
  규칙으로 이어 본다 — 깊이 3을 넘거나 못 풀면(저장소 클라이언트·외부 함수·`*args`) 자원. 람다 인자는 싱크가 아니고 그 몸체의 호출을 따로 본다. 속성 출발을
  둘러싼 호출은 config 조회의 기본값 자리(`cfg.get("redis_key", self.<속성>)` — 첫 인자가 문자열 리터럴인 `.get`)면 푸는 호출이고, 속성이 첫 인자면 쓰임새다.
- 따라오는 변화: 부모가 역할 속성을 비교(`self.<역할 속성> == "material"`)에만 쓰면 그 속성은 자원이 아니다 — 부모 조회의 `self.<역할 속성>: … 못 이음(자원
  값을 가진 다른 클래스: …)` 줄(측정 #18 ①)도 사라진다. R3-5g ①의 질의 MRO 논리는 그대로이고, 그 시험 픽스처(`KEYED`)는 `mode`가 호출 인자로 흐르게 바꿨다;
  보드 시험은 부모 조회에 `self.mode` 줄이 없음을 단정한다.
- 테스트 먼저(RED → GREEN). 스윕 +4(1014, R3-5i ③ 사례 둘 앵커 옮김). **`code graph` 재생성 필요**. **R3-5j 끝** — 다음은 측정 #21 브리프.

### R3-5k — 측정 #21 뒤 (10-22)

#### R3-5k ① (10-22) ✅ — 키워드 인자의 값도 받는 함수로

- 측정 #21: 남은 부모 조회 줄의 속성 읽기가 `<매개변수>=self.<역할 속성>` 키워드 인자 — 부모 노드가 `ast.keyword`라 `_flows`가 호출 인자로 못 보고 끝의
  "모르는 모양 → 자원"으로 갔다(`_arg_sink`를 안 불렀다). 버그.
- `_flows`의 부모 표: 키워드 인자의 값 → 그 호출(키워드 노드를 건너뛴다). 그러면 받는 함수의 매개변수를 전처럼 따라간다(`_param_of`는 키워드를 이미 안다).
  `cfg.get("redis_key", default=self.<속성>)` 같은 키워드 기본값도 푸는 호출로 본다.
- **판단: 남은 줄은 남긴다.** 사내 모양은 받는 함수가 값을 `self.<레지스트리>.get("<처리기>").process(…)`로 넘겨 끝내 못 푸는 호출에 닿는다 — "못 풀면
  쓰임새"가 저장소 클라이언트 읽기를 지키는 규칙이라 그대로 둔다. 지우는 길은 레지스트리 풀기(P1-7, 보류).
- 테스트 먼저(RED → GREEN). 스윕 +1(1015). **`code graph` 재생성 필요**.

#### R3-5k ② (10-22) ✅ — 턴의 스키마를 트레이스에

- 측정 #21: `## 짧게` 턴에 json_schema가 갔는지 트레이스로 못 봤다.
- 리드(`ask_json`): 턴 통계에 그 턴에 보낸 답 스키마의 이름 — `schema_label`: 판정이면 `concludereply(증거 id N)`, 액션 턴은 `frame_reply`·`integrate_reply`,
  안 보냈으면 `없음`(형식이 깨진 답 뒤의 재질문).
- 트레이스(`_make_tracer`): `턴:` 줄 끝에 ` · 스키마 <이름>` — `case trace`가 그 줄을 그대로 머리줄로 옮긴다(요약 쪽 변경 없음). 스키마 칸만 있어도 줄이 선다.
- 테스트 먼저(RED → GREEN). 스윕 +3(1018). `code graph`와 무관.

#### R3-5k ③ (10-22) ✅ — 결함 아님의 문자열 basis·caveats

- 측정 #21: `<50V>` 첫 판정이 `root_cause.component/evidence_ids: Field required`로 못 읽혀 재질문 한 번. 그 오류를 내는 답 모양을 여기서 재현해 보니 둘뿐이다
  — basis나 caveats가 목록이 아니라 **문자열 하나**. R3-5h ③의 사전 검증이 그때 손대지 않고 넘겨 root_cause가 남았다.
- `ConcludeReply`의 사전 검증: not_a_defect면 문자열 basis·caveats를 한 원소 목록으로(원소 안의 id는 노드가 나눈다 — R3-5j ②), root_cause는 그래도 옮긴다.
  다른 모양(사전 등)이면 root_cause만 비우고 그 칸의 오류만 남겨 재질문이 그것만 말하게 한다. 실제 모양은 다음 판 트레이스의 날것 응답으로 확인한다.
- 테스트 먼저(RED → GREEN). 스윕 +2(1020). `code graph`와 무관.

#### R3-5k ④ (10-22) ✅ — 판정 턴 A/B 측정 명령 `llm ab`

- 측정 #21 요청: 측정판에서 병합 주 줄을 판정 프롬프트에 넣을 때·뺄 때 작업자 배지의 유형·component가 바뀌는가. 이 컨테이너엔 사내 모델이 없고 측정판의 LLM은
  파일 대역이라 여기서 돌리면 내가 답한 것이 된다 — 사내 모델의 반응이 아니다. 측정판엔 그 주의 모양(`… 한 입력에만 있다`)도 없다. 그래서 사람이 사내에서
  돌릴 명령을 만든다(계획의 `tools/` 대신 `llm check` 옆 — 역할 LLM 배선·config·시계를 같이 쓴다).
- `python -m src llm ab <판정 트레이스 파일> [--runs N] [--dry-run]`: `case investigate --trace`가 쓴 판정 턴 파일의 `## 물어본 것`을 꺼내(`conclude_ab.prompt_of`),
  걷기의 병합 주 두 꼴(`… 병합이라 행은 남는다 …`, `… — 겹침을 못 센다`)만 뺀 판을 만들고(`strip_join_notes` — 다른 주·홉 표·증거는 그대로), 판정 역할 LLM에
  A(그대로)·B(뺀 것)를 회차마다 번갈아 묻는다(`run_ab`; 판정 스키마는 실제 판정 턴과 같게 그 프롬프트에 보인 증거 id enum). 줄마다 `유형 · component · 확신`,
  못 읽은 답은 사유만(답의 발췌는 자른다 — 증거 본문이 섞일 수 있다), 끝에 판마다 `유형 · component`별 수. 병합 주가 없으면 묻지 않고 1, `--dry-run`은 뺄 줄만.
- 시험이 병합 주를 **실제 걷기 출력**으로 만든다 — 걷기 문구가 바뀌면 시험이 깨져 도구가 같이 움직인다. 여기서 echo 모델 config로 같은 명령을 셸에서 돌려 봤다
  (뺀 줄 1, A1·B1 `못 읽음 — … JSON으로 읽을 수 없다`, 요약 두 줄).
- 테스트 먼저(RED → GREEN). 스윕 +6(1026). `code graph`와 무관. **R3-5k 끝** — 다음은 측정 #22 브리프(`code graph` 재생성 **필요** — ①).

#### R3-5l ① (10-25) ✅ — 병합 주는 판정 프롬프트에서만 뺀다

- 측정 #22 (c) A/B(`llm ab`, 작업자 배지 5건 ×3회): 병합 주가 든 판(A)은 외부 상류 1/15·logic_bug 6·high 6, 뺀 판(B)은 4/15·2·0. 사람 결정(10-25): 병합
  주는 판정 프롬프트에서 뺀다 — 걷기 표·트레이스에는 남긴다.
- 표식은 하나다(`domain/case.JOIN_NOTE_MARKS` — 두 꼴 `… 병합이라 행은 남는다 …`·`… — 겹침을 못 센다`): 걷기가 그 표식으로 주를 쓰고(`run_walk`의 두 `remember`),
  `Walk.lines(join_notes=False)`가 그 주만 빼며, `intake_lines`·`case_block`이 그 선택을 받고 **`conclude_fields`만** `join_notes=False`로 부른다. frame·integrate
  (조사 중 어디를 볼지는 그 주가 돕는다)·`case walk`·보고서·레포를 가른 주는 그대로. `llm ab`는 같은 표식을 가져다 쓴다 — 이제 판정 턴 트레이스엔 그 줄이 없어
  (보낸 프롬프트 그대로다) 이 도구는 그 전의 트레이스에만 뺄 줄이 있다(없으면 전처럼 "병합 주 줄이 없다"로 1).
- 테스트 먼저(RED → GREEN) — 걷기 쪽은 **실제 걷기 출력**의 두 꼴로 댄다(문구가 표식 밖으로 바뀌면 깨진다). 스윕 +6(1032). `code graph`와 무관.

#### R3-5l ② (10-25) ✅ — 단일값 나쁨은 거르는 쪽(`!=`) 짝만

- 측정 #22 (a) 넓은 걷기 372의 새 틀린 사실 1종: `<기준 키> | 나쁨 — N행 전부 <f>='<v>' · 이 필드 값이 든 비교식 … '(df["<f>"] == "<v>")'` — 그 줄은 `==`로
  **남기는** 거름이라 그 값의 행은 전부 산다. 10-14·10-15 규칙은 "필드와 값이 한 비교식의 양쪽"까지였고 연산자를 안 봤다(실측이 전부 `!= "-"`). 사람 결정
  (10-25): 단일값 나쁨은 그 값을 비교식(연산자·리터럴)에 대어 거르는 쪽일 때만.
- 어댑터는 사실만 넓힌다 — `comparison_pairs`가 `(줄, 필드, 값, 연산자, 본문)`, `FilterHit.op`(컴포넌트 클래스 자리에는 없다). 걷기가 가른다(`dropping`): `!=`
  짝만 나쁨·위로 이어 볼 단일값·첫 칸(`단일값이 든 비교식`)이고 줄 수(`외 N줄`)도 `!=` 줄만; `==` 짝뿐이면 정상이고 상태에 `· == 비교식 <자리> '<원문>' — 그
  값을 남기는 쪽이라 안 센다` 한 토막(리드가 그 줄을 "코드가 거른다"로 읽지 않게). 채움값 검사(R3-5h ②)도 같은 조회라 같은 규칙. **한계**: `if r["f"] == "v":
  continue`처럼 `==`로 버리는 줄은 못 본다 — 결정이 연산자·리터럴까지라 거기서 멈춘다(다음 판에 그 모양이 나오면 그때).
- 측정판: 기본 `StateFilter`가 `== "ea"`로 남기는 선택을 한다(틀린 사실 모양) — 고치기 전엔 원천 행이 가짜 나쁨(`case walk`로 재현), 고친 뒤 정답 홉 표의
  원천 행에 그 사실 토막. 보드의 `!=` 변형(c-2·join-outer·message-blank)은 그대로다.
- 테스트 먼저(RED → GREEN). 스윕 +6(1038). `code graph`와 무관(인덱스·자원 표식 변경 없음). **R3-5l 끝** — 다음은 측정 #23 브리프(`code graph` 재생성 **불필요**; ③ 점 이름은 꼬리 원문을 받아 정한다).

#### R3-5m ① (10-26) ✅ — 리터럴 묶음을 도는 반복 변수로 잇는다

- 측정 #23 (3)의 꼬리 두 모양. `<이벤트 처리 클래스>`의 `get(<처리기>.<속성>)`은 처리기가 메시지의 이벤트 코드로 런타임에 만들어져 AST 사실이 없다 — `못 이음 —
  변수`가 맞는 말이라 **그대로**(P1-8: 메시지 내용으로 푸는 길뿐). `<지그 클래스>`의 유력한 줄 `<인덱스>.get(key) for key in ("<a>", "<b>")`는 사실이 있다 — 그
  변수의 값은 그 묶음의 원소뿐이다.
- `loop_links`: `get(<변수>)`의 변수가 **같은 함수의 for·컴프리헨션에서 문자열 리터럴만 든 묶음(튜플·목록·집합)을 도는 대상**이면 그 리터럴 전부. 이름 단위·
  전부-또는-전무(`default_links`와 같은 규칙) — 같은 이름의 묶음이 여럿이면 합치고, 하나라도 못 읽으면(변수 묶음·리터럴 아닌 원소) 못 잇는다. 호출이 그 반복
  안에 있어야 하고(반복 뒤의 변수는 마지막 값), 문자열 하나는 묶음이 아니다(글자를 돈다). `filter_lines`는 기본값 리터럴과 합쳐 "변수 → 리터럴들"로 보고 등록된
  것만 잇는다(리터럴 get과 같은 규칙).
- 그 줄은 "유력"이라 확인된 것이 아니다 — 다른 모양이면 꼬리가 그대로 남고 #24에서 안다.
- 테스트 먼저(RED → GREEN) — 어댑터 통합 시험이 그 모양의 클래스(`Looper`)로 `변수 key` 못 이음을 먼저 재현했다. 스윕 +5(1043). `code graph`와 무관.

#### R3-5m ② (10-26) ✅ — `## 짧게` 재질문은 별도의 한 번

- 측정 #23: `<PGM>` 1회차 degraded의 경로 — 조각 뒤 끊김(`StreamChunkTimeout` 239초) → 같은 질문으로 한 번 더(예산 1회를 씀) → length → `## 짧게`를 물을
  차례가 없다. "length도 1회 다시"(R3-5d ②·R3-5f ④)는 짧게라는 **다른 처방**인데 전송·형식 재시도와 한 예산(`RETRIES = 1`)을 나눠 쓰고 있었다.
- `ask_json`: 짧게 재질문은 한 턴에 한 번, 전송·형식 재시도와 별도 — 직전 답이 length이고 아직 짧게를 안 물었으면 한 번 더 허용한다(상한 3회). 짧게 뒤에 또
  length면 끝(전처럼 2회), 전송 실패 둘·형식 실패 둘도 전처럼 2회, 시간 초과(조각 없음)는 전처럼 안 되묻는다. 길이 재질문의 스키마 유지(R3-5j ②)는 그대로.
- 테스트 먼저(RED → GREEN). 스윕 +3(1046). `code graph`와 무관.

#### R3-5m ③ (10-26) ✅ — `llm ab --notes-from <frame 턴 파일>`

- 측정 #23: `<AGV 2건>`이 6회 중 3회 inconclusive(지난 판 6/6) — AGV에도 병합 주가 있었고 R3-5l ①이 뺐다. 뺀 탓인지는 지금 도구로 못 가린다: 판정 턴
  트레이스에 주가 없어 `llm ab`가 뺄 줄이 없다(`병합 주 줄이 없다`로 1).
- 반대 방향: `python -m src llm ab <판정 턴 파일> --notes-from <같은 케이스의 frame 턴 파일>`. frame 턴의 병합 주 줄(`join_notes_of` — 빼는 것과 같은 표식)을
  판정 프롬프트의 걷기 표 아래(행·있는 주 뒤, 다음 절 앞 — R3-5l ①이 뺀 자리, `add_join_notes`)에 끼운 판이 A(주 있음), 그대로가 B. 끼운 것을 빼면 원래
  그대로다. `--dry-run`은 끼울 줄만. 판정 턴에 주가 이미 있으면 전처럼 뺀다(`--notes-from`은 무시). frame 턴에도 주가 없거나 판정 프롬프트에 걷기 표가 없으면
  묻지 않고 1(사유 한 줄).
- 돌릴지는 사람 — AGV 2건의 판정 턴 파일과 frame 턴 파일로 `--runs 3`이면 측정 #22 (c)와 같은 요약 두 줄이 나온다. 여기서 echo 모델 config로 같은 명령을 셸에서
  돌려 봤다(끼운 줄 1, A1·B1 `못 읽음`, 요약 두 줄).
- 테스트 먼저(RED → GREEN) — 끼울 자리는 **실제 걷기 출력**으로 댄다. 스윕 +4(1050). `code graph`와 무관. **R3-5m 끝** — 다음은 측정 #24 브리프(`code graph`
  재생성 **불필요**).

#### R3-5n ① (10-27) ✅ — 재시도 예산은 실패의 종류마다 따로

- 측정 #24 degraded 6 중 셋: `<PGM>` `ReadError` → `ConnectionError`(전송 오류 둘이 재시도 1회를 다 씀), `<작업자 2>` 길이 → 짧게 → 형식 실패(수리 재질문 차례
  없음), `<작업자 1>` 길이 → 짧게 → 조각 끊김(같은 질문 차례 없음). R3-5m ②가 짧게만 떼어 냈는데 원칙은 **종류마다 처방이 다르면 예산도 따로**다.
- `ask_json`: 직전 실패의 종류로 처방과 예산을 고른다 — 호출 자체의 실패(`connection`: 예외·오류 상태·조각 뒤 끊김)는 같은 질문으로 **두 번**(`CONNECTION_RETRIES`,
  둘째는 세 배 쉰다 — `_pause`), 빈 응답(`empty`) 한 번(같은 질문), 길이 상한(`length`) 한 번(사유 재질문 + 짧게, 스키마 유지), 깨진 형식(`format`) 한 번(사유
  재질문, 스키마 뗌). 짧게로 바꾼 뒤(`briefed`)엔 어떤 재시도든 짧게를 유지한다 — 길이 상한은 그 질문의 성질이지 그 호출의 사고가 아니다. 조각 없는 시간 초과는
  전처럼 안 되묻는다. 최대 6회지만 실제 사슬은 셋을 넘기 어렵다. 사유의 횟수는 실제로 보낸 수다.
- 옛 `RETRIES`(형식 1)는 그대로, `transport`·`shorten` 깃발은 `kind`·`briefed`로 — 전송 오류를 되묻는 옛 시험은 호출 수가 3이 된다(`CONNECTION_RETRIES + 1`).
- 테스트 먼저(RED → GREEN) — 세 사슬을 그대로 재현했다. 스윕 +4(1054; 옛 "짧게를 몇 번이고" 사례는 새 구조에 자리가 없어 "잘린 긴 답 뒤에 짧게로 안
  바꾼다"가 대신한다). `code graph`와 무관.

#### R3-5o ① (10-27) ✅ — 빈 긴 답은 길이 상한의 실패, `## 짧게` 두 번

- 측정 #25: 종류별 예산이 degraded를 7 → 1로 줄였고, 남은 하나(`<작업자 5>` length → 짧게 → length)와 length의 성질이 같이 드러났다 — length 턴 10 중 9가 빈
  응답에 출력 토큰이 정확히 16,000. 답이 아니라 **생각**이 상한을 먹는다. 프롬프트 모양으로 생각을 못 줄이지만 짧게 한 줄이 8/9를 살린다(짧게 뒤 생각이 짧아진다).
- `ask_json`: 빈 응답이라도 종료 사유가 length면 종류는 `length`(예산 `BRIEF_RETRIES = 2`), 처방은 전처럼 같은 질문에 짧게(고칠 글이 없으니 사유 재질문은 아니다 —
  R3-5c ②). 종료 사유가 stop인 빈 응답은 전처럼 `empty` 한 번. 잘린 JSON(length)도 짧게 두 번(사유 재질문 + 짧게). 최대 7회지만 실제 사슬은 셋을 넘기 어렵다.
- 상한 자체(생각 포함 16K)는 사내 config의 `max_tokens`와 게이트웨이의 추론 설정이 쥔다 — 코드 밖, 사람 결정. 차례로 돌려도 30%라 동시 실행 탓이 아니었다.
- 테스트 먼저(RED → GREEN). 스윕 +3(1057). `code graph`와 무관. **R3-5o 끝** — 다음은 측정 #26 브리프(`code graph` 재생성 **불필요**).

#### R3-5p ①-a (10-28) ✅ — `kafka.offsets`: 토픽의 보존 범위만

- 평가자 분석(#22~#25): `키가 없다` 멈춤에서 그 키를 쓰는 클래스·구독 토픽·토픽의 보존 범위 끝 오프셋을 홉으로 적어 달라(메시지 한 건 읽기와 같은 읽기).
  읽기는 `message_at`이 머리에 주는 범위(`begin`·`end`)만 따로 — 포트 `KafkaInspectorPort.offsets(topic)`: 파티션마다 `begin`·`end`와 남은 메시지 수, 본문
  없음. `assign`만, 그룹 미참여·커밋 없음, seek·fetch 없음(브로커 왕복 둘). 파티션은 AdminClient(`_partitions_of`)로 — 없으면 토픽이 없는 것(실패).
- 스텁은 파티션 0 하나(시드의 `begin`·메시지 수). 등재 `kafka.offsets topic`. 리드 목록에는 없다(`_WALK_READS` — 걷기가 낸다; 리드에겐 `kafka.tail`).
- 테스트 먼저(RED → GREEN) — 포트 표면·등재·스텁·실어댑터(가짜 aiokafka, `getmany` 0회)·리드 목록. 스윕 +6(1063). `code graph`와 무관.

#### R3-5p ①-b·c (10-28) ✅ — 없는 키의 쓰는 클래스·구독 토픽·보존 범위 홉

- 평가자 분석: `키가 없다` 멈춤(2-a 전부)에서 그 키를 쓰는 클래스와 그 입력을 적지 않아 판정이 "쓰는 주체를 확정 못 함" → inconclusive. 쓴 쪽은 값 말고도
  있다 — 인덱스의 쓰기 자원(`code.uses`의 쓰기 줄, `walk.writers_in`)과 그 키를 선언한 서비스(`declared_by`)가 일치하는 클래스. 그 클래스의 메시지 입력은
  config의 구독 선언으로만 안다 — `flow.consuming_map`(서비스 → `consumes`·config 출처 토픽들, 발행 선언과 같은 길)이 엔진 deps `subscriptions`로 걷기에.
- 걷기: 입력 키가 `없음`이고 값에 쓴 쪽이 없으면 `code.uses <선언 이름>` 한 번 → 한 클래스로 좁혀지면 그 홉의 쓴 쪽·서비스·후보를 채우고(근거 줄에 그 증거),
  그 서비스가 구독하는 토픽마다(최대 3) `kafka.offsets` 한 번 → `topic` 종류 홉 `<토픽> | <클래스> [<서비스>] 구독 | 보존 범위 b~e · 남은 메시지 N`. 비었으면
  그 홉이 나쁨이고 가장 깊어 멈춤 `구독 토픽이 비었다 — <토픽>(<클래스> [<서비스>])`, 칸 `kafka.tail` → `code.resources`. 남아 있으면 멈춤은 `키가 없다 —
  <키>(쓰는 <클래스> [<서비스>] · 구독 <토픽> 범위 b~e, 남은 메시지 N …)`, 칸 `code.resources` → 토픽마다 `kafka.tail` — 쓴 쪽이 입력을 받고도 키를 안 만든
  것인지, 입력이 없는 것인지를 리드가 사실로 가른다. 쓰는 클래스로 더 걷지는 않는다(그 클래스의 다른 입력은 그 칸의 몫). 쓰는 클래스가 없거나 둘 이상(주 한 줄)
  이면 전처럼. 범위 읽기 실패는 나쁨이 아니고 멈춤 문구에 `범위 읽기 실패`.
- 측정판: 원천 키를 쓰는 `SourceSink`(processor, 원천 토픽 구독)를 두고 `source-missing`의 정답 홉 표(구독 토픽 둘 — 공유 config의 소비 선언이 둘이다 —
  둘 다 남은 메시지 5, 멈춤 `키가 없다 … 구독 …`)와 새 변형 `source-missing-quiet`(원천 토픽 비었음 → `구독 토픽이 비었다 — mx.alarm.raw(SourceSink
  [processor])`).
- 테스트 먼저(RED → GREEN) — 걷기 단위(쓰는 클래스 있음·토픽 비었음·범위 읽기 실패·구독 선언 없음·클래스 없음·여럿)와 측정판 정답 표. 스윕
  +9(1072). **`code graph`와 무관** — 인덱스·그래프 파일은 그대로고(`consumes` 엣지는 이미 있다), 걷기가 그것을 새로 읽을 뿐.

#### R3-5p ② (10-28) ✅ — 판정 블록의 걷기 표 뜻 줄 + `llm ab --legend`

- 평가자 분석: `<작업자 배지>` 60 판정 전부 판정 글에 원천 `<f>='-'`를 적었다(external 12·처리기 쪽 22·inconclusive 20·degraded 6) — 메시지 홉 `정상`, 멈춤
  `입력이 다 정상 — <처리기>`라 `'-'`를 쓴 마지막 쓴 쪽이 원인으로 읽힌다. 걷기 표의 `정상`은 "읽었고 거르는 비교식을 못 찾았다"는 뜻이고 값이 뜻대로인지는 보지
  않는다 — 그 뜻이 표에 없었다.
- `WALK_LEGEND`(`domain/case`) 한 줄: `뜻: '정상'은 읽었고 거르는 비교식을 못 찾았다는 뜻이다 — 값이 뜻대로인지(예: '-'가 정상 값인지)는 보지 않았다. '입력이 다
  정상'도 같다(…)`. `Walk.lines(legend=True)`가 머리 아래에 두고, 판정 블록(`conclude_fields` → `case_block(legend=True)`)만 켠다 — frame·integrate·`case walk`·
  보고서는 그대로(표가 없는 던진 걷기엔 없다).
- `llm ab --legend <판정 턴 파일>`: A는 지금 그대로, B는 같은 표식을 걷기 머리 아래에 끼운 판(`add_legend` — 이미 있으면 그대로, 표가 없으면 1). 요약 라벨
  `A(지금)`·`B(뜻 줄)`. 병합 주는 건드리지 않는다. `<작업자 배지>` 5건 × 3은 사내에서 — 여기서 echo 모델 config로 명령을 돌려 봤다.
- 테스트 먼저(RED → GREEN). 스윕 +6(1078). `code graph`와 무관. **R3-5p 끝** — 다음은 측정 #27 브리프(`code graph` 재생성 **불필요**).

#### R3-5q ① (10-29) ✅ — 공유 레포의 쓰기 줄도 받고, 쓴 쪽 0인 키는 주 줄로

- 측정 #27: 없는 키의 쓴 쪽·구독 토픽 홉이 사내 408행에서 0건 — (a) `_USES_ENTRY`가 `[<레포> · <서비스>]`만 받아 공유 레포의 쓰기 줄 `[<레포>]`(서비스 없음)이
  빠졌다(`<AGV 키>`), (b) 쓰기 0줄(`<PGM 키>`·`<충전 키>` — 인덱스가 쓴 쪽을 모른다)은 조용히 넘겼다. 둘 다 내 쪽의 빈자리다.
- 정규식의 서비스를 선택으로 — 서비스가 없으면 `split`이 인덱스의 클래스 → 서비스로 가른다(전과 같은 길; 구독 토픽도 그 서비스의 것). `code.uses` 실패·쓰기
  0줄·클래스 아닌 쓰기 줄은 주 한 줄로 사실을 남긴다(`<키>: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 쓴 쪽을 채우지 않는다` 등).
- 테스트 먼저(RED → GREEN) — 공유 레포 줄로 쓴 쪽이 채워지고 토픽 홉이 붙는 것, 세 가지 주 줄. 스윕 +4(1082). `code graph`와 무관.

#### R3-5q ② (10-29) ✅ — 뜻 줄을 판정 블록에서 뺀다

- 측정 #27: `llm ab --legend`(#25 트레이스 5건 × 3) A(지금) 맞음 7·틀림 2, B(뜻 줄) 맞음 5·틀림 4 — 뜻 줄이 처리기 쪽 틀림을 늘린다. 본 판 작업자 배지도
  맞음 3/15·틀림 7/15(#25: 4·3). 사람 결정: 판정 프롬프트에서 뺀다.
- `conclude_fields`가 `legend`를 안 켠다 — 뜻 줄은 어느 프롬프트에도 안 들어간다. `Walk.lines(legend=)`·`case_block(legend=)`·`llm ab --legend`는 측정용으로
  그대로(`WALK_LEGEND`의 주석이 그 사실을 적는다).
- 테스트 먼저(RED → GREEN). 스윕 +0(1082; 뜻 줄 사례 둘은 뒤집어 "켠다"를 잡는다). `code graph`와 무관. **R3-5q 끝** — 다음은 측정 #28 브리프(`code
  graph` 재생성 **불필요**).

#### R3-5r ① (10-30) ✅ — 동사 없는 자원 줄의 방향은 조립한 값이 처음 닿는 호출의 동사로

- 평가자 회신(10-30) 4(a): 사내 `<PGM 처리기>`의 `<대상 자원 속성>`이 키를 조립하고 명령 DTO로 `<싱크>`가 쓴다 — 그 줄엔 동사가 없어 인덱스가 읽기로 적었고
  (이 모양 43개) `code.uses` 쓰기 0줄이라 걷기가 쓴 쪽을 몰랐다(측정 #27 (b)). 요청: `<대상 자원 속성> → 명령 DTO` 흐름으로 쓴 쪽을 잡아라.
- `attach_resources`: 같은 줄에 동사가 없으면 `_handoff` — 그 줄의 출발(토큰 상수·리터럴·별칭·`self.<속성>`)에서 위로 올라가 조립한 값이 **처음 닿는 호출**의
  동사(`READ_VERBS`/`WRITE_VERBS`)로 방향을 정한다. 사전·목록·생성자·f-string은 값을 품고 가는 그릇이고, config 조회(`cfg.get`)는 푸는 자리라 지나며, 동사
  없는 호출은 받는 함수(가족 메서드·같은 모듈 함수)를 풀 수 있으면 그 매개변수로 이어 본다(깊이 3, `_flows`와 같은 해석기). 꼭대기가 대입이면 그 변수들이
  닿는 뒤 호출을 코드 순서로(`log.info(key)`는 지나간다), `return`이면 부르는 쪽(exact `calls`, 프로퍼티는 `.<이름>` 접근)에서 이어 본다 — 부르는 쪽이 읽기·쓰기로
  갈리면 읽기(보수). 그래도 없으면 전처럼 읽기. R3-1b ②의 "뒷줄 토픽 전송"(줄 위치 규칙, 측정 #8에서 틀림)과 다르다 — AST 흐름이고 같은 줄 동사가 있으면
  그대로다. 값에 적힌 쓴 쪽(R3-1c ①-a)은 그대로 먼저다.
- `Resource.handoff`(여섯째 칸): 넘긴 동사. 옛 번들의 여섯째 칸(R3-1b ②의 "command")은 동사표에 없으면 버린다. `code.resources`·`code.uses` 줄 끝에
  ` · 키를 조립해 send()로 넘긴다` — 걷기의 `writers_in`·`inputs_in`은 줄 머리만 보므로 그대로 읽는다.
- 측정판: `SummaryRefresh`(요약 키 이름을 명령에 실어 보내는 배치)가 `alarm:stats:{line}`의 쓰기가 됐다(`RateRefresh`의 증감 키도) — 보드 CLI(`code graph` →
  `code resources`·`code uses`)로 직접 확인. 흐름 그래프(grep + 같은 줄 동사)는 안 바뀐다 — 그래프의 `writes` 엣지는 여전히 줄 동사 기준(적어 둔다).
- 테스트 먼저(RED → GREEN) — 사전에 담아 send·`return` → 부르는 쪽·생성자 안 save·부르는 쪽의 get·갈린 부르는 쪽·부르는 쪽 없음·config 조회 뒤 set·동사 없는
  호출 지나기·가족 메서드 둘 건너 send·깊이 초과·모듈 함수·같은 줄 동사, 줄 표시, 옛 번들 여섯째 칸. 스윕 +11(1093). **`code graph` 재생성 필요**
  (인덱스의 방향이 바뀐다 — 측정 #29 브리프에 명시).

#### R3-5r ② (10-30) ✅ — 없는 키를 쓰는 클래스의 구독 토픽은 그 클래스 코드에서

- 평가자 회신(10-30) 4(b): 공유 config의 구독 선언이 법인마다 10~11개라 R3-5p의 "서비스 선언 합집합, 상한 3"은 고르는 규칙이 된다(P-5 기각). 입력 토픽은
  클래스의 `config.get("infra", "kafka", "consumer", "topic", "<이름>")`에서 — 인덱스가 그 줄을 이미 토픽 읽기로 센다(키 토큰 + 조상 키 `consumer`·`topic`).
- `keyed_writer`가 쓰는 클래스를 고른 뒤 그 클래스의 `code.resources`를 한 번 읽어(걷기 읽기 +1) 읽기 `[topic]`마다 `kafka.offsets` 홉(상한 없음, 근거에 그 증거).
  서비스 선언(`subscriptions`)은 읽지 않고 수만: 토픽이 0이면 주 `<클래스>: 클래스 코드에 구독 토픽이 없다(code.resources 읽기에 [topic] 0줄) — 서비스 선언 N개는 그
  클래스의 것인지 몰라 안 읽는다`, 멈춤 꼬리 `구독 토픽 없음(클래스 코드 · 서비스 선언 N개)`; `code.resources`가 실패하면 주와 꼬리 `구독 토픽 모름(code.resources
  실패)`. 첫 칸은 그 클래스 본문(`code.read` — 걷기가 읽은 자원 글의 머리 줄; 못 읽었으면 전처럼 `code.resources`), 빈 토픽 멈춤은 `kafka.tail` 뒤 본문.
  라우터 표(`<메시지 유형 열거>.X`·`<파이프라인 열거>.X`)로 토픽을 정하는 클래스는 줄 모양을 받아야 한다(측정 #29 질문).
- 측정판: `source-missing`은 `SourceSink`의 코드가 구독하는 `mx.alarm.raw` 한 줄(선언 셋 중 감사 토픽·main은 안 읽는다), 첫 칸 `code.read` 본문; 새 변형
  `palette-missing`(공용 팔레트 키 없음 — 쓰는 `PaletteLoader`의 코드엔 토픽이 없다)은 `구독 토픽 없음(클래스 코드 · 서비스 선언 3개)`. 보드 CLI로 확인.
- 테스트 먼저(RED → GREEN) — 걷기 단위(클래스 토픽 하나·빈 토픽·범위 실패·토픽 0·자원 실패·쓴 쪽 없음은 자원도 안 읽음), 보드 둘, 시드. 스윕 +7(1100).
  `code graph`와 무관(①이 이미 재생성을 요구한다).

#### R3-5r ③ (10-30) ✅ — 멈춘 홉의 입력을 못 읽었으면 확신 상한 low

- 평가자 회신(10-30) 2(P-7): 못 읽은 상류 위의 하류를 탓하지 못하게 — low 상한 + 고정 caveat. inconclusive 강제는 반대(코드가 판정을 정하게 된다). `<작업자 4>`
  (측정 PC가 그 법인 Kafka에 안 닿아 메시지 홉이 읽기 실패인데 data_loss/처리기 high ×3)가 대상.
- `cap_unread_upstream`(`nodes`): 멈춘 홉(`Walk.stop_at`)에서 나간 입력 홉 중 `읽기 실패`인 것(키·컬렉션·토픽 범위·포인터 메시지)이 있거나 멈춤이 `입력을 다
  못 봤다`(scan 일부 포함)면 확신 low + `상류를 못 읽었다 — <키들>; 읽은 범위 안의 판정이라 확신 상한 low`. 다른 가지의 읽기 실패는 아니다(멈춘 홉의 입력이
  아니다). 유형은 그대로. verify가 `cap_unseen_stop`(medium) 뒤에 건다 — 그보다 세다. 되묻지 않는다(한도다).
- 테스트 먼저(RED → GREEN) — 메시지 홉 읽기 실패·scan 일부·medium → low·이미 low면 그대로·다른 가지·걷기 없음·verify 노드. 스윕 +5(1105). `code graph`와
  무관.

#### R3-5r ④ (10-30) ✅ — 실패한 태스크는 인용 불가

- 평가자 회신(10-30) 5(P-3) "한다(작음)". 측정 #27: 없는 id 2가 실패한 태스크 id였다 — 되묻기 한 번에 ~108초.
- 태스크 줄(`tasks_block`, 접은 줄도)의 `[error]`이고 증거 없는 태스크 끝에 ` · 증거 없음(인용 불가)`, 열린 질문의 `- 실패한 읽기 N건(증거 없음 — 인용 불가): …`.
  그래도 인용하면 verify의 문제가 `실패한 태스크 id t-N 인용 (<자리>) — 증거가 없다(인용 불가)` — "없는 id"가 아니라 왜(`verify_verdict(failed=)`, verify 노드가
  State의 실패한 태스크 id를 넘긴다). 성공한 태스크 id는 전처럼 `resolve_task_citations`가 고친다.
- 테스트 먼저(RED → GREEN). 스윕 +4(1109). `code graph`와 무관. **R3-5r 끝** — 다음은 측정 #29 브리프(`code graph` 재생성 **필요** — ①).

#### R3-5s ① (10-31) ✅ — 결과를 품는 것은 생성자뿐, 상태 설정은 같은 수신자의 뒤 호출

- 측정 #29 중단(평가자): R3-5r ①의 "못 푸는 호출의 결과가 값을 품고 간다"가 틀렸다 — `<배치 읽기 헬퍼>`가 키를 `<수집기>.set_key_options(…)`로만 넘기고
  `collect()`는 키를 안 받는데, 읽은 데이터를 키처럼 따라가 출력의 `save`에 닿아 219줄 중 142줄이 틀린 쓰기(걷기는 홉 2에서 `입력이 다 정상`). 맞은 77줄은
  `<명령 DTO>(…=키) → save` — 생성자가 키를 필드로 담는 경우.
- `_carries`: 대입의 오른쪽이 값을 품는 것은 이름·그릇(사전·목록·튜플·f-string·연산)·값 자신의 메서드(`key.format(…)`)·리터럴의 문자열 메서드(`"{}".format(key)`)·
  **생성자 호출**(`is_ctor` — 인덱스의 클래스로 풀리거나, 아무것으로도 안 풀리는 대문자 이름)뿐이다. 소문자 함수·레지스트리 컴포넌트·`self.` 메서드의 결과는 품지
  않는다. 올라가기에서도 같다 — 생성자·문자열 메서드가 아니면 그 출발은 거기까지.
- `_next_receiver_verb`: 동사 없는 호출에 값을 넘겼으면 **같은 수신자의 뒤 호출**(AST 순서, `x.set(k).go()` 유창 사슬 포함) 중 처음 동사 있는 것이 방향 —
  `x.set_key(k)` 뒤 `x.save()` 쓰기, `x.set_key_options(k)` 뒤 `x.collect()` 읽기(`READ_VERBS`에 `collect`). 다른 수신자·동사 없는 호출은 지난다. 뒤 호출이
  없으면 모르는 것(읽기).
- 사내 모양 테스트: `set_key_options → collect`, `set_key → save`, 줄 나눈 유창 사슬, 레지스트리 결과, 함수 결과(변수·직접 인자), DTO(인덱스 클래스·인덱스 밖
  대문자), 리터럴 `format`, 뒤 호출 없음, 뒤 호출 중 다른 수신자 건너뜀.
- 아는 한계(측정 #29 재측정에서 본다): 키 토큰과 `set_key_options(…)`가 **같은 줄**이면 줄 동사 규칙(`_parts`가 `set_key_options`를 `set`으로 쪼갠다)이 먼저 쓰기로
  정한다 — R3-1의 조각 단위 매칭이고 이 단계에선 손대지 않았다. 사내 모양이 같은 줄인지 재측정의 쓰기 줄 대조가 말한다.
- 테스트 먼저(RED → GREEN). 스윕 +8(1121). **`code graph` 재생성 필요**(인덱스 방향).

#### R3-5s ② (10-31) ✅ — 재정의·프로퍼티 읽기의 부르는 쪽 잇기

- 측정 #29 중단: `<대상 자원 속성>` 43개가 여전히 쓰기 0 — 부모 `<기록 처리기>._return_wrapper`의 `self.<속성>`이 부모 property에 묶여 하위 override로 안
  이어졌다(속성 접근은 `calls` 엣지가 없고, 베이스의 `self.<이름>()` 엣지는 베이스 메서드로만 간다).
- `callers(fn)`: exact `calls`에 더해 (a) 재정의 사슬(`override_of`)의 베이스 메서드를 부르는 쪽 — 실행 때 재정의로 오는 호출, (b) 프로퍼티면 가족(자기·조상·후손,
  그 이름을 다시 정의한 후손은 뺌) 메서드 중 `self.<이름>`을 읽는 것. 그다음은 전과 같다 — 부모 `_wrap`이 `Command(key=self.target)`으로 `save`하면 하위 property의
  키가 쓰기(생성자가 품는다), `redis.get(self.target)`이면 읽기, 부모는 쓰고 손자는 읽으면 갈려서 읽기(보수). 레지스트리 `process()` 결과 언패킹을 거치는 모양은
  P1-7까지 안 잡힌다 — 재측정에서 43개가 어느 모양인지 본다.
- 테스트 먼저(RED → GREEN). 스윕 +3(1124). 다음은 측정 #29 재측정 브리프(`code graph` 재생성 **필요**).

#### R3-5s ③ (10-31) ✅ — config 경로 호출은 그 클래스의 토픽 읽기, 사이트 행이 key_path를 이름으로

- 측정 #29 재측정 1부: 인덱스에 `[topic]` 자원이 0 — `<AGV 클래스>`가 `kafka_collector.subscribe_topic(topic=self.config.get("infra", "kafka", "consumer", "topic",
  "<x>_topic"), …)`로 구독하는데 사내 토픽은 사이트 층에만 선언돼(측정 #16) GBM 이름으로 선 인덱스가 그 줄을 자원으로 못 봤다 → 토픽 행 0, 2-a 근거 소실.
- 인덱스(`_topic_path_calls`): 문자열 인자만이고 끝 셋이 `consumer`, `topic`, <이름>인 config 호출은 그 함수의 토픽 읽기(경로가 consumer라 구독 — 동사표
  불필요). GBM 이름에 그 key_path가 있으면 값(전처럼), 없으면 key_path가 이름이고 `via=path`. 발행 경로(producer)·이름 없는 경로는 아니다.
- `flow.site_renames`: 토픽 행마다 `("topic", key_path) → 값`도 준다 — `_code_if_ready`·`code resources`의 `Index.renamed`가 그 경로 이름을 사이트 토픽으로
  바꾼다. 같은 key_path를 서비스마다 다른 값으로 쓰면(측정 #16 P0-b) 안 바꾼다.
- 걷기: 값으로 안 풀린 경로(`…consumer.topic.<이름>`)는 토픽이 아니다 — 주 `<클래스>: 토픽 경로 <경로>의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다`,
  전부 그러면 꼬리 `구독 토픽 경로 N개의 값을 모름(사이트 선언에 없음)`.
- 측정판: `SourceSink`가 사이트 전용 감사 토픽(topic3)을 `self.cfg.get("infra", "kafka", "consumer", "topic", "topic3")`로 구독 — `source-missing`에 `gumi.alarm.audit`
  행(브로커에 없어 읽기 실패)이 `mx.alarm.raw` 앞에 선다. 보드 CLI로 확인. 흐름 그래프의 config에만 있는 이름이 3 → 2(그 줄이 코드 줄이다).
- 테스트 먼저(RED → GREEN). 스윕 +6(1130). **`code graph` 재생성 필요**(인덱스 자원이 는다).

#### R3-5s ④ (10-31) ✅ — 줄 동사 검사에서 상태 설정 호출 이름을 뺀다

- 측정 #29 재측정 1부 (c): `<수집기>.set_key(self.config.get("redis_key", "<토큰>"))` 한 줄이 줄 동사로 쓰기 — 틀린 쓰기 7줄(`_parts`가 `set_key`를 `set` 조각으로
  쪼갠다, R3-1의 조각 단위 매칭). 요청: `set_key`도 같은 수신자의 다음 동사(`collect`)로.
- `_without_setters`: 줄 동사 검사 전에 `set_<x>(`·`set<X>(` 호출 이름을 지운다 — 그 줄은 동사 없는 줄이 되어 넘김 규칙으로 가고, `_verb_direction`은 통째 이름
  (`set_key`)을 동사로 안 보므로 같은 수신자의 뒤 호출(`collect` 읽기·`save` 쓰기)이 정한다. 맨 `set(`(redis)은 그대로 쓰기. 흐름 그래프의 `direction`(grep 엣지)은
  안 바꿨다 — 인덱스 자원 줄에서만.
- 테스트 먼저(RED → GREEN) — `set_key(config.get(…))` 뒤 `collect`/`save`, camelCase `setKey`, 맨 `set(`. 스윕 +2(1132). 다음은 측정 #29 재측정 2부 브리프(`code graph` 재생성 **필요**).

#### R3-5s ⑤ (10-31) ✅ — config 조회의 인자가 품는 값은 그 결과가 품는다

- 측정 #29 재측정 2부: `<AGV 2건>`이 `키가 없다 — <AGV 키>`(쓴 쪽 칸 없음, `code.uses` 쓰기 줄 0)로 돌아갔다 — 쓴 쪽은 그동안 `set_key` 버그로만 잡혔고(그 줄은
  `_load_initial_state`의 읽기, ④로 맞게 읽기가 됐다), 진짜 쓰기는 `<AGV 클래스> L<줄>` `config_key="<토큰>"`(키워드 인자) → `<AGV 부모>._flush_runtime_snapshot`
  `target_key = self.config.get("redis_key", config_key)` → `_save_snapshot(storage, target_key, …)` → `save`. 받는 함수의 매개변수까지는 들어갔지만(R3-5j ③·
  R3-5s ①) config 조회 호출의 **결과**가 그 인자의 값을 품는다고 보지 않아 `target_key`에서 끊겼다.
- `_carries`: config 조회 호출(`_is_config_call`)은 인자가 값을 품으면 그 결과가 품는다 — 토큰을 키로 푸는 자리라서. 그래서 `_handoff_into`로 들어간 매개변수가
  `target_key`로 번지고 다음 호출(`_save_snapshot` → `save`)이 방향을 정한다. 인자와 무관한 config 조회 결과(`self.config.get("redis_key", "heartbeat")`)는 전처럼
  품지 않는다 — 매개변수가 로그로만 가면 모르는 것(읽기).
- 사내 모양 테스트: 키워드 리터럴 → 부모 매개변수 → 조회 → 헬퍼 → `save`, 같은 길의 읽기(`get`), 위치 인자·조회 결과를 바로 넘김, 같은 모듈 함수로 넘김, 무관한
  조회. 아는 한계: 하위 클래스의 호출 줄에 동사 조각이 있으면(`_read_snapshot(…)`의 `read`) 줄 동사 규칙이 먼저다(R3-1 조각 매칭) — 방향은 맞고 넘긴 동사 칸만 빈다.
- 측정판: `SourceSink`의 쓰기를 이 모양으로(`SnapshotSink` 부모 — 사내 `<AGV 부모>`): 쓰기 줄은 하위 클래스의 호출 줄 하나(`config_key="alarm_source"`)뿐이라
  인덱스가 못 이으면 `source-missing`의 쓴 쪽이 사라진다 — 보드 CLI로 확인(`code uses alarm:source:{line}` 쓰기 1 ` · 키를 조립해 set()로 넘긴다`, `source-missing`
  걷기 전과 같음).
- 테스트 먼저(RED → GREEN). 스윕 +2(1134). **`code graph` 재생성 필요**(인덱스 방향).

#### R3-5s ⑥ (10-31) ✅ — 걸은 클래스의 구독 토픽 입력은 보존 범위·발행 선언으로

- 측정 #29 재측정 2부: ③으로 인덱스에 `[topic]`이 돌아오자 걸은 클래스의 구독 토픽이 `kafka.tail` **입력 홉**이 되어 `<ATR 토픽> | — | 빈 배열 (messages)` →
  `쓴 쪽을 모른다 — <ATR 토픽>(값에 인덱스의 클래스 이름이 없다)`로 멈췄다(`<ATR 케이스> --key <ATR 키>`) — 토픽의 값에 쓴 클래스 이름이 있을 리 없다. 요청:
  토픽 홉은 값의 쓴 쪽이 아니라 보존 범위(남은 메시지)와 발행 선언으로, 비었으면 `구독 토픽이 비었다`(#28과 같은 멈춤).
- 걷기: `[topic]` 입력은 `kafka.offsets`(보존 범위 — 없는 키의 쓰는 클래스의 토픽 홉과 같은 `_topic_status`)로 읽고 쓴 쪽 칸은 발행 선언(`topic_producers`,
  없으면 `발행 선언 없음(우리 밖)` — 판정의 component 후보도 그 서비스들, 포인터 메시지 홉과 같다). 메시지가 남아 있으면 읽은 입력(정상), 비었으면 그 홉이 나쁨 —
  멈춤 `구독 토픽이 비었다 — <토픽>(<클래스> [<서비스>] · 발행 선언 …)`, 칸은 `kafka.tail` → 그 클래스 본문. 범위 읽기 실패와 값으로 안 풀린 config 경로(주 한 줄)는
  못 본 입력(`입력을 다 못 봤다` → `cap_unread_upstream` low). 발행 쪽으로 걷지는 않는다. `kafka.tail` 입력 읽기는 이제 없다(토픽 입력은 전부 이 길).
- 측정판 `source-quiet`: 원천 키 값이 `SourceSink`를 대고 rows가 빈 배열이라 걷기가 그 클래스로 내려가고, 그 코드의 구독 토픽 둘 — 사이트 전용 감사 토픽은 브로커에
  없어 `읽기 실패`(발행 선언 셋), 원천 토픽은 비어 `구독 토픽이 비었다 — mx.alarm.raw(SourceSink [processor] · 발행 선언 없음(우리 밖))`. 보드 CLI로 확인.
- 테스트 먼저(RED → GREEN). 스윕 +6(1140). **R3-5s 끝** — 다음은 측정 #29 재측정 3부 브리프(`code graph` 재생성 **필요** — ⑤가 인덱스 방향을 바꾼다).

#### R3-5t ① (10-31) ✅ — 구독 토픽 행의 쓴 쪽 칸은 발행 선언 하나로

- 측정 #29 재측정 3부(10.5/24, 2-b 통과): 없는 키의 쓰는 클래스가 구독하는 토픽 행(R3-5p ①-c)이 쓴 쪽 칸에 `<AGV 클래스> [<서비스>] 구독`을 적어 `<ACS 토픽>`에
  발행하는 레포가 없다는 사실이 안 보였다 — AGV 6회 중 4회가 external로 못 갔고 2회는 "생산자가 내부인지 외부인지 단정 못 한다". 걸은 클래스의 토픽 행(⑥)은
  `발행 선언 없음(우리 밖)`을 적어 `<ATR>`이 external로 갔다.
- `published(토픽)` 한 함수가 발행 선언 글자와 후보 서비스들을 만들고 세 홉(포인터 메시지·걸은 클래스의 구독 토픽·없는 키의 쓰는 클래스의 구독 토픽)의 쓴 쪽 칸이
  전부 그것이다. 구독 클래스는 상태 칸 꼬리 `· 구독 <클래스> [<서비스>]`(두 토픽 경로 다 — 행 모양 하나). 없는 키 경로의 빈 토픽 멈춤도 `구독 토픽이 비었다 —
  <토픽>(<클래스> [<서비스>] · 발행 선언 …)`로 ⑥과 같은 모양.
- 측정판: `source-missing`의 감사 토픽 행이 `발행 선언: batch, processor, sink`(사이트 행의 선언), 원천 토픽 행이 `발행 선언 없음(우리 밖)` — 보드 CLI로 확인.
- 테스트 먼저(RED → GREEN). 스윕 +4(1144). `code graph` 재생성 불필요(걷기만).

#### R3-5t ③ (10-31) ✅ — 비지 않은 토픽 행은 `정상 — …`

- 측정 #29 재측정 3부 (3): 메시지가 남은 토픽 행이 `<토픽> | 발행 선언 없음(우리 밖) | 보존 범위 a~b · 남은 메시지 n`이라 빈 행(`비었다 — …`)과 판정 낱말로 안
  갈렸다. `_topic_status`가 `정상 — 보존 범위 a~b · 남은 메시지 n`을 준다 — 키 행의 `정상 — …`과 같은 꼴. 멈춤 꼬리의 토막(`구독 <토픽> 범위 a~b, 남은 메시지 n`)은
  그대로.
- 테스트 먼저(RED → GREEN). 스윕 +1(1145). `code graph` 재생성 불필요.

#### R3-5t ② (10-31) ✅ — 인덱스가 모르는 쓴 쪽은 같은 GBM 다른 사이트의 같은 키 값에서

- 측정 #29 재측정 3부 (2): `<없는 키>: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0)` 주를 리드가 "쓰는 코드 누락"으로 읽어 `<PGM 케이스>` 1회차 logic_bug
  `<배치 서비스>`(2-a의 유일한 틀림). 근본은 P1-7(레지스트리 경유 `<대상 자원 속성>` 쓰기)이라 그때까지의 메움 — 평가자 요청: 같은 키 꼬리가 다른 사이트에 있으면
  그 값의 `metadata.event_type`으로 쓴 쪽을 채우고 칸에 출처를 적어 걷기가 그 클래스의 입력까지 이어지게, 다른 사이트에도 없으면 지금 주 줄.
- 걷기(`keyed_writer` → `peer_writer`): `code.uses`에 인덱스 클래스의 쓰기 줄이 없을 때만 `peer(키, 템플릿)`을 묻고, 값이 대는 인덱스 클래스를 쓴 쪽으로 — 쓴 쪽 칸
  `<클래스> [<서비스> · <FCT> 값의 metadata.event_type]`, 근거 `쓴 쪽은 <FCT>의 같은 키 값(…)에서 — 인덱스 쓰기 줄 0(<code.uses 증거>)`, 주 `… 쓴 쪽은 <FCT>의 같은
  키 <읽은 키> 값의 …에서 채웠다: <클래스>`. 그다음은 전처럼 그 클래스의 구독 토픽(R3-5p ①-c). 없거나·못 읽거나·값이 인덱스 클래스를 안 대면 전처럼 주 줄 그대로.
  그 읽기는 runner 밖이라 읽기 수에 안 세고 증거도 아니다 — 표의 사실로만.
- CLI `_peer_reader(config_root, gbm, fct, env, clock, seeds)` → `(peer, close)`: registry의 같은 GBM·활성·다른 사이트를 차례로, 같은 키 → 없으면 같은 템플릿의 첫 키
  (`scan`) → 다음 사이트; 키마다 `PEER_SITES`(3)곳까지, 한 번 못 읽은 사이트(접속 실패·층 없음·Redis 없음)는 그 걷기에서 다시 안 묻는다. 읽기 전용(`get`·`scan`).
  stub은 시드 `peers.<fct>.redis`(없는 사이트는 못 읽는 사이트 — 다른 변형·다른 CLI 테스트는 전과 같다). `case walk`·`case investigate` 둘 다 `EngineDeps.peer`로
  넘기고 어댑터와 같이 닫는다. 사내: 측정 PC가 다른 법인 Redis에 닿는지가 효과를 정한다 — 안 닿으면 5초씩 3곳까지 쓰고 주 줄 그대로(브리프에 적음).
- 측정판 `palette-source-missing`: 원천 색 키가 없고 쓰는 `PaletteSeeder`(dt-core `common/`, 세 서비스 공유)는 레지스트리 결과(명령)를 저장해 인덱스 쓰기 줄 0;
  sevt 시드가 그 키 값에 `PaletteSeeder`를 댄다 → 쓴 쪽 칸 `PaletteSeeder [dt-core(서비스 3개 공유) · sevt 값의 metadata.event_type]`, 그 클래스가 구독하는
  `mx.alarm.main`의 보존 범위 홉, 멈춤 `키가 없다 — palette:source(쓰는 … · 구독 mx.alarm.main 범위 0~5, 남은 메시지 5)`. 보드 CLI로 확인(`code uses palette:source`
  쓰기 0).
- 테스트 먼저(RED → GREEN). 스윕 +8(1153). 다음은 측정 #30 브리프(`code graph` 재생성 **불필요**).

#### R3-5t ④ (11-01) ✅ — 다른 사이트에 물을 키는 그 사이트의 이름 목록으로

- 측정 #30(걷기만): ①③ 의도대로, ② 채움 0 — peer가 이 사이트의 키를 글자 그대로 다른 사이트에 물었는데(`<이 FCT>:<꼬리>`를 `<다른 FCT>` Redis에) 사이트마다 키에
  자기 접두어(`키 접두어 항목`)가 붙어 get도 scan도 못 찾았다. 평가자가 직접 재 보니 리더는 닿고(접속 7~10초) `<다른 FCT>` 접두어 키는 인덱스 클래스를 댄다.
- `_peer_reader(…, names_for)`: 이 사이트의 이름 목록(`code.names_for(fct)` — 이 사이트 키를 만든 것과 **같은 config 경로**)에서 그 템플릿의 key_path를 찾고, 그
  사이트의 이름 목록에서 같은 key_path의 값을 가져와 자리는 이 사이트 키에서 채운다(`fill_key`); scan 패턴도 그 값의 머리로. 문자열 바꿈 규칙이 아니다. 그 사이트가
  그 key_path를 선언하지 않으면 거기엔 없는 것(읽지 않고 묻는 수에도 안 센다); 이름 목록이 없거나(인덱스 없음) 이 사이트 이름에 그 템플릿이 없으면 전처럼 글자 그대로.
  읽은 키는 그 사이트의 이름 그대로 주에 간다(`… sevt의 같은 키 sevt:palette:source 값의 …`). 사이트마다 이름 목록은 한 번만 읽는다.
- 테스트: 사이트마다 다른 접두어(`gumi:k:{line}` 걷기, `sevt:k:L7`만 있는 peer), 선언 안 한 사이트는 글자 그대로의 키가 있어도 안 읽음, 이름 목록 없으면 글자
  그대로. 측정판: sevt 층에 `키 접두어 항목`(gumi는 그대로 — 키 이름 전부가 안 바뀌게), `palette-source-missing`의 sevt 시드 키가 `sevt:palette:source` — 보드 CLI로
  확인(주 줄에 sevt 이름).
- 아는 한계(평가자 주의): 값이 대는 클래스가 **지우는 쪽**(`<정리 파이프라인>`)일 수 있다 — 값의 `metadata.event_type`은 마지막에 그 키를 만진 클래스이지 쓰는 클래스라는
  보장이 아니다. 걷기는 그 클래스의 구독 토픽까지 가고, 리드가 그 클래스 본문을 보고 가른다. 3개(`<충전기 배터리 키>` 계열)는 어느 사이트에도 없어 주 줄 그대로다.
- 테스트 먼저(RED → GREEN). 스윕 +6(1159). **R3-5t 끝** — 다음은 측정 #30 재측정 브리프(`code graph` 재생성 **불필요**).

#### R3-5u ① (11-02) ✅ — 채운 쓴 쪽의 코드에 구독 토픽이 없으면 다른 사이트 값의 source.topic을 이 사이트 이름으로

- 측정 #30 재측정(걷기 + LLM, 11/24): `<PGM 케이스>` 0/3 — 채운 쓴 쪽 `<PGM 클래스>`의 코드에 구독 토픽이 없어(레지스트리 경유 — P1-7의 다른 얼굴) `구독 토픽
  없음`에서 멈추고 판정이 `<처리 서비스>`를 탓했다(logic_bug "키를 쓰는 코드가 없다", data_loss). 요청: 다른 사이트 값의 `metadata.source.topic`(그 사이트 이름)을
  ④처럼 이 사이트 이름으로 다시 만들어 그 클래스의 입력 토픽 홉으로; 값에 source가 없으면 지금 멈춤 그대로. (4) 읽기 상한으로 안 물은 키의 주가 "어디에도 없음"과
  같았다 — 까닭을 구분.
- CLI `_peer_reader`: 이름 표를 종류별로(rediskey·topic) 두고 `peer(…)`가 넷째로 `{그 사이트 토픽 값 → 이 사이트 토픽 값}`(같은 key_path)을 준다. 걷기 `peer_writer`가
  값의 `pointer_of(…)["topic"]`을 그 표로 바꿔 `keyed_writer`가 `(…, (사이트, 그쪽 토픽, 이쪽 토픽))`을 돌려주고, 쓰는 클래스의 `code.resources`에 `[topic]`이
  없으면(0줄·경로만·못 읽음) 그 토픽을 입력 토픽 홉으로 — `kafka.offsets`·발행 선언·구독 꼬리는 다른 토픽 홉과 같고 근거는 `<W>가 읽는 토픽(<FCT> 값의
  metadata.source.topic <그쪽>, 이 사이트 이름으로)`, 주 `<W>: 클래스 코드에 구독 토픽이 없다 — <FCT> 값의 source.topic <그쪽>을 이 사이트 이름 <이쪽>으로 이었다`.
  코드에 토픽이 있으면 전처럼 코드의 것. 그쪽 토픽이 이름 목록에 없으면 주 `… 이 사이트 이름으로 못 바꿨다(이름 목록에 없음) — 읽지 않는다`와 전의 `구독 토픽 없음`
  멈춤; 값에 source가 없으면 전처럼.
- (4) `peer_writer`가 못 채운 **까닭 문자열**을 돌려준다 — `다른 사이트 값은 안 물었다(읽기·시간 상한)` / `다른 사이트에도 없다` / `<FCT>의 같은 키 <키> 값이 대는
  이름은 인덱스 클래스가 아니다` / `다른 사이트 읽기 실패` — 주 줄 `<키>: 인덱스에 쓰는 함수가 없다(…) — <까닭> — 쓴 쪽을 채우지 않는다`(peer가 없으면 전처럼).
- 측정판: `PaletteSeeder`의 구독도 레지스트리 경유(코드에 토픽 없음), sevt 층이 topic2를 `sevt.alarm.main`으로 덮고 sevt 시드 값에 `metadata.source`(그 이름) —
  `palette-source-missing`의 토픽 홉 `mx.alarm.main`이 값의 source.topic에서 온다. 보드 CLI로 확인(주 줄 셋).
- 테스트 먼저(RED → GREEN). 스윕 +6(1165). `code graph` 재생성 불필요.

#### R3-5u ② (11-02) ✅ — 발행 선언 없는 구독 토픽에서 멈췄으면 그 토픽 이름이 바깥 쪽의 원인 자리

- 측정 #30 재측정: 우리 밖 토픽 7/7회에 리드가 원인 자리에 **지어낸** 발행자 이름을 적었다 — component 후보가 서비스와 "증거의 자원 이름"뿐이라 바깥 쪽을
  이름 없이 적을 자리가 없었다. 요청: 걷기 멈춤이 `구독 토픽이 비었다 … 발행 선언 없음(우리 밖)`이면 그 토픽 이름이 적법한 원인 자리라는 것을 데이터(후보
  목록)로 주어 바깥 쪽을 적을 자리를 마련할 것.
- `Walk.outside_topic()` — 멈춤이 `구독 토픽이 비었다`이고 멈춘 홉이 `[topic]`·`발행 선언 없음`이면 그 토픽 이름, 아니면 빈 문자열(발행 선언이 있는 토픽은
  우리 안; 메시지 홉의 `입력 메시지가 나쁘다`는 내용의 문제라 안 든다).
- `components_line(services, outside=)` — 끝에 `— 바깥 쪽의 자리: 걷기가 멈춘 구독 토픽 <t>(발행 선언 없음, 우리 밖) — 그 바깥 쪽이 원인이면 component에 이 토픽
  이름을 그대로 적고 verdict_type을 external로(발행자 이름을 지어내지 마라)`; `conclude_fields`가 걷기에서 넘긴다.
- `_component_problem` — 그 토픽 이름은 리드의 kafka 태스크와 무관하게 통과(케이스 토픽과 같은 규칙, 사람 결정 10-19), 되묻는 두 문장의 끝에 `— 발행 선언 없는
  구독 토픽은 그 이름 그대로 external로: <t>`.
- 판정 프롬프트 규칙 한 줄: 걷기가 발행 선언이 없는 구독 토픽에서 멈췄으면 그 이름이 목록에 있다 — 발행자 이름을 지어내지 말고 그 토픽 이름을 그대로.
- 테스트 먼저(RED → GREEN). 스윕 +6(1171). `code graph` 재생성 불필요.

#### R3-5u ③ (11-02) ✅ — 없는 경로엔 인덱스의 같은 이름 파일, 리드 스키마의 정수 인자 하한 1

- 측정 #30 재측정: `<PGM>`의 리드 읽기 실패 3/3회가 같은 틀린 경로(`src/pipelines/<처리기 파일>`, 실제 `src/processors/…`)와 `offset=0` — `fatal: path`만
  받고 같은 자리를 세 번 읽었다. 요청: 없는 경로에는 인덱스의 같은 파일 이름의 실제 경로를 함께 돌려주고, 리드 스키마의 offset·line에 하한 1.
- `DeployedCode._elsewhere` — 다른 레포에 같은 경로가 있으면 전처럼 그 서비스로 안내; 어느 레포에도 없으면 인덱스에서 **같은 파일 이름**의 모듈을
  ` — 인덱스에 같은 이름의 파일: <레포>:<경로>(service=…)[, …] — 그 path로 다시 내라`(3개까지, 넘으면 ` 외 N`). 인덱스가 이 레포의 그 경로를 알면 꾸미지
  않는다 — 배포 커밋과 인덱스가 다른 것이지 경로가 틀린 게 아니다. 리드의 `code.read`(`DeployedCode.read`) 경로다 — 사람용 CLI `code read`는 `RealCodeReader`에
  직결이라 이 꼬리도 R3-1c ③의 다른 레포 안내도 안 붙는다(전부터 그랬다; 보드로 확인은 `DeployedCode`를 CLI와 같은 조립으로 불러서).
- `lead._TASK_SCHEMA.params` — 열린 객체 그대로(strict 아님) `offset`·`line`·`limit`만 `integer, minimum 1`(`_range_problem`이 소켓 전에 거르지만 스키마가
  막으면 턴을 안 버린다) — **③-b에서 되돌렸다**(측정 #31 회귀).
- 테스트 먼저(RED → GREEN). 스윕 +4(1175). `code graph` 재생성 불필요. **R3-5u 끝** — 다음은 측정 #31 브리프(`code graph` 재생성 **불필요**).

#### R3-5u ③-b (11-03) ✅ — 리드 스키마의 params를 다시 자유형으로(측정 #31 회귀)

- 측정 #31 중단: 15건 모두 리드 작업 0 — 반려 92(필요한 인자 없음 63, 모르는 인자 29), 1라운드 `no_runnable`로 걷기만 보고 판정. ③이 `params`에 세 속성(하한 1)을
  적자 게이트웨이의 구조화 출력에서 모델이 **그 셋만** 채웠다(`code.read`에 `{"line": 50, "limit": 20}`만, `redis.get`·`code.config`에도 `limit`).
  `additionalProperties`를 안 적어도 자유형으로 안 간다.
- `_TASK_SCHEMA.params`를 `{"type": "object"}`로 되돌렸다. 0 인자는 전처럼 `_range_problem`이 소켓 전에 거르고 반려 사유가 다음 라운드 프롬프트로 돌아간다.
  액션별 인자 스키마를 쓰려면 action마다 `required`까지 묶는다 — 몇 속성만 따로 적지 말 것(코드 주석으로 남김).
- 테스트: 오프라인은 스키마 모양(`params == {"type": "object"}`); **실제 게이트웨이 한 턴**(`tests/live/test_live_llm.py`, `live_llm` — 사내에서만)은 integrate
  턴과 같은 `ask_json` + `response_schema(IntegrateReply)` 경로로 값을 다 준 `code.read` 태스크를 그대로 내게 하고 `service`·`path`·`line`이 다 실려 오는지 본다.
  여기서는 대본 어댑터로 그 테스트의 논리(다 실리면 통과, 셋만 오면 실패)만 확인했다.
- 테스트 먼저(RED → GREEN). 스윕 1175(사례 교체: 정수 하한 → params에 속성을 적는다). `code graph` 재생성 불필요. 다음은 측정 #31 재측정 — 브리프는 #31
  것 그대로, "스키마 주의" 문단만 무효.

#### R3-5v ① (11-03) ✅ — 재생 스냅샷: 스냅샷 밖 읽기는 실패, Kafka 띄엄 오프셋, 뜬 시각 고정

- 검토 회신(11-03) 2: R3는 그날 뜬 스냅샷의 재생 판으로 닫는다(평가자의 레포 밖 재생 도구). 제품 재생에 필요한 것 — Kafka 스텁의 실제 begin/end와 띄엄 오프셋,
  뜬 시각 고정 시계, 스냅샷 밖 읽기는 "없음"이 아니라 실패.
- 시드의 `snapshot`(`id`·`captured_at`(시간대 필수)·`complete`) 절이 있으면 재생(`stubs.Snapshot`, `snapshot_of`). 스텁의 관측 시각은 `captured_at`;
  `complete`에 없는 시스템은 스냅샷 밖 읽기가 `스냅샷 밖 — …` 실패 — Redis 키·scan·TTL, Mongo 컬렉션·목록, Kafka 토픽·꼬리·목록·그룹, REST 항목. 재생에서는
  있는 키의 TTL도 실패(`스냅샷에 TTL이 없다` — "만료 없음 -1"은 지어낸 사실). Kafka 토픽 시드의 `end`가 있는 꼴은 실제 begin/end와 오프셋 달린 뜬 메시지만:
  `offsets`는 실제 범위, 범위 안인데 안 뜬 오프셋·꼬리는 실패, 범위 밖은 전처럼 `보존 범위 밖`. REST는 `captures`(인자별)가 인자를 대조하고, 재생에서는 인자
  없는 옛 꼴을 안 쓴다(`스냅샷 형식 — …`). 다른 사이트 리더(`peers`)도 같은 머리를 본다. 옛 시드 꼴은 그대로.
- CLI: `_clock`은 재생이면 뜬 시각(앱 시간대로) — 케이스 시각·순찰 창·관측 시각; `_wall_clock`은 실시계 — LLM 어댑터(게이트웨이 429 대기)와 걷기의 초 상한.
  머리가 틀리면(시간대 없는 시각 등) `재생 스냅샷 머리가 틀렸다 — …`로 멈춘다. 꼴은 `stubs.py` 첫 docstring에 — 평가자의 변환기가 그 꼴로 쓴다.
- 보드에서 드러난 틀린 사실 하나(같이 고침): 입구가 템플릿 scan 실패를 버려 `후보 키가 없다 — 접수 끝점이 읽는 선언 키를 모른다(흐름 그래프)`를 적었다(선언은
  알았고 읽기가 실패) — 이제 `후보 키를 못 모았다 — scan 실패 N건: <머리>* (<사유>)`. 실접속에서 scan이 실패해도 같다.
- 측정판 확인: `palette-source-missing` 시드를 재생 꼴(Redis·Mongo complete, Kafka begin/end 꼴, REST captures)로 바꿔 `case walk` — 걷기 표가 같고 발생
  시각만 뜬 시각; Redis를 complete에서 빼면 입구가 scan 실패를 사유로 적는다.
- 테스트 먼저(RED → GREEN). 스윕 +15(1190). `code graph` 재생성 불필요.

#### R3-5v ② (11-03) ✅ — 다른 사이트 값이 댄 쓴 쪽은 이 사이트에서 그 파이프라인이 돌 때만

- 검토 회신(11-03) 3: `<포장 계획 클래스>`는 두 사이트에만 켜져 있는데 이 사이트 키의 쓴 쪽으로 채워 토픽까지 이었다. 채우기 전에 이 사이트 병합 config에서
  클래스 이름이 같은 파이프라인 항목의 켜짐을 보고, 아니면 "이 사이트 config에 그 파이프라인이 없다"를 사실로. `<PGM 클래스>`·`<설비 버전 클래스>`는 GBM 층에만
  있어 사이트별 배포 커밋을 git으로.
- 토폴로지 `pipelines`(`class_key`·`enabled_key` — 사내 이름은 사내 토폴로지에만). `DeployedCode.pipeline_here(클래스)` → 돌면 빈 문자열, 아니면 사실 한 줄:
  선언 없음 `이 사이트에서 도는지 확인할 선언이 없다(토폴로지 pipelines)` / 항목 없음 `이 사이트 config에 <W> 파이프라인이 없다` / 꺼짐 `… 꺼져 있다(<경로>=<값>)`;
  켜짐이 GBM 층에서만 오면(사이트 층이 그 잎을 안 적음) 이 사이트 배포 커밋의 그 클래스 파일을 `git show`해 AST에 `class <W>`가 없으면 `이 사이트 배포 커밋 <c>의
  <파일>에 <W> 정의가 없다 — 아직 배포되지 않았을 수 있다`(파일이 없으면 그 말). 사이트 층이 켰으면 git을 안 본다. 값이 점 표기(`<모듈>.<클래스>`)여도 끝 이름으로.
  던지지 않는다.
- 걷기 `peer_writer`: 값이 댄 인덱스 클래스를 `pipeline_here`에 묻고, 까닭이 오면(또는 확인이 던지면 `이 사이트에서 도는지 확인하지 못했다(<예외>)`) 채우지 않고
  주 줄 `<키>: 인덱스에 쓰는 함수가 없다(…) — <FCT>의 같은 키 <키> 값이 대는 <W> — <까닭> — 쓴 쪽을 채우지 않는다`(전처럼 `키가 없다`). `EngineDeps.pipeline_here`,
  CLI `case walk`·`case investigate`가 넘긴다(대본은 None — 확인 없이 전처럼).
- 측정판: GBM 층에 파이프라인 항목 둘 — `PaletteSeeder` 켬(gumi 배포 커밋에 정의가 있어 전처럼 채운다), `PaletteImporter` 끔 + sevt 층만 켬. 새 변형
  `palette-seeder-elsewhere`(sevt 값이 `PaletteImporter`를 댄다) — 보드 CLI에서 채우지 않고 `… 꺼져 있다(pipelines.palette_import.enabled=false)`.
- **사내 토폴로지에 `pipelines` 선언을 더해야 한다** — 없으면 다른 사이트 값으로 쓴 쪽을 채우지 않는다(그 사실이 주에 남는다).
- 테스트 먼저(RED → GREEN). 스윕 +14(1204). `code graph` 재생성 불필요.

#### R3-5v ③ (11-03) ✅ — 이름 목록이 레포 전체 스냅샷을 받지 않는다

- 검토 회신(11-03) 7: `<이름 목록>` 속도 — 걷기의 다른 사이트 조회가 이름 목록(`names_for`) 하나 때문에 레포 전체 git 스냅샷(사내 12초)을 받아 걷기 30초 상한을
  먹었다(동결 중에도 허용된 고침).
- `_layers_in`: 이미 받은 스냅샷이 있으면 거기서(`code graph`는 흐름 히트를 위해 어차피 받는다 — 사이트 28개 × 서비스 × 층은 그대로 메모리), 없으면 **받지 않고**
  층 파일만 `show`로 경로마다 한 번(`_layer_text`, `(레포, 커밋, 경로)` 캐시 — 사이트를 바꿔 다시 물어도 GBM 층은 다시 안 읽는다). 결과는 같다.
- 측정판: 보드 CLI 조립에서 gumi·sevt 이름 목록이 git 호출 12번(레포 둘의 층 파일 10개와 `.gitmodules` 둘), 레포 전체 스냅샷 0번 — 전에는 레포마다 스냅샷을 받았다(측정판 dt-core는 파일 30개라 시간 차이는 안 보이고, 사내는 레포가 커서 12초였다). `code graph`는 흐름 히트 전에 스냅샷을 먼저 받아 두어(`gather`) 층 파일을 show로 안 띄운다 — git 호출 수는 전과 같다.
- 테스트 먼저(RED → GREEN). 스윕 +4(1208). `code graph` 재생성 불필요.

#### R3-5v ④ (11-03) ✅ — 정체 감지(R4에서 당김)

- 검토 회신(11-03) 8: R4에서 정체 감지만 당긴다 — 라운드의 새 증거가 0(전부 반려·중복·실패)이면 사유를 주고 한 번 더, 또 0이면 판정; 열린 가설 0 + 새 작업
  없음으로도 판정. 한 턴 한 액션은 안 당긴다.
- State `progress_mark`(frame이 라운드 시작의 진척 — 증거 수 + 끝난(ok) 태스크 수)·`stalls`. integrate가 표시 뒤 진척이 없으면(새 증거도 끝난 읽기도 0 — 낸
  읽기가 전부 반려·중복·실패) `stalls`를 올리고 `<버려진 태스크>`에 사유 줄 `정체 — 라운드 N에서 새 증거 0(낸 읽기가 전부 반려·중복·실패) — 한 번 더: 다른 읽기를
  내거나 conclude`; 연달아 둘째면 리드가 continue여도 `stalled`로 판정. 진척이 생기면 0으로. 끝난 태스크를 같이 세는 이유: 실접속에선 성공한 읽기가 늘 증거를
  내지만, 대본의 "증거 없는 성공"까지 정체로 세면 그래프 테스트의 라운드 상한이 정체로 둔갑한다. 표시가 없는 State(직접 만든 것)는 안 센다.
- 리드가 continue여도 열린 가설이 0이고(가설이 있고 전부 supported/refuted) 이번에 새로 낸 작업이 없으면 `settled`로 판정 — 남은 대기 태스크는 리드가 다 닫은 뒤의
  남은 읽기다. 판정 재료의 끝난 이유: `두 라운드 연달아 새 증거가 없었다(…)`·`열린 가설이 없고 새로 낼 읽기도 없었다`.
- 판정 순서: LLM 실패 → 상한 → 리드의 conclude → 정체 둘째 → 가설 닫힘 → 돌릴 것 없음(`no_runnable`) — 정체 첫째는 사유만 주고 전처럼 간다(돌릴 것이 없으면
  그 라운드의 되묻기가 "한 번 더"였다).
- 테스트 먼저(RED → GREEN). 스윕 +9(1217). `code graph` 재생성 불필요.

#### R3-5v ⑤ (11-03) ✅ — 예시가 걷기의 칸을 한 라운드에 묶는다

- 검토 회신(11-03) 8: 한 턴 한 액션은 안 당긴다 — 라운드당 작업이 1.2라, 대신 한 라운드에 사다리 칸을 묶어 내게.
- `briefing.pending_rungs(walk, tasks)` — 걷기의 아직 안 낸 칸 `(action, 인자, 입력 증거)`를 셋까지(`WALK_RUNGS_PER_ROUND`). frame 예시는 홉 한 칸 대신 그 칸들,
  integrate 예시는 사다리 한 칸 대신 그 칸들(입력은 각 칸을 낳은 걷기 증거). 다 냈으면 전처럼 옛 사다리로 이어진다.
- 걷기의 칸은 입력이 이미 있는 증거(걷기가 멈춘 홉의 읽기)라 서로 기다리지 않는다 — 옛 사다리의 "한 라운드에 한 칸"(다음 칸의 입력이 이 칸의 증거라 같이
  보이면 게이트에 붙잡힌다)과 다르다.
- 받을 때 고정(pinned)도 묶음 전체로 넓혔다(`nodes._pins`) — R3-4 ②는 아직 안 돈 **첫 칸**만 달았다(둘째 칸은 다음 라운드에 첫 칸이 됐다). 묶어 내면
  둘째·셋째 칸은 그런 라운드가 없어 증거 본문이 예산에서 잘린다. 거부 기록이 견주는 홉(`_hop`)은 그대로 첫 칸.
- R3-4 ②의 테스트(`test_걷기의_칸들은_사다리가_한_라운드에_한_칸씩_밟고_낸_칸은_건너뛴다`)의 첫 단정은 두 칸으로 고쳤다 — 그 테스트가 박았던
  "한 라운드에 한 칸"이 이번에 바뀐 규칙이다(검토 회신이 바꿨다). 낸 칸을 건너뛰는 것·다 밟은 뒤 옛 사다리로 잇는 것은 그대로.
- 옛 사다리(`_ladder_step`)의 걷기 칸 분기(아직 안 낸 첫 칸과 그 입력)는 이제 닿지 않는다 — 안 낸 칸은 `pending_rungs`가 먼저 가져간다. 전체 스윕이
  그 분기의 두 사례를 초록으로 잡아(커밋 전) 분기를 지웠다: 여기 오면 칸은 다 냈고 **마지막 칸**의 결과로 잇는다. 그 "마지막 칸"은 어느 테스트도 안
  박고 있어서(첫 칸으로 바꿔도 초록) 묶음 테스트에 단정을 더했다. 사례 셋은 같은 변이로 새 자리에.
- 테스트 먼저(RED → GREEN). 스윕 +11(1228). `code graph` 재생성 불필요.

#### R3-5v ⑥ (11-03) ✅ — live `code_read` 한 턴을 리드 역할로도

- 검토 회신(11-03) 6: live `code_read` 한 턴은 통과(params에 service·path·line 전부)했지만 부른 모델이 판정 역할(기본 `llm`)이었다 — 리드 역할로도 한 턴.
- `tests/live/test_live_llm.py`: `lead_llm` 픽스처(`app.llm_for("lead")` — 역할 덮어쓰기가 없으면 기본과 같다)와 같은 한 턴을 그 어댑터로 부르는 테스트.
  `live_llm` 마커라 기본 실행에서 빠진다(deselected 27 → 28). 사내: `pytest tests/live -m live_llm -k code_read -v`(두 역할 다).
- 소스 변경 없음 — 스윕 그대로(1228). 여기서는 수집만 확인했다(게이트웨이가 없다).

#### R3-5v ⑦ (11-03) ✅ — 네이티브 함수 호출 옵션(`response_format: "tools"`)

- 검토 회신(11-03) 6·8: 게이트웨이는 두 역할 다 tools를 받는다(tool_calls, 인자 셋). 네이티브 함수 호출은 액션별 required 스키마 옵션으로 만들어 재생 A/B로만 고른다.
- `llm.response_format`(역할마다 덮어쓸 수 있다)에 `tools` — 기본은 그대로 `json_schema`. 켜면 어댑터 둘이 같은 함수(`llm_format.request_fields`)로 답 스키마를
  함수 하나의 인자로 보내고 `tool_choice`로 그 함수를 강제한다(`response_format`은 안 보낸다). 답의 글은 그 함수의 인자 원문 — http는 `message.tool_calls`,
  chat_model은 스트림이면 `tool_call_chunks`의 인자 조각을 모으고 비스트림이면 `additional_kwargs.tool_calls`(없으면 파싱된 `tool_calls`). 스키마 없는 자유
  질문엔 안 얹는다. `ask_json`의 파싱·재시도는 그대로다.
- 켠 어댑터는 `per_action`이 참 — `ask_json`이 액션 턴(frame·integrate)에 `per_action_task_schema()`를 보낸다: 액션마다 `action` 상수, `params`는 그 액션의 인자로
  닫고(`additionalProperties: false`) 필수 인자는 required, 그 묶음들의 anyOf. 측정 #31의 교훈(몇 속성만 따로 적으면 그것만 채운다)대로 액션 단위로 묶었다.
  판정 턴은 전처럼 케이스마다의 닫힌 스키마.
- 가짜 게이트웨이가 tools를 받으면 tool_calls로 답한다(비스트림 한 번, 스트림은 인자 두 조각). http·chat_model(비스트림·스트림) 셋을 같은 테스트로.
- A/B: `config/app.json`의 `llm_roles.lead.response_format`만 `tools`로 바꾼 트리와 그대로인 트리를 같은 재생 판으로. 사내 게이트웨이가 anyOf·`const`를 받는지는
  그 판의 첫 턴이 말한다(거부면 오류 원문).
- 테스트 먼저(RED → GREEN). 스윕 +9(1237), 옛 앵커 셋(두 어댑터의 `response_format` 얹기·설정 기본값) 같은 변이로 재지정. `code graph` 재생성
  불필요. **R3-5v 끝** — 다음은 재생 판 브리프.

#### R3-5w ① (11-03) ✅ — 다른 사이트 이름 목록은 번들에서, 걷기 시계 전에

- 측정 #31 b: 이 사이트 이름 목록의 첫 생성이 12초(레포 전체 git 스냅샷, git 약 45회)였고 걷기 30초 상한 안이라 상한 멈춤 3. 평가자 요청: 번들의 사이트별 이름
  목록을 쓰고(`code graph`가 이미 푼다) 준비 비용은 시간 상한 밖으로. R3-5v ③은 스냅샷 대신 층 파일만 읽게 했지만 그 git도 걷기 시계 안이었다.
- `code graph`가 사이트마다 그 사이트의 이름 목록 **전부**를 번들 `sites/<fct>.names.json`(`kind`·`key_path`·`value`·`services`)에 둔다 — 덮은 값(`sites/<fct>.json`)을
  가르려고 어차피 푸는 목록이다(스냅샷에서 병합, git은 안 는다). `graph_build.write_site_names`·`read_site_names`(없으면 None — 안 만든 사이트).
- `_peer_reader(…, bundle=)`가 리더를 **만들 때** — 걷기 시계가 돌기 전 — 이 사이트와 같은 GBM 다른 사이트들의 목록을 번들에서 읽는다. 번들에 없는 사이트만 전처럼
  `names_for`(층 파일)로, 그 사이트를 처음 물을 때. `case walk`·조사 둘 다 번들 자리(`_graph_dir`)를 넘긴다.
- 옛 스윕 사례 둘 재지정: `read_site`의 "없으면 None" 앵커가 `read_site_names`와 겹쳐 앞줄까지; "CLI가 peer 리더에 이름 목록을 안 준다"는 번들과 `names_for`
  둘 다 빼는 변이로(측정판은 이제 번들에서 이름을 읽어 `names_for`만 빼면 안 보인다 — 그 빠짐은 번들 없는 사이트의 경로다).
- 테스트 먼저(RED → GREEN). 스윕 +6(1243). **`code graph` 재생성 필요** — 옛 번들엔 `sites/<fct>.names.json`이 없어 전처럼 층 파일로 간다(틀리지는 않고
  느릴 뿐).

#### R3-5w ② (11-03) ✅ — 라우터가 유형별로 나눠 보내는 토픽의 행은 정상이 아니라 모름

- 측정 #31 a: `<PGM 케이스>` 0/3 — 토픽 홉은 이어졌지만 `<원천 토픽>`은 라우터가 여러 유형을 나눠 보내는 토픽이라 `정상 — … 남은 메시지 10만`이 그 유형의
  메시지가 오는지를 말하지 않았고, 판정이 그 줄을 근거로 `<처리 서비스>`를 탓했다. 평가자 최소안(동결 안): 걸은 클래스가 라우터 유형표를 거쳐 받으면 토픽 행은 모름.
- 토폴로지 `pipelines.router`(`RouterSpec` — `type_enum`·`pipeline_enum`, 두 열거의 클래스 이름; 사내 이름은 사내 토폴로지에만). `DeployedCode.routed_types(클래스)`:
  이 사이트 병합 config에서 클래스 키 값이 그 클래스인 파이프라인 항목의 이름 → 그 이름을 값(또는 이름)으로 가진 파이프라인 열거 멤버 → 유형표 짝
  `(<유형>.X, <파이프라인>.Y, …)`(배포 커밋에서 `git grep` 한 번 + 그 파일들 AST)에 있으면 `유형 <N>개가 섞인 토픽 — <그 클래스의 유형들> 유형의 메시지 수는
  세지 않았다`. 짝에 없거나 유형이 하나뿐이면 빈 문자열, 선언이 없으면 빈 문자열(전처럼). 확인이 실패하면 `라우터 유형표를 확인하지 못했다(…)` — 정상이라
  쓰지 않게. 클래스마다 한 번.
- 걷기: 구독 토픽 행(걸은 클래스의 것·없는 키의 쓴 쪽의 것 둘 다)에서 남은 메시지가 있고 그 사실이 있으면 `모름 — <사실> · 보존 범위 … · 남은 메시지 …`(나쁨도
  정상도 아니다). 걸은 클래스면 못 본 입력(`입력을 다 못 봤다 — W(<토픽> 유형별 메시지 수 모름)` — `입력이 다 정상`이라 쓰지 않는다), 쓴 쪽이면 멈춤 꼬리에 그
  사실. 비었으면 어느 유형도 안 왔으니 그대로 `비었다`(나쁨). `EngineDeps.routed`, `case walk`·조사가 `code.routed_types`를 넘긴다.
- 측정판: `common/router.py`(유형 열거 `FeedKind` 셋, 파이프라인 열거 `Pipeline`, 짝 목록 — 사내 모양, 이름은 지어냈다)와 토폴로지 `pipelines.router`.
  `palette-source-missing`의 `mx.alarm.main` 행이 `모름 — 유형 3개가 섞인 토픽 — PALETTE 유형의 메시지 수는 세지 않았다 · …`이 됐다.
- **그 유형만 세기**(tail의 `<유형 필드>`로 유형별 메시지 수)는 동결 예외라 하지 않았다 — 사람 결정 대기.
- 옛 스윕 사례 일곱 같은 변이로 재지정(걸은 클래스 토픽 행의 셈·발행 선언 칸, 걷기 노드·`case walk`의 배선 둘, 측정판 토폴로지 둘, 걷기 노드 호출).
  측정판 테스트(`tests/test_board_walk.py`)와 `local_case` 테스트의 토폴로지 사본에도 `router`를 더했다.
- 테스트 먼저(RED → GREEN). 스윕 +14(1257). `code graph` 재생성 필요(① 때문 — ②는 인덱스를 안 바꾼다). **사내 토폴로지에 `pipelines.router` 선언 추가.**

#### R3-5x ① (11-04) ✅ — 선언이 비어 꺼진 기능은 기동을 막지 않는 주의로

- 측정 #32 사전 점검 1: 토폴로지에 `pipelines`가 없으면 다른 사이트 채우기를 전부 거절하고 라우터 판별도 꺼지는데, 걷기마다 주 한 줄뿐이라 운영자가 몰랐다.
- `boot.pipeline_notice(topology)` — `pipelines`가 없으면 `토폴로지 pipelines 선언 없음 — 다른 사이트 채우기·라우터 판별 꺼짐`, `router`만 없으면
  `토폴로지 pipelines.router 선언 없음 — 라우터 판별 꺼짐`. `boot.boot_notices`가 GBM마다(서비스 없는 트리는 말하지 않는다) 모아 `boot`이 `⚠ [knowledge/<gbm>
  topology] …`로 찍는다 — **오류가 아니다**(종료 코드 그대로): `validate_boot`은 기동을 거부하는 자리이고 선언 값은 사내 토폴로지에만 있어 리포 트리에서는 늘
  나온다. 주의 때문에 기동이 막히면 사람이 기동 검증을 통째로 끈다. `code status`도 머리줄 아래 같은 줄(역시 종료 코드에 안 센다).
- `code doctor`라는 명령은 없다 — 네트워크 없이 코드·번들 상태를 진단하는 것이 `code status`다.
- 테스트 먼저(RED → GREEN). 스윕 +5(1262). `code graph` 재생성 불필요.

#### R3-5x ② (11-04) ✅ — 옛 번들(사이트 이름 목록 없음)을 `code status`가 말한다

- 측정 #32 사전 점검 2: 번들에 `sites/<fct>.names.json`이 없으면(옛 번들) 걷기의 다른 사이트 조회가 조용히 층 파일로 돌아가 걷기마다 약 3.6초였다.
- `code status`의 그래프 절: 이 사이트와 같은 GBM의 활성 사이트들(걷기가 묻는 사이트) 중 이름 목록 파일이 없는 사이트를
  `⚠ 번들에 사이트 이름 목록 없음(<사이트들>) — code graph --gbm <gbm> 다시`로. 측정판에서 sevt 파일을 지우고 `code status`로 봤다.
- 걷기 끝 줄에는 안 넣었다 — 같은 사실이 걷기마다 반복될 뿐이고, 고칠 자리(`code graph`)는 `code status`가 말하는 곳이다.
- 테스트 먼저(RED → GREEN). 스윕 +3(1265). `code graph` 재생성 불필요.

#### R3-5x ③ (11-04) ✅ — 유형표는 (레포, 커밋)마다 한 번

- 측정 #32 사전 점검 3: `routed_types`가 클래스마다 git grep·show를 다시 띄웠다(걷기 하나에 35번 호출, 약 1.3초). 배치의 첫 걷기는 캐시가 차가워 44.5초로 시간
  상한에 걸렸다(다시 돌리면 22초). 상한 값은 그대로, 비용만 줄인다.
- `DeployedCode._router_table(레포, 커밋, 라우터)` — 파이프라인 열거 멤버와 짝 목록을 (레포, 커밋, 두 열거 이름)마다 한 번 풀어 둔다. 클래스마다 다른 것은 그
  클래스의 파이프라인 항목 이름뿐이라 그것만 클래스마다 본다(층 파일은 이미 경로별 캐시). 못 읽으면 전처럼 던지고 `routed_types`가 그 사실로 바꾼다 — 실패는
  캐시하지 않는다. 진짜 git 레포에서 클래스 넷을 물어 grep 1번·`.py` show 2번(파일 둘)인 것을 센다(전에는 grep 4번).
- 참고(바꾸지 않았다): 걷기의 단일값 검사(`filter_lines`)는 등록(`register`)을 찾으려고 레포 스냅샷을 받는다 — 차가운 첫 걷기의 큰 몫일 수 있다. 측정에서 걷기
  초가 여전히 상한 가까이면 그 자리를 본다.
- 테스트 먼저(RED → GREEN). 스윕 +1(1266). `code graph` 재생성 불필요.

#### R3-5x ④ (11-04) ✅ — L1(정체 감지)·L2(사다리 칸 묶기) 카운터를 트레이스에

- 측정 #32 사전 점검 4: 정체 감지(R3-5v ④)와 사다리 칸 묶기(⑤)의 효과를 가를 수 있게 커밋별 카운터를 트레이스에.
- 리드의 트레이서 훅이 액션 턴(frame·integrate)마다 **열한째 인자**로 `{"stalled": 0|1, "rungs": N}`을 넘긴다 — 앞 라운드가 정체라 사유를 받은 턴인가
  (`state.stalls`), 이 턴의 예시에 묶인 걷기 칸 수(`pending_rungs`). 판정 턴은 None. 어댑터의 턴 통계(열째)와 섞지 않았다(그 dict를 그대로 단정하는 테스트가 있다).
- 트레이스 파일 머리에 `카운터: 정체 사유 <0/1> · 묶은 칸 <N>`. `case trace` 요약 끝에 케이스 합계 `L1·L2 카운터: 정체 사유를 받은 라운드 <a> · 묶은 칸 <b>(라운드
  <c>개)` — 재시도(같은 라운드·같은 턴)는 한 번만 센다. 카운터 줄이 없는 옛 트레이스엔 이 줄도 없다. 진짜 트레이서가 쓴 파일을 요약에 넣어 확인한다.
- 트레이서 행이 열하나가 돼 행을 열로 풀던 옛 테스트(`test_트레이스가_시도마다_날것을_건넨다`)를 열하나로 고쳤다.
- 테스트 먼저(RED → GREEN). 스윕 +8(1274). `code graph` 재생성 불필요. **R3-5x 끝.**

#### R3-5y ① (11-04) ✅ — 검증 사실 한 줄(최상위 인용의 잘림 · 다른 레포 코드)

- 측정 #32 회신의 답 1: high를 받칠 근거가 없는 판을 다음 판부터 이 줄로 센다(동작 변경 없음).
- `nodes.verdict_facts` — 최상위 원인 기준 `최상위 인용 잘림 a/b · 다른 레포 코드 c/d`. 잘림 = 인용 id 중 `complete=False`인 증거, 다른 레포 = 인용한 코드 증거
  (`_root_code_repos` — `caveat_code_repos`와 같은 셈: 태스크의 `repo`·`service` 인자) 중 component 레포 밖. component가 서비스가 아니면(external 등) `다른 레포 코드
  해당 없음(component가 서비스가 아니다)`, 최상위 원인이 없으면 `최상위 원인 없음`.
- verify가 판정이 정해진 길(통과·강등, 대본 경로 포함)에서 State `verify_facts`에 남기고, 판정 블록(`verdict_lines`)이 검증 줄 아래 `검증 사실: …`로 찍는다. 되묻는
  길은 다음 판정을 다시 본다. 진짜 CLI(`case investigate`) 출력에 그 줄이 나오는지 끝까지 확인한다.
- verify의 패치를 `{"verify_problems": []}`와 통째로 견주던 테스트 여덟 줄은 `_untouched`(판정이 패치에 없고 문제도 없다)로 — 뜻은 그대로다.
- 옛 스윕 사례 다섯 같은 변이로 재지정(verify의 반환 줄들·강등 줄, 레포 인자 줄이 `_root_code_repos`와 겹쳐 들여쓰기까지).
- 테스트 먼저(RED → GREEN). 스윕 +5(1279). `code graph` 재생성 불필요.

#### R3-5y ② (11-04) ✅ — 유형 세기 포트: `KafkaInspectorPort.count_type`

- 측정 #32 회신의 답 2(5): 세기는 Kafka 읽기 포트의 **메서드 하나** — 한 번 부르면 ProbeResult 하나, 인자 `topic`·유형 칸(`field`, 점 경로)·값들·N(`max_messages`)·
  T(`max_seconds`). 걷기 안에서 tail·message_at을 여러 번 부르지 않는다. 녹화·재생은 인자별 결과 하나로 맞는다.
- 실어댑터: `tail`과 같은 연결·같은 읽기 전용(assign·seek, `group_id=None`, `enable_auto_commit=False`). 파티션마다 끝에서 최대 N건을 끝까지 세고, T초나 빈 응답
  셋에서 먼저 멈추면 그 까닭(`stopped`)과 잘린 봉투. 셈은 `TypeTally` 한 곳 — 실어댑터(받는 대로)와 스텁(시드에서)이 같은 규칙·같은 모양을 낸다: 파티션별
  보존 범위·센 범위(`from`~`to`)·센 수·유형 칸 든 수·맞은 수, 센 창의 첫·마지막 메시지 시각, 가장 최근 맞은 메시지(파티션·오프셋·시각), `whole`(보존 범위 전부를
  셌나). 유형 칸 값은 **문자열로** 견준다(정수 9도 "9" — 라우터가 그 값으로 가른다). 칸이 없거나 값이 스칼라가 아니거나 JSON이 아니면 센 수에는 들고 유형 칸
  든 수에는 안 든다 — 선언한 칸 이름이 틀렸을 때 "0건"을 가려내는 재료(③의 문장).
- 스텁: 재생 꼴 토픽(`end`가 있는 시드)은 시드의 `type_counts`(인자별 결과)만 — 인자(유형 칸·값들·N·T)가 다르면 `스냅샷 밖`. 재생 꼴이 아니면(측정판·테스트)
  시드 메시지에서 센다. 형식은 스텁 첫 docstring에.
- 포트 표면 테스트에 `count_type`(쓰기 동사 아님).
- 테스트 먼저(RED → GREEN) — 가짜 aiokafka로 창·값 비교·유형 칸 없는 메시지·최근 메시지·시간 상한·빈 응답·그룹 미참여, 스텁의 셈과 녹화 맞추기. 스윕
  +10(1289). `code graph` 재생성 불필요.

#### R3-5y ③ (11-04) ✅ — 유형 세기 액션 `kafka.count_type {topic, class}`: 셀 값은 코드가 유형표에서, 결과는 문장 하나

- 측정 #32 회신의 답 2(3): 리드 액션의 인자는 `{topic, class}`뿐이다. 셀 유형 칸·값은 실행기가 코드의 유형표에서 푼다
  (`DeployedCode.type_count_spec(클래스)` → `(유형 칸, 셀 값들, 유형 멤버 이름들)` 또는 못 세는 까닭). 리드가 `values`를 대면 등재 검사가 `모르는 인자`로 막는다.
  LLM이 값을 지어내지 않게 하려는 것이다. 걷기가 같은 인자로 이미 냈으면 기존 중복 검사가 반려한다.
- 셀 값은 유형 열거 멤버의 **값**이다. 라우터가 그 값으로 가르기 때문이다(이름이 아니다). 문장은 멤버 이름으로 말한다(실행기가 결과에 `types`를 얹는다). 정수 값도
  리터럴이다(문자열로 견준다). 값이 리터럴이 아니면(`auto()` 등) `셀 값을 모른다`로 끝낸다.
  유형 열거가 짝 목록과 다른 파일에 있어도 찾는다(유형표 grep에 `class <유형 열거>`를 더했다 — 같은 한 번의 grep).
- 유형 칸은 토폴로지 `pipelines.router.type_field`(점 경로)다. 사내 이름은 사내 토폴로지에만 둔다. 없으면 `유형 칸 선언 없음 — 셀 수 없다`로 둔다.
  행은 지금처럼 모름으로 남는다.
- 상한 N·T는 config `investigation.type_count_max`(기본 20000)·`type_count_seconds`(기본 8.0)다(답 2(5) — 녹화와 재생의 인자가 같아야 녹화가 맞는다).
  CLI의 두 실행기 조립이 둘 다 넘긴다.
- 결과 문장 `type_count_status(data, error)` → `(문장, 나쁜가, 멈춤 토막)`. 같은 문장이 증거 머리와 (④의) 걷기 행에 쓰인다. 본문에는 파티션별 보존·센 범위·수를 싣는다.
  - 0건이고 보존 범위 전부를 셌다 → `비었다 — X 0건, 보존 범위 a~b 전부(n건, 첫~마지막 시각)` (나쁨).
  - 0건이고 N건 창만 셌다 → `비었다 — X 0건, 최근 n건(오프셋 a~b, 첫~마지막 시각)만 셌다 — 그 앞은 안 셌다` (나쁨, 답 2(1)).
  - k건 → `정상 — X k건, 최근 n건(…) 중, 가장 최근 그 유형 메시지 오프셋 o, 시각 t`.
  - 시간 상한·빈 응답에서 멈췄다 → `모름 — X 세다 멈춤(n건까지 0건, 까닭)`. 읽기 실패 → `모름 — 유형 세기 실패 — …`.
  - 창에서 유형 칸이 든 메시지가 0건 → `모름 — 유형 칸 f이 든 메시지 0건(…) — 선언을 확인` (답 2(2)). 칸 이름이 틀렸을 때 "그 유형이 없다"는 틀린 사실이 되지 않게 한다.
  - 센 창의 오프셋과 첫·마지막 메시지 시각을 늘 붙인다(답 2(1) — 창이 몇 시간인지 몇 주인지가 나쁨의 무게를 정한다). 파티션이 여럿이면 `p0 a~b, p1 c~d`로 적는다.
- 테스트 먼저(RED → GREEN): 유형표에서 값 풀기(정수·`auto()`·선언 없음·라우터 밖·다른 파일의 열거), 실행기의 액션(값 풀기·config 상한·`values` 거부·코드 번들 없음),
  문장 여섯 갈래. 스윕 +26(1315). 기존 사례 셋을 같은 돌연변이로 다시 겨눴다(`elif task.action in SUMMARY_ONLY` 등).
  CLI가 config 상한을 넘기는지는 ④의 보드 판(걷기가 실제로 세는 판)에서 지킨다. `code graph` 재생성은 필요 없다.

#### R3-5y ④ (11-04) ✅ — 걷기의 유형 세기: 섞인 토픽 행에서만, 0건이면 `구독 토픽에 그 유형이 없다`로 멈춘다

- 측정 #32 회신의 답 2: 걷기 동결의 예외이며 사람 승인을 받았다. 라우터가 유형별로 나눠 보내는 토픽 행(R3-5w ②의 `모름 — 유형 N개가 섞인 토픽 …`)에서만 센다.
  센 클래스의 유형만 센다. 걸은 클래스의 구독 토픽과 없는 키를 쓰는 클래스의 구독 토픽 두 길 다 해당한다. 인자는 `kafka.count_type {topic, class}`뿐이고,
  셀 값과 N은 실행기가 푼다(③). 걷기가 같은 인자로 이미 냈으므로 리드가 다시 내면 기존 중복 검사가 반려한다.
- 행 상태는 센 문장(③의 `type_count_status`)이고, 행의 증거도 센 결과다. 근거 칸에 `그 클래스의 유형만 셌다`를 적는다.
  - 0건이면 나쁨이다. 멈춤은 `구독 토픽에 그 유형이 없다 — <토픽>(<유형> 0건(<센 범위>) · <구독 클래스> · <발행 선언>)`이다.
    토픽은 비지 않았으므로 `구독 토픽이 비었다`와 다른 말을 쓴다. 우리 밖 토픽이면 이 멈춤도 바깥 쪽 자리(`outside_topic`)다 — 발행자가 그 유형을 안 보냈다.
  - k건이면 그 입력을 본 것이다. 걸은 클래스는 `입력이 다 정상`에 들 수 있다. 없는 키의 쓴 쪽이면 멈춤 꼬리 토막이 `<유형> k건/n건`이다.
  - 세다 멈췄거나 못 셌으면 여전히 모름이다. 못 본 입력에 그 토막(`<토픽> <유형> 세다 멈춤(n건까지 0건)` 등)을 적는다.
- 사다리 칸(답 2(4)): 셌으면 그 토픽의 `kafka.tail` 칸을 비운다(0건이면 칸은 그 클래스 본문뿐).
  셀 수 있었는데 상한으로 못 셌으면 tail 대신 `kafka.count_type {topic, class}` 칸이다.
  세기가 꺼졌으면(유형 칸 선언 없음) 전처럼 tail이다 — 리드가 내도 셀 칸 이름을 몰라 못 센다.
- 예산: 세기는 걷기의 시간 상한(30초) 안이다. 남은 시간이 T보다 적거나 읽기 상한이면 안 센다. T를 줄여 세지 않는 이유는 녹화와 재생의 인자가 같아야 하기 때문이다(답 2(5)).
  그 사실은 주(`<클래스>: <토픽>의 유형을 안 셌다 — 걷기 남은 시간 s초 < 유형 세기 상한 T초`)에 남긴다.
  머리줄과 `case walk` 꼬리에 `(유형 세기 n번 s초)`를 따로 적는다(`Walk.counts`·`count_seconds`).
- 켜는 조건: 토폴로지가 `pipelines.router.type_field`를 선언했을 때만이다. CLI `_type_count_seconds`가 그때만 `EngineDeps.type_count_seconds`(config T)를 넘긴다.
  선언이 없으면 세지 않는다 — 셀 때마다 `유형 칸 선언 없음` 실패 한 건이 읽기 수를 먹지 않게 하려는 것이다.
- 측정판: 라우터에 `"type_field": "feed"`, 원천 메인 토픽 메시지에 `feed`(alarm·audit — palette 없음)를 넣었다.
  `palette-source-missing` 보드(`case walk`)에서 `mx.alarm.main | 발행 선언: batch, processor, sink | 비었다 — PALETTE 0건, 보존 범위 0~5 전부(5건) · 구독 PaletteSeeder […]`를 확인했다.
  멈춤은 `구독 토픽에 그 유형이 없다 — mx.alarm.main(PALETTE 0건(보존 범위 전부 5건) · …)`, 칸은 `PaletteSeeder` 본문 하나다.
  보드 테스트는 앱 config `type_count_max: 4`로 CLI가 config N을 넘기는지까지 본다(`최근 4건(오프셋 1~5)만 셌다`).
- 테스트 먼저(RED → GREEN): 걸은 클래스의 길(0건·k건·멈춤·꺼짐), 남은 예산·센 초, 없는 키의 쓴 쪽의 길(k건·0건·상한으로 못 셈·꺼짐), 바깥 토픽 자리, 보드, CLI의 켜는 조건.
  스윕 +24(1339). 기존 사례 아홉을 같은 돌연변이로 다시 겨눴다(걷기 노드 인자·행 증거 `hev`·측정판 토폴로지 등). 사내는 토폴로지에 `type_field`만 더하면 된다 — `code graph` 재생성은 필요 없다(라우터 선언은 번들이 아니라 실행 때 토폴로지에서 읽는다).

#### R3-5y ⑤ (11-04) ✅ — B-전부 상한: 최상위가 인용한 코드가 전부 component 레포 밖이면 high → medium

- 측정 #32 회신의 답 1: 네 판을 합치면 B-전부(최상위가 인용한 코드가 전부 component 레포 밖) high가 2회였고 둘 다 틀렸다. 맞은 high는 0건이었다.
  기준(맞은 high가 0건인 칸만 채택)대로 B-전부 → medium을 넣는다. A-전부(인용 증거가 전부 잘림)는 0회라 효과가 없어 넣지 않는다.
  "하나라도" 규칙(B-하나)은 쓰지 않는다 — 제 레포 코드가 하나라도 있으면 그대로다.
- `nodes.cap_foreign_code(verdict, plan_tasks=, service_repos=)`가 확신 상한 medium과 caveat
  `최상위가 인용한 코드 n건이 전부 component <서비스>의 레포(<레포>) 밖이다(<레포들>) — 확신 상한 medium`을 붙인다. 되묻지 않는다 — 한도다.
  - 레포 셈은 ①의 검증 사실 줄·`caveat_code_repos`와 같다(`_root_code_repos` — 코드 태스크의 `repo`·`service` 인자, 없으면 안 센다).
  - 밖: external, component가 서비스가 아님(견줄 레포가 없다), 인용 코드 0건, 이미 medium 이하.
- verify의 상한 사슬 맨 앞에 둔다. 다른 상한(연결·못 본 멈춤 등)이 먼저 깎으면 이 caveat이 안 붙기 때문이다. 대본 경로(`check_discovery=False`)는 다른 상한처럼 밖이다.
  검증 사실 줄은 그대로 센다(`다른 레포 코드 c/d`).
- 테스트 먼저(RED → GREEN): 전부 다른 레포(code.read의 service·code.grep의 repo), 하나라도 제 레포, 인용 코드 0건, external, 서비스 아닌 component, 이미 medium,
  verify 노드의 사슬. 기존 판정 테스트·벤치 시나리오는 그대로 통과했다(이 상한에 걸리는 판이 없다). 스윕 +8(1347). 상한 사슬의 기존 사례 둘을 같은 돌연변이로
  다시 겨눴다. `code graph` 재생성은 필요 없다.

#### R3-5z ① (11-04) ✅ — 유형 세기 끝 창 고침: 최근 쪽부터, 모든 갈래에 창, `끝 n건`과 얼마나 전, fetch 상한, 바이트·초

- 측정 #33 1: 실어댑터가 끝−N으로 seek하고 앞으로 읽어서, 시간 상한에서 멈춘 세기가 창의 가장 오래된 끝을 셌다(부른 시각보다 14시간 전 3분치). 이제는 파티션마다 끝에서
  조각씩 **뒤로** 물러나며 읽는다. 첫 조각은 5건이고 그 뒤 두 배씩이며, 끝에서 N건에서 멈춘다. 멈추면 가장 최근 쪽이 남는다.
- 센 범위는 조각 그대로 적는다(`spans`, 최근 쪽부터). 다 읽은 조각은 끝에 이어 붙고, 멈춘 조각은 읽은 데까지 따로 남는다. 범위는 메시지 오프셋이 아니라 읽은
  자리로 적는다 — 압축 구멍은 빈 것이 아니다.
  - 조각 끝이 구멍이면 그 뒤 레코드가 오는 것으로 조각이 끝난 줄 안다.
  - 다음 조각으로 옮긴 배치에 남은 옛 자리 레코드는 새 조각의 것으로 치지 않는다.
  - 다 센 파티션과 셀 것이 없는 파티션은 멈춰 둔다(pause). seek 안 한 파티션은 처음부터 오고, 다 센 파티션은 이미 센 쪽을 또 받기 때문이다.
- fetch 상한: 세기에서만 파티션당 4MB로 올린다(기본 1MB — 277KB 메시지면 왕복마다 3건 남짓). 조각 끝을 넘어 받는 양도 이만큼까지라 무작정 키우지 않는다.
- 결과에 읽은 바이트(`bytes`), 센 초(`seconds`), 부른 시각(`called_at`)을 담는다. 증거 본문 끝 줄에도 `읽은 바이트 … · …초 · 부른 시각 …`을 적는다.
- 문장(`type_count_status`):
  - 모든 갈래(멈춤 포함 — 멈춘 문장에 창이 없었다)에 센 범위·첫·마지막 메시지 시각·`마지막 메시지는 부른 시각보다 <n초·분·시간·일> 전`을 붙인다.
  - 창은 `최근`이 아니라 `끝 n건`이고, 전부를 셌으면 `보존 범위 전부 n건`이다. 측정 #33의 `최근 456건(01:34~01:53)`은 부른 시각보다 13시간 전이었다.
  - 멈춘 갈래: `모름 — <유형> 세다 멈춤(끝 n건까지 0건 — <창> · <사유>)`. 센 것이 없으면 `센 메시지 없음`.
  - 이전 녹화의 모양(`from`·`to`)도 읽는다.
- 스텁은 같은 셈 한 곳(`TypeTally`)을 쓰고, 끝에서 N건을 한 범위로 적는다. 인자는 그대로라 #33 녹화의 세기 결과도 아직 맞는다(②에서 인자가 바뀐다).
- 테스트 먼저(RED → GREEN): 가짜 aiokafka로 멈춤에서 최근 쪽이 남고 멈춘 조각이 따로인지, 다 센 파티션 멈춤, 압축 구멍과 같은 배치의 옛 레코드, fetch 상한, 바이트·초·부른 시각을 본다.
  문장은 모든 갈래·분·일·이전 모양을 보고, 실행기 증거 본문도 본다. 기존 기대 문구 `최근 n건`은 `끝 n건`/`보존 범위 전부 n건`으로 바꿨다.
  스윕 +19(1366). 문장·실어댑터의 기존 사례 열은 같은 돌연변이로 다시 겨눴다.
  측정판 `palette-source-missing` 보드는 그대로 `비었다 — PALETTE 0건, 보존 범위 0~5 전부(5건)`이다. `code graph` 재생성은 필요 없다.

#### R3-5z ② (11-04) ✅ — 유형 세기 시각 표본: 끝 창이 0건이면 부른 시각 기준 여러 시점에서 파티션당 20건

- 측정 #33 1: 정답이 "그 유형이 3주 넘게 안 온다"인 케이스는 끝의 연속 창 하나로는 답할 수 없다.
  회신의 답 1(가): 시점은 −1시간·−6시간·−1일·−3일·−7일·−14일·−21일과 보존 범위 처음이고, 시점마다 파티션당 20건, 표본에만 쓰는 시간 상한은 따로 둔다
  (config `investigation.type_count_sample_ages`·`type_count_sample_messages`·`type_count_sample_seconds`, 기본 20초).
- **녹화 호환**: 시점은 부른 시각 기준 **상대 초 목록**으로 포트 인자에 든다(`count_type(…, sample_ages, sample_messages, sample_seconds)`). 절대 시각은 결과에만 담는다.
  녹화 때와 재생 때 시계가 달라도 인자가 같아야 녹화가 맞기 때문이다. 스텁의 녹화 맞추기도 표본 인자까지 본다 — 표본 인자 없이 뜬 이전 녹화는 표본을 청한 부름과
  안 맞는다(평가자가 새로 뜬다).
- 실어댑터: 끝 창이 0건이고 전부가 아닐 때만 표본을 센다.
  - 시점 → 오프셋은 `offsets_for_times`다(읽기 전용, 그룹·커밋 없음). 시점마다 그 창의 파티션만 열고 나머지는 멈춰 둔다.
  - 세지 않고 까닭을 적는 시점(`samples_skipped`): 끝 창 안(이미 셌다), 보존 처음보다 앞선다(보존 처음 창이 센다), 앞 시점과 같은 자리(그 사이에 메시지가 없다).
  - 그 유형을 본 창에서 멈춘다 — 그 창이 "마지막으로 본 창"이고, 더 오래된 창은 답을 안 바꾼다.
  - 표본 상한에 닿으면 멈춘다. 창 사이에서 닿으면 다음 시점은 묻지 않고, 창을 읽다 닿으면 그 창은 읽은 데까지다.
  - 창마다 같은 셈(`TypeTally`)을 쓴다: 센 범위·센 수·맞은 수·첫·마지막 시각·그 시점의 절대 시각. `sample_bytes`·`sample_seconds_used`도 남긴다.
- 스텁: 시드 메시지에는 시각이 없어 표본을 지어내지 않는다. 표본을 청했으면 `sample_note: 스텁은 시각으로 seek하지 않는다`를 남기고, 문장에 `표본 안 셈(…)`이 붙는다.
- 문장(답 1(나)):
  - 끝 창 0건 + 표본 전부 0건 → 나쁨: `비었다(표본) — <유형> 0건: 끝 n건(…) · 표본 k창(1시간~21일 전, 보존 처음), 창마다 파티션당 20건, 0건 — <창마다 시각 범위와 센 수>`.
  - 표본에서 보면 `· 마지막으로 본 창: <시점> <시각 범위> n건 중 k건, 가장 최근 그 유형 메시지 <시각>`을 붙인다. 끝 창을 끝까지 셌으면 그 창이 0건이라 나쁨 그대로이고,
    끝 창이 멈췄으면 그 사이를 못 셌으니 모름이다.
  - 표본이 상한에 멈춰 다 못 셌으면 0건이어도 모름이다(전부가 아니다).
  - 멈춤 토막: `<유형> 0건(표본 k창)`·`<유형> 마지막으로 본 창 <시점>`.
- 테스트 먼저(RED → GREEN):
  - 가짜 aiokafka(분당 한 건, `offsets_for_times`): 상대 초 인자·절대 시각은 결과에만·건너뛰는 세 까닭·본 창에서 멈춤·창 사이와 창 안의 상한.
  - 스텁의 녹화 맞추기와 `sample_note`, 문장 다섯 갈래, 실행기가 config 표본 인자를 넘기는지.
  - 측정판 보드: CLI가 표본 인자를 넘겨 `표본 안 셈`이 붙는다.
  - 스윕 +21(1387). 기존 사례 다섯은 같은 돌연변이로 다시 겨눴고, tail의 빈 배치 앵커 둘은 표본 쪽 변수 이름을 바꿔 다시 하나가 되게 했다. `code graph` 재생성은 필요 없다.

#### R3-5z ③ (11-04) ✅ — 유형 세기 자리: 걷기가 끝난 뒤 멈출 자리의 섞인 행만, 읽기 수·30초 상한 밖

- 측정 #33 1: 걷기 중에 세면 읽기 하나를 써서 한 사이트 걷기가 한 홉 짧아졌다(행 하나를 잃음). 표본 상한(기본 20초)이 들면 끝 창 T(8초)와 합쳐 걷기 30초 안에서는 돌 수 없다.
- 이제 걷기는 섞인 토픽 행을 걸으며 세지 않고 적어 둔다. 걷기가 끝나면 멈출 자리(가장 깊은 나쁜 홉 — 없으면 대상 키 홉)에서 나간 섞인 행만 센다.
  걸은 클래스의 구독 토픽과 없는 키를 쓰는 클래스의 구독 토픽 둘 다 해당한다.
  - 많아야 두 번이다(`MAX_COUNTS` — 세기 한 번이 T + 표본 상한, 기본 28초까지).
  - 세기는 읽기 수와 시간 상한 밖이고(태스크 번호만 걷기 읽기 뒤로 잇는다), 자기 상한만 쓴다.
  - 센 결과로 그 행(상태·나쁜가·증거·근거)과 기록을 바꾼다. 기록은 걸은 클래스의 못 본 입력과 읽은 입력 수, 없는 키 쪽의 멈춤 꼬리 토막과 범위다.
  - 0건이면 그 행이 나쁨이 되어 멈출 자리를 다시 고른다(`구독 토픽에 그 유형이 없다`).
  - 멈출 자리 밖의 섞인 행은 안 센다 — 측정 #33 회신에서 제안한 "그 토픽 행이 멈춘 자리일 때만"이다.
  - 걷기가 상한에서 멈췄으면 세지 않는다.
- 걷기 중 "남은 예산 < T면 안 센다"와 그 주는 없앴다(걷기 안에서 세지 않는다).
- 멈출 자리의 섞인 행인데 세기 수 상한으로 안 셌으면, 없는 키 쪽 칸은 tail 대신 `kafka.count_type {topic, class}`다.
- 걷기에 넘기는 것은 켜짐뿐이다(`run_walk(count_types=)`·`EngineDeps.count_types`·CLI `_counts_types(code)` — 유형 칸 선언이 있을 때만). 상한(T·표본)은 실행기가
  config에서 쥔다.
- 측정판 `palette-source-missing` 보드: 걷기 읽기 10 → 9(세기가 읽기 수에서 빠졌다)이고, 행·멈춤·칸은 그대로다.
- 테스트 먼저(RED → GREEN): 걷기가 25초를 써도 센다(30초 상한 밖), 읽기 수에 안 든다, 멈출 자리 밖의 섞인 행은 안 센다, 멈출 자리의 셋 중 둘만 세고 하나는 세기 칸,
  CLI 켜짐 조건. 기존 걷기 세기 테스트는 켜짐 인자만 바꿔 그대로 통과한다.
  스윕 +8(1395). 없앤 동작을 겨누던 사례 넷은 새 동작을 겨누는 사례로 바꿨고(세기를 읽기 수에 센다, 멈출 자리 밖도 센다, 상한으로 안 센 행의 세기 칸,
  켜짐 조건), 나머지는 같은 돌연변이로 다시 겨눴다. 이름이 바뀐 테스트 셋의 id도 고쳤다. `code graph` 재생성은 필요 없다.

#### R3-5z ④ (11-04) ✅ — 리드 쪽: 유형 이름은 토픽이 아니다, `kafka.*`의 topic이 유형 이름이면 받기 전에 반려

- 측정 #33 1: 리드가 메시지 유형 이름을 토픽으로 넣었다. 그 이름이 섞인 행 문구에 있어서 "찾은 이름" 검사도 통과했고, 읽기는 없는 토픽으로 실패했다.
  (리드가 낸 `kafka.count_type` 셋은 걷기와 같은 인자라 중복 반려됐다 — 평가자 정정, 설계대로다.)
- 섞인 행 문구(`DeployedCode.routed_types`): `유형 N개가 섞인 토픽 — <유형들> 유형의 메시지 수는 세지 않았다(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는
  kafka.count_type {topic, class})`.
- 받기 검사: `DeployedCode.type_names()`는 걸으며 푼 유형표의 유형 열거 멤버 이름이다(푼 표가 없으면 빈 집합). 그것을 `EngineDeps.router_types`로 frame·integrate의
  받기 검사(`_accept_tasks(not_topics=)`)에 넘긴다.
  `kafka.*`의 `topic`이 그 이름이면 `topic='<이름>'은 라우터의 메시지 유형 이름이지 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic: <걷기 표의 섞인 토픽>,
  class: <받는 클래스>}`로 거부한다. 대본 경로(`router_types` 없음)는 전처럼이다.
- CLI: `case walk`와 `case investigate`가 코드 자리에서 받는 것(이 사이트 확인·라우터 판별·유형 세기 켜짐·라우터 유형 이름)을 한 묶음 `_code_deps(code)`로 쓴다.
  한쪽 조립에만 새 칸을 넣으면 다른 쪽은 조용히 전처럼 돈다(규율 8과 같은 까닭).
- 테스트 먼저(RED → GREEN): 섞인 행 문구, 유형 이름 모으기, 받을 때 거부(다른 토픽은 받음·유형표를 모르면 전처럼), frame·integrate가 넘기는지, CLI 묶음과 두 조립이 그것을 쓰는지를 본다.
  스윕 +7(1402). 받기 검사·CLI 조립의 기존 사례 일곱은 같은 돌연변이로 다시 겨눴다. `code graph` 재생성은 필요 없다.

#### R3-5z ⑤ (11-04) ✅ — 성공으로 비워 씀: 상태 자리 선언, 걷기가 거기서 멈춤, 결함 아님 조건 (a), 0 확인 주의

- 측정 #33 3: 걷기가 `<계획 키>`(행 0, 상태 성공)를 읽고 그 쓴 쪽을 쫓다 `읽기 15 상한`으로 끝나 inconclusive가 됐다. 배지 처리기는 계획을 거쳐 거르므로 계획이 0행이면 배지가
  비는 것이 맞다.
- 토폴로지 형식(평가자가 정해 달라고 한 것): `"value_status": {"field": "<상태 자리 — 값 안의 점 경로>", "success": ["<성공 값>", …]}`. 사람이 사내 토폴로지에 넣는다.
  없으면 전처럼이다.
- 걷기: 입력 키 홉이 비었고(나쁨) 그 값의 상태 자리가 성공 값이면 행에 `<상태> — 쓴 쪽이 성공으로 비워 썼다(<자리>=<값>)`을 붙인다. 그 쓴 쪽으로는 올라가지 않는다.
  멈춤은 `성공으로 비워 썼다 — <키>(쓴 쪽 <클래스> [<서비스>])`이고, 칸은 그 쓴 쪽의 `code.resources`다(쓴 쪽을 모르면 그 키의 `code.uses`).
  상태 자리가 성공 값이 아니거나 선언이 없으면 전처럼 올라간다.
- 결함 아님 조건(답 3 — 고를 수 있게만, 고를지는 판정이 증거로):
  - (a)에 이 멈춤을 넣었다.
  - 근거(c)는 그 키를 **읽는** 클래스의 코드 증거와 비워 쓴 값의 증거다 — 쓴 쪽으로는 안 걸었다.
  - 이 멈춤으로 not_a_defect가 나가면 주의 줄 `걷기가 '성공으로 비워 썼다'에서 멈췄다 — 0이 업무상 맞는지는 사람이 확인(상류 고장인데 쓴 쪽이 성공으로 비워 쓰는 경우가 있다)`이 붙는다.
- 배선: `DeployedCode.value_status()` → CLI `_code_deps` → `EngineDeps.value_status` → `run_walk(value_status=)`.
- 측정판: 토폴로지에 `value_status: {field: metadata.state, success: [done]}`(측정판의 이름)을 넣었다. 새 변형 `palette-empty-done`은 palette-empty와 같되 팔레트 값에
  `metadata.state: done`이 있다.
  보드(`case walk`)에서 `alarm:palette | PaletteLoader [dt-core(서비스 3개 공유)] | 빈 배열 (colors) — 쓴 쪽이 성공으로 비워 썼다(metadata.state='done')`를 확인했다.
  멈춤은 `성공으로 비워 썼다 — alarm:palette(쓴 쪽 PaletteLoader [dt-core(서비스 3개 공유)])`, 칸은 `code.resources name='PaletteLoader' repo='dt-core'` 하나이고, 원천 색 키까지
  올라가지 않는다.
- 테스트 먼저(RED → GREEN): 걷기(성공 값·다른 값·선언 없음), 결함 아님 조건과 주의 줄(결함 아님일 때만), 보드, CLI 묶음.
  기존 결함 아님 테스트의 문제 문구 기대를 새 문구(`'입력이 다 정상'이나 '성공으로 비워 썼다'에서`)로 바꿨다.
  스윕 +14(1416). 측정판 토폴로지·걷기 노드·결함 아님의 기존 사례 아홉은 같은 돌연변이로 다시 겨눴다. `code graph` 재생성은 필요 없다.

#### R3-5z ⑥ (11-04) ✅ — A 쓰기 경로: 키 없음 행의 쓴 쪽 칸과 멈춤에 코드 쓰기 줄 토픽 → 구독 · 선언 서비스 → 키

- 측정 #33 2 패턴 A: 걷기가 `키가 없다 — …(쓰는 <쓰는 클래스> …)`로 멈췄고, 판정은 "`<처리 서비스>`가 Kafka에만 쓰고 Redis에 안 쓴다 → logic_bug"였다. 실제로는 명령을
  토픽으로 내고 `<적재 서비스>`가 키에 쓴다.
- 걷기: 없는 키를 쓰는 클래스의 `code.resources`(구독 토픽을 찾으려고 이미 읽는다)에서 **쓰기 구간**의 토픽을 뽑는다(`outputs_in` — 쓰기 줄의 메서드 자리 같이).
  토픽마다 그 토픽을 config로 구독하는 서비스(`consuming_map`) 중 그 키를 선언한 서비스(`declaring_map`)를 찾는다.
  - 이어지면 `→ <토픽>(코드의 쓰기 줄 <파일>:L<줄>) → <서비스들>(config 구독 선언 · 이 키를 선언) → <키>`.
  - 이어진 길이 하나라도 있으면 그것만 적는다. 없으면 이어진 데까지 적는다: `→ <토픽>(…) → 구독 선언 n곳 중 이 키를 선언한 곳 없음`, 또는 `→ 구독 선언 없음`.
  - 셋까지 적고 나머지는 `외 n`이다. 값으로 안 풀린 config 경로(`….topic.<이름>`)는 토픽이 아니라 뺀다. 쓰기 줄에 토픽이 없으면 전과 같다.
  - 사실만이다. 그 토픽을 읽지도, 그 서비스로 걷지도 않는다. 읽기 수는 그대로다.
- 표시: `Hop.write_path`(새 필드)가 쓴 쪽 칸 꼬리에 붙는다(`<클래스> [<서비스>] → …`). 멈춤은 `키가 없다 — <키>(쓰는 <클래스> [<서비스>] → … · 구독 …)`이다.
  `Hop.service`에는 안 섞는다 — 판정 번역이 그 글자로 서비스를 찾는다. 후보도 그대로다.
- 실제 소비자 확인: `output/`의 측정판 사본에서 `SourceSink.run`이 `mx.alarm.main`에도 내도록 한 줄 넣고 커밋했다(측정판 픽스처는 안 바꿨다 — 키 없음 쓴 쪽 중 토픽에 쓰는
  클래스가 측정판에 없다). 그 뒤 `code graph` → `case walk`(source-missing)로 확인했다.
  행은 `alarm:source:L1 | SourceSink [processor] → mx.alarm.main(코드의 쓰기 줄 processor/source_sink.py:L21) → batch, processor, sink(config 구독 선언 · 이 키를 선언) → alarm:source:L1 | 없음`이고,
  멈춤에도 같은 길이 붙는다(측정판 config는 레포 하나를 세 서비스가 공유해 셋 다 구독·선언이다). 측정판 그대로의 변형은 전과 같다.
- 테스트 먼저(RED → GREEN): `outputs_in`(쓰기 구간만, 넘김 표시, 눕힌 글), 걷기(이어짐 · 둘 · 선언 안 함 · 구독 없음 · 이어진 것만 · 안 풀린 경로 · 읽는 토픽 · 다른 사이트 값으로 채운 쓴 쪽).
  스윕 +16(1432).

#### R3-5z ⑦ (11-04) ✅ — B 통과 n/m: 단일값 비교식 자리의 입력을 그대로 견준 수, 빈 행, 멈춘 클래스 입력의 그 필드 빈 행 — 걷기 주와 검증 사실 줄

- 측정 #33 2 패턴 B: 걷기가 `입력이 다 정상 — <파이프라인> (단일값이 든 비교식 <파일>:L<n>)`로 멈췄다. 판정 서술은 "원천 `<필드>`가 공백이라 '-'로 채워져 L<n>에서
  전부 걸렸다"고 정답을 말하는데, component는 '-'를 채운 코드를 골랐다.
- 걷기: 첫 리터럴 줄(`!=` 거르는 줄)을 잡을 때 그 입력 행을 그 비교식으로 **그대로**(값을 바꾸지 않고, 행마다) 견준다. 사실 줄은
  `비교식 <파일>:L<n> — 그 입력 <키> 그대로 견주면 통과 n/m · 그 필드가 빈 행 k`이다(빈 값 = 없음·필드 없음·빈 문자열·공백뿐).
  - 멈춘 자리가 그 입력이거나 그 단일값이 그대로 이어진 홉(`같은 단일값 … (아래 홉과 같다)`)이고 걸은 클래스가 그 쓴 쪽이면 덧붙인다. 그 클래스 입력에서 그 필드가 빈 행이다:
    그 필드가 든 입력마다 `<입력> k/m`. 어느 입력에도 그 필드가 없으면 `멈춘 <클래스>의 입력에 <필드> 필드가 없다`이다.
  - 코드가 비교 전에 값을 바꾸면(빈 값 → '-') 입력 그대로의 수는 코드가 본 수와 다르다(회신에서 말한 주의) — 그래서 채운 쪽의 입력을 따로 적는다.
  - `==` 줄은 그 값을 남기는 쪽이라 걷기가 멈춤 자리로 안 잡는다. 같은 값 행이라 통과는 늘 m/m이라 안 적는다.
- 표시: `Walk.facts`(새 필드)가 주 뒤에 같은 `주:`로 찍힌다 — 걷기 표·`case walk`·조사 프롬프트·판정 블록 모두(병합 주가 아니라 판정용에도 남는다).
  검증 사실 줄(`verify_facts`)의 꼬리에 `걷기 사실: …`(여럿이면 ` / `)로도 실린다 — 판정이 무엇이든(원인 없음·서비스 아님 포함). 규칙은 없다 — 판정 하향은 이 줄의 효과를 한 판 잰 뒤에.
- 측정판 c-2형(chain-filtered, `case walk`로 확인): `주: 비교식 batch/components.py:L11 — 그 입력 alarm:domain:L1 그대로 견주면 통과 0/5 · 그 필드가 빈 행 0 · 멈춘 SourceMerger의 입력에 state 필드가 없다`.
  '-'는 SourceMerger의 `RowFiller`가 채운다 — 원천 묶음까지 '-'가 이어지고 채운 쪽 입력 셋엔 그 필드가 없다는 것이 이제 표에 보인다.
- 테스트 먼저(RED → GREEN): 걷기(멈춘 클래스 입력의 빈 행 · 그 필드 없음 · 더 위에서 멈춤 · 이어진 단일값 홉에서 멈춤 · 분모 · 비교식 없음), 검증 사실 줄(세 갈래 꼬리 · 걷기
  사실 없음 · verify 노드), 보드 c-2형의 주 기대를 새 줄로.
  스윕 +22(1454). 걷기 반환·`Walk.lines`의 기존 사례 셋은 같은 돌연변이로 다시 겨눴다.

#### R3-5z ⑧ (11-04) ✅ — C 날짜 줄: 멈춘 클래스 입력의 날짜 꼴 필드 중 코드가 읽는 필드의 가장 늦은 값과 부른 날의 차

- 측정 #33 2 패턴 C: `<날짜 기준 필터>`(현재 주기를 찾는 함수)가 어제 날짜뿐인 입력을 전부 지웠다. 오늘 활동이 없는 정상 상태였는데, 판정은 logic_bug/stale_data를 골랐다.
- 평가자 덧붙임대로 날짜는 **멈춘 클래스 코드가 읽는 필드**에서 고른다. 입력엔 처리 시각처럼 오늘인 필드가 따로 있어, 아무 필드나 고르면 "0일 전"이 나온다.
- 날짜 꼴: 비지 않은 값이 **전부** ISO 날짜(뒤에 시각이 붙어도)나 `YYYYMMDD` 문자열이고 날짜로 서는 필드만이다(11-99는 아니다).
- 코드가 읽는 필드: 단일값 조회(`filter_lines`)와 같은 범위(그 클래스 파일 + 진입에서 닿는 부모 파일 + 이은 컴포넌트 클래스 파일)에 이름이 리터럴로 든 것이다(`FilterScan.read` — 새 칸).
  속성 접근(`df.f`)은 못 본다. 가른 가지의 인자(service·repo)로 묻는다.
- 걷기: 걸은 클래스에서 멈췄으면(`입력이 다 정상`·`입력을 다 못 봤다`·`입력을 모른다`) 그 클래스가 읽은 입력마다 날짜 꼴 필드의 가장 늦은 값을 뽑는다.
  사실 줄은 `멈춘 <클래스>의 입력 날짜(코드가 읽는 필드): <입력> 가장 늦은 <필드> <값> — 부른 날 <날>보다 N일 전`이다(같은 날·N일 뒤도 그대로, 여섯까지).
  - 부른 날은 그 입력 증거의 시각(`as_of`)이다. 재생이면 녹화 시각이다 — 걷기의 시계는 지금이라 안 쓴다. 시각이 없으면 차는 안 적는다.
  - 읽는 필드를 못 풀면(조회 없음·조회 실패·못 이은 컴포넌트) `(코드가 읽는 필드를 못 풀어 날짜 꼴 필드 전부)`로 다 적는다. 풀었는데 하나도 안 읽으면 줄이 없다.
  - ⑦의 사실 줄과 같은 자리(`Walk.facts` → 걷기 주 · 검증 사실 줄 꼬리)다. 규칙은 없다.
- 실제 소비자 확인: 측정판 그대로는 `SummaryRefresh`가 `occ_date`를 안 읽어 줄이 없다(맞는 동작이다). `output/`의 사본(healthy)에서 그 클래스에 `occ_date`로 오늘 행만 남기는
  한 줄을 넣고 `code graph` → `case walk`로 확인했다. 결과는 `주: 멈춘 SummaryRefresh의 입력 날짜(코드가 읽는 필드): alarm:domain:L1 가장 늦은 occ_date 2026-11-04T05:51:03 — 부른 날 2026-11-04와 같은 날 · alarm:source:L1 …`이다.
- 테스트 먼저(RED → GREEN): 날짜 꼴 판정(빈 값·섞인 값·없는 날짜·문자열 아님), 걷기(읽는 필드만 · 못 풀면 전부 셋 · 안 읽으면 없음 · 시각 없음 · 뒤 · 날짜 꼴 없음 · 걸은 클래스 아닌 멈춤 · 가른 가지 인자),
  어댑터의 `read`. 스윕 +17(1471). 어댑터 반환의 기존 사례 하나는 같은 돌연변이로 다시 겨눴다.

#### R3-5z ⑨ (11-04) ✅ — 실패 사유·후보: 없는 경로에 경로 끝 이름과 맞는 클래스를 정의한 파일, 실패한 읽기의 중복 반려에 앞 읽기의 사유

- 측정 #33 4: 리드가 부모 클래스 파일 경로를 지어냈다(없는 파일). 같은 실패 읽기를 또 내고 정체로 끝났다. 실제 경로는 이미 읽은 파일의 import 줄에 있었다.
  실패한 읽기를 또 내면 중복 반려에 "그 결과는"이 비어 있었고(증거가 없다) 실패 사유도 안 붙었다.
- `code.read`가 git에서 실패하면 꼬리(`_elsewhere`)에 같은 파일 이름(R3-5u ③)에 더해 **경로 끝 이름과 맞는 클래스를 정의한 파일**을 댄다.
  `base_pipeline.py` ↔ `BasePipeline`처럼 밑줄·대소문자를 떼고 같은 이름이다. 같은 파일 이름이 먼저, 합쳐 다섯까지, 나머지는 `외 n`(전엔 셋)이다.
  문구는 `— 인덱스에 같은 이름의 파일: … · 경로 끝 이름과 맞는 클래스를 정의한 파일: <레포>:<경로>(class <이름>, service=…) — 그 path로 다시 내라`이다. 경로가 없다고 단정하지는 않는다.
- 중복 반려: 결과가 없는 중복(앞 읽기가 실패했다)이면 `— 앞 읽기 <id>가 실패했다: <사유>`를 붙인다. 사유는 한 줄로 눕혀 400자까지다 — 없는 경로면 위 후보가 그 안에 있다.
  결과가 있는 중복은 전처럼 `그 결과는 …`이다. frame·integrate가 같은 표(`_failed_of`)를 넘긴다.
- 실제 소비자 확인: `code read` CLI는 git을 바로 읽어 꼬리가 없다. 그래서 조사와 같은 조립(`_code_if_ready` — 측정판 번들의 인덱스가 붙는다)으로 `code.read batch common/line_reader.py`를
  물었다. 결과는 `fatal: path … — 경로 끝 이름과 맞는 클래스를 정의한 파일: dt-core:common/readers.py(class LineReader) — 그 path로 다시 내라`이다(공유 레포라 서비스는 안 붙는다).
- 테스트 먼저(RED → GREEN): 어댑터(클래스 후보 · 같은 이름과 함께 · 다섯 · 없음), 받기(실패 사유 · 결과가 있는 중복 · 400자), frame·integrate 배선.
  스윕 +13(1484). 같은 이름 파일의 기존 사례 둘은 같은 돌연변이로 다시 겨눴다.

#### R3-5z ⑩ (11-04) ✅ — 짧게 재시도의 추가 본문: `brief_extra_body`(역할별 덮어쓰기), `## 짧게` 재시도에만 요청 본문 맨 위에

- 측정 #33 4 결정(평가자): 판정 length 15번이 모두 빈 답이었다(출력 16,000이 생각). 게이트웨이의 추론 인자로 생각을 끄면 출력 2토큰이다.
  생각 끄기는 length 실패 뒤의 `## 짧게` 재시도에서만 쓰고, 첫 시도는 그대로다. 끄는 본문 조각은 코드에 키 이름을 박지 않고 사내 config에서 역할별로 받는다. 헤더는 안 건드린다.
- 설정: `LlmConfig.brief_extra_body`(기본 빈 사전)이다. 역할별로는 기존 덮어쓰기 그대로 `llm_roles.<역할>.brief_extra_body`이다.
  요청의 뼈대 키(`model`·`messages`·`stream`·`response_format`·`tools`·`tool_choice`)는 못 덮는다 — 기동에서 거부한다(규율 6).
- 배선: `ask_json`이 `## 짧게`로 바꾼 시도에만 `LlmPort.ask(…, brief=True)`를 넘긴다(안 바꾼 시도는 전처럼 물어 brief를 모르는 어댑터도 돈다).
  어댑터 둘이 같은 자리에 얹는다 — http는 `body.update`, chat_model은 OpenAI 클라이언트의 `extra_body`(요청 본문 맨 위에 합친다)다.
  얹은 키는 답의 `extra_body`에 남고, 턴 통계를 거쳐 트레이스의 `턴:` 줄 끝에 `· 추가 본문 <키>`로 찍힌다(얹은 턴에만).
- 실제 소비자 확인: 테스트의 게이트웨이 대역(실제 HTTP — 소켓에 나간 본문을 기록한다)에서 http·chat_model(스트림 켬·끔) 셋 다 확인했다.
  brief 시도에만 본문 맨 위에 `chat_template_kwargs`가 실리고, 답 형식(`response_format`)과 메시지는 그대로, 헤더 집합은 같았다.
- 테스트 먼저(RED → GREEN): 어댑터 셋(얹음·안 얹음·설정 없음·헤더), 설정(기본·뼈대 거부·역할별), `ask_json`(짧게 재시도에만·형식 재질문은 아님·대본 기록), 트레이스 줄.
  스윕 +15(1499). 리드의 묻기·턴 통계의 기존 사례 셋은 같은 돌연변이로 다시 겨눴다.

#### R3-5z ⑪ (11-04) ✅ — 다음 태스크 id: frame·integrate 케이스 칸 끝 줄, 이미 있는 id 반려에 다음 빈 id

- 측정 #33 4: 리드 계약 위반 103 중 둘째로 많은 것이 "이미 있는 태스크 id를 다시 냈다" 23이다. 평가자 질문: 리드가 다음 빈 id를 모르는 탓인가 — 보여 주면 줄어드는지 봐 달라.
- frame·integrate 프롬프트의 케이스 칸 끝에 한 줄: `다음 태스크 id: t-<n>부터 — 이미 있는 id(t-1~t-<n-1>)는 다시 내면 받지 않는다`(아직 없으면 `t-1부터`만).
  예시의 id도 같은 번호부터다(전부터). 판정 프롬프트는 태스크를 안 내니 없다.
- 반려: `t-<k>: 이미 있는 태스크 id를 다시 냈다 — 받지 않는다 — 다음 빈 id는 t-<n>`. 같은 답에서 받은 id까지 센다 — 되묻기에서 바로 고쳐 낸다.
- 효과는 #34의 반려 수로 잰다(평가자 질문의 답은 그 수다).
- 테스트 먼저(RED → GREEN): 브리핑(frame·integrate 끝 줄, 판정엔 없음, 빈 케이스), 받기(다음 빈 id — 같은 답에서 받은 id 포함). 스윕 +6(1505).

#### R3-5z ⑫ (11-12) ✅ — 발행 경로 호출은 토픽 쓰기, 사이트 이름 바꾸기를 레포마다 (측정 #34 사전 점검: 쓰기 경로 0건)

- 측정 #34 사전 점검: A 꼬리 0건이었다. 인덱스의 `[topic]` 자원이 전부 구독 읽기였고, 처리기 61곳의 `<명령 DTO>(topic=config.get(<발행 토픽 경로>), …)` → `<저장소>.save(command)`는
  키 쓰기로만 잡혔다. 발행 경로 호출은 R3-5s ③ 때 요청이 구독뿐이라 일부러 뺐었다.
- 인덱스: `config.get(…, "producer", "topic", "<이름>")` 경로 호출은 그 함수의 **토픽 쓰기**다. 구독 경로가 늘 읽기인 것과 짝이다 — 경로가 방향을 말한다.
  - 넘긴 동사는 키처럼 흐름(R3-5r ①)으로 찾는다. DTO 생성자를 지나 대입 뒤 처음 닿는 `save`, 바로 넘긴 `send`가 그것이다. 못 찾아도 쓰기이고 동사만 비운다.
  - 이름은 key_path이고(GBM 이름에 있으면 그 값), 사이트 행이 바꾼다. 같은 줄의 GBM 이름이 동사 없는 줄이라 읽기로 섰으면 쓰기로 바꾸고, 이미 쓰기면 그대로 둔다.
  - 키워드 인자 `topic=`에 한정하지 않는다 — 발행 경로 호출이면 어느 자리든 같다(위치 인자로 `send`에 넘긴 것도).
  - `code.resources`·`code.uses` 줄 끝은 토픽이면 ` · 토픽을 실어 save()로 넘긴다`이다(키는 전처럼 `키를 조립해`).
- 사이트 이름 바꾸기를 레포마다(`flow.site_renames_by_repo` → `Index.renamed(…, by_repo=)`): 같은 key_path를 레포마다 다른 값으로 쓰면 사이트 전체 표는 못 바꾼다.
  측정판의 `topic2`는 dt-core에선 감사 토픽, dt-api에선 api 감사 토픽이다. 그러면 경로 그대로 남아 걷기의 쓰기 경로가 끊긴다.
  자원은 늘 한 레포의 심볼에 붙으니, 그 레포 서비스들의 값이 하나면 그 레포 자원만 바꾼다. 레포 안에서도 갈리면 안 바꾼다(측정 #16 P0-b).
  조사 조립(`_code_if_ready`)과 `code` 질의(`_symbol_index`)가 같다.
- 걷기: 쓰기 경로는 사이트 값으로 못 바꾼 발행 경로도 빼지 않는다. `→ 토픽 경로 <경로>(코드의 쓰기 줄 …) → 값을 모름(사이트 선언에서 못 바꿨다)`로 적는다(이어진 길이 있으면 그것만).
- 같은 save가 키 쓰기와 토픽 쓰기를 함께 가져도 걷기·판정은 그대로 맞다. 걷기는 읽기 구간만 입력으로 보고, 쓴 쪽 고르기(`code.uses`의 쓰기 줄)는 전과 같다.
  토픽 쓰기는 쓰기 경로의 재료가 될 뿐이다. 흐름 그래프와 발행 선언(`producing_map`)은 인덱스를 안 본다.
- 측정판: 사내 발행 모양의 클래스 `FeedCommander`(`processor/feed_command.py`)를 넣었다. 어느 걷기에도 안 닿는다.
  `code resources`와 조사 조립 둘 다 `gumi.alarm.audit [topic] … · 토픽을 실어 save()로 넘긴다`이다(레포마다 바꾼 값).
  흐름 그래프 요약의 "config에만 있는 이름"이 2 → 1이 됐다. grep은 토큰만 보고 레포를 안 가른다 — dt-api의 api 감사 토픽에 dt-core의 이 줄이 코드 엣지로 붙는다.
  흐름 그래프의 기존 한계이고, 걷기의 발행 선언은 config 엣지만 본다.
- 실제 소비자 확인: `output/`의 측정판 사본에서 `SourceSink`를 사내 모양으로 바꿨다 — `SnapshotCommand(topic=…producer.topic2, key=…)` → `repository.save`. 그 뒤 `code graph` → `case walk`(source-missing)로 확인했다.
  행과 멈춤에 `SourceSink [processor] → gumi.alarm.audit(코드의 쓰기 줄 processor/source_sink.py:L21) → batch, processor, sink(config 구독 선언 · 이 키를 선언) → alarm:source:L1`이 나왔다.
  그 클래스의 쓰기 구간엔 키(`· 키를 조립해 save()로 넘긴다`)와 토픽(`· 토픽을 실어 save()로 넘긴다`)이 함께 있다.
- 테스트 먼저(RED → GREEN): 인덱스(DTO+save·send·동사 없음·GBM 이름 읽기→쓰기·이미 쓰기·이름 바꾸기·쓰는 쪽·넘김 표시), 레포마다 이름 바꾸기(flow·index),
  걷기(못 바꾼 발행 경로), 측정판(CLI·조사 조립), 측정판 파일. R3-5s ③의 "발행 경로는 자원 아님" 단정을 쓰기로 바꿨다.
  스윕 +19(1524). 기존 사례 아홉은 같은 돌연변이로 다시 겨눴다. "발행 경로도 구독으로 적는다"는 뜻이 뒤집혀 "구독·발행 아닌 토픽 경로도 받는다"로 바꿨다(픽스처에 그 줄 하나).
  **`code graph` 재생성 필요**(인덱스가 바뀐다).

#### R3-5z ⑭ (11-13) ✅ — 그래프 빌드 비용: 받는 쪽 표, 가족 한 번, 발행 경로 동사는 그 함수 안에서 (측정 #34 재생 걷기: 재생성 3분 → 11분 37초)

- 측정 #34 재생 걷기: ⑫ 뒤 `code graph` 재생성이 11분 37초였다(지난번 약 3분). 사내 레포는 이 환경에 없어 합성 레포(베이스 하나, 하위 클래스 N개, 클래스마다 헬퍼 호출 20개)로 쟀다.
- 원인 셋(코드 확인):
  - `exact_callers`는 부를 때마다 `edges_to`로 엣지 전체를 훑었다. 넘긴 동사를 부르는 쪽까지 찾는 흐름(R3-5r ①)이 그 훑기를 반복한다.
  - `attr_literals`는 `self.<속성>` 읽기마다 가족(자기·조상·후손)을 다시 만들었고, 겹침을 리스트로 봐 가족 수의 제곱이었다.
  - ⑫의 발행 경로 동사 찾기가 키와 같은 흐름이라, 값이 `return`으로 나가면 부르는 쪽(재정의 사슬·프로퍼티 가족)까지 올라가며 위 둘을 다시 탔다.
- 고침:
  - 자원 단계 처음에 받는 쪽 → exact `calls` 엣지 표를 한 번 만든다. 엣지는 이 단계 전에 다 섰다.
  - 가족은 클래스마다 한 번(집합으로) 만들어 둔다.
  - 발행 경로의 넘긴 동사는 그 함수 안에서만 찾는다. 방향은 경로가 말하고 동사는 줄 끝 사실이라 부르는 쪽까지 올라갈 값이 없다.
    값을 돌려주는 헬퍼의 발행 경로는 동사 없는 쓰기다. 같은 함수에서 DTO를 거쳐 save에 닿는 사내 모양은 전처럼 `save`다.
- 결과는 같고 시간만 준다:
  - 합성 레포: N=400 6.39초 → 0.98초, N=800 38.69초 → 2.36초. 자원 전부(JSON 덤프)가 전후 같다.
  - 측정판 `code graph`의 `symbols.json` 심볼 109개가 전후 같다.
- 테스트 먼저(RED → GREEN): 자원 단계가 `edges_to`를 안 부르고 결과가 같다(넘긴 동사를 부르는 쪽까지 찾는 픽스처), 발행 경로 동사는 그 함수 안에서만,
  후보(candidate) 호출은 받는 쪽 표에 안 든다. 스윕 +3(1527).
  **`code graph` 재생성 필요**(인덱스 코드가 바뀐다 — 값은 같고, 재생성 시간이 줄었는지 단계별 경과 초로 확인).

#### R3-5z ⑬ (11-13) ✅ — 메시지 필드로 잇기: 받는 쪽이 키 이름을 메시지 필드에서 받아 쓰면 쓰기 경로를 잇는다 (측정 #34 재생 걷기: A 꼬리 24번이 전부 끊김)

- 측정 #34 재생 걷기: A 꼬리 24번이 전부 `→ <데이터 토픽>(코드의 쓰기 줄 …) → 구독 선언 2곳 중 이 키를 선언한 곳 없음`이었다. 받는 쪽 `<적재 서비스>`는 키를 config로
  선언하지 않고 `save(key=<메시지 봉투>.<대상 자원 필드>)`로 메시지가 실은 이름으로 쓴다. 키 선언은 쓰는 쪽 레포에만 있어 "구독 + 이 키 선언" 조건이 늘 비었다.
- 어댑터 `DeployedCode.message_keys(토픽, 구독 서비스들, 쓴 쪽, at=, service=|repo=)` → `MessageKeys`(포트 밖, `pipeline_here`·`routed_types`와 같은 자리):
  - 받는 쪽 줄(`message_key_lines`, AST): 쓰기 동사 호출의 키 인자 — 키워드 `key`, 없으면 키-값 동사(`set`·`hset`·`save` 등)의 첫 위치 인자 — 가
    `<변수>.<필드>`·`<변수>["<필드>"]`·`<변수>.get("<필드>")`인 줄. 같은 함수에서 그 식을 한 번만 받은 변수도 그 필드다(한 단계).
  - 메시지가 아닌 것: self·cls·설정 꼴(`config`·`cfg`·`settings`)·import한 이름·대문자로 시작하는 이름(클래스·열거)·전부 대문자인 필드(상수 자리).
    토픽 동사(`send` 등)의 `key=`는 Kafka 메시지 키라 안 본다. 컬렉션 동사의 첫 인자(문서·조건)도 안 본다.
  - 범위: 구독 서비스마다 그 토픽을 읽는 인덱스 클래스(진입에서 닿는 부모 메서드 파일까지)에서 먼저. 거기 없으면 그 서비스의 코드 파일 전부이고, 걷기가
    `그 토픽을 읽는 클래스 밖`으로 적는다.
  - 쓴 쪽 필드(`filled_fields`, AST): 쓴 쪽 클래스 범위에서 이름이 대문자로 시작하는 생성자 호출의 키워드 `<필드>=`. 이 키의 쓰기 줄(`code.resources` 쓰기 구간의 자리)이
    그 인자 값 안이면 `에 이 키`를 붙인다.
  - 서비스마다 많아야 한 줄이고, 쓴 쪽이 채우는 필드가 먼저다. 쓴 쪽을 못 보면 `writer_problem`, 조회 자체가 안 되면 `problem`이다(못 찾음과 다르다). 던지지 않는다.
- 걷기 쓰기 경로(⑥): 구독 서비스가 이 키를 선언하면 전처럼 잇는다(묻지 않는다). 아니면 `message_keys`로:
  - 이어짐: `→ <토픽>(코드의 쓰기 줄 …) → <서비스>(config 구독 선언 · 메시지 필드 <f>에서 키 이름을 받아 쓴다 <파일>:L<n> · 쓴 쪽 명령의 <f>= 인자에 이 키 <파일>:L<n>) → <키>`.
  - 쓴 쪽이 그 필드를 안 채우면 이어진 데까지: `… <파일>:L<n>) — 쓴 쪽 코드에 <f>= 인자 못 찾음`(쓴 쪽을 못 봤으면 `— 쓴 쪽 명령은 못 봤다(<까닭>)`).
  - 받는 쪽 줄이 없거나 못 보면 끊긴 문장이 구독 서비스 이름을 적는다: `→ 구독 <서비스들>(이 키를 선언 안 함 · 메시지 필드에서 키 이름을 받아 쓰는 줄 못 찾음)`,
    `· 메시지 필드 확인 못 함 — <까닭>`. 조회가 없으면(대본) `(이 키를 선언 안 함)`까지. 전에는 `구독 선언 n곳 중 이 키를 선언한 곳 없음`이라 "받는 쪽 없음"처럼 읽혔다
    (#33 c-1 r1 오판 모양).
- 배선: `EngineDeps.message_keys` → 걷기 노드 → `run_walk(message_keys=)`. `case walk`와 `case investigate`는 같은 묶음(`_code_deps`)으로 받는다.
- 실제 소비자 확인: `output/`의 측정판 사본을 사내 모양으로 바꿨다. 쓴 쪽 `SourceSink`는 `SnapshotCommand(topic=<사이트 전용 발행 경로>, target=<키>)` → `save`.
  받는 쪽은 dt-api의 `AlarmLoader`로, 그 토픽만 구독하고 키를 선언하지 않으며 `save(key=message.target)`로 쓴다. `code graph` → `case walk`(source-missing)로 확인했다:
  - 행과 멈춤: `SourceSink [processor] → gumi.alarm.load(코드의 쓰기 줄 processor/source_sink.py:L21) → api(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다
    api/loader.py:L10 · 쓴 쪽 명령의 target= 인자에 이 키 processor/source_sink.py:L22) → alarm:source:L1`.
  - DTO를 `key=`로 바꾸면 `… api/loader.py:L10) — 쓴 쪽 코드에 target= 인자 못 찾음`이다.
  - 받는 쪽이 config 키로 쓰면 `→ 구독 api(이 키를 선언 안 함 · 메시지 필드에서 키 이름을 받아 쓰는 줄 못 찾음)`이다.
- 테스트 먼저(RED → GREEN): 받는 쪽 줄(모양 넷·제외 여덟), 쓴 쪽 필드(여러 줄 값·소문자 호출), 어댑터(클래스 범위·서비스 전체·채우는 필드 먼저·이 키 포함 여부·
  못 봄·못 읽음·던짐), 걷기(이어짐·밖·끊김 둘·못 찾음·못 봄·던짐·조회 없음·묻지 않는 경우), 걷기 노드 배선, `_code_deps`.
  ⑥의 끊긴 문장 단정을 구독 서비스 이름으로 바꿨다. 스윕 +33(1560). 기존 사례 다섯은 같은 돌연변이로 다시 겨눴다.
  `code graph` 재생성은 필요 없다(질의 때 스냅샷을 본다 — ⑭의 재생성이면 된다).

#### R3-5z ⑮ (11-15) ✅ — 클래스 속성 구독 경로: 경로의 한 칸이 `self.<속성>`이면 클래스 속성 문자열로 풀어 토픽 자원 (측정 #34 1: 받는 쪽 50갈래가 전부 "그 토픽을 읽는 클래스 밖")

- 측정 #34 1: `<적재 서비스>`의 부모가 `config.get(<소비 토픽 경로>, self._<속성>)`로 구독하고 하위 클래스마다 `_<속성> = "<설정 키>"`를 둔다. 인덱스는 그 읽기를
  하위 클래스 하나 것만, 그것도 컬렉션으로 풀었다. 그래서 받는 쪽 범위(⑬)가 비어 50갈래 전부 서비스 코드 전체에서 찾았다.
- 원인: 구독·발행 경로 호출(`_topic_path_calls`)은 인자가 전부 문자열일 때만 잡는다. `self.<속성>` 읽기는 가족의 리터럴을 config 이름표(값·마지막 키 토큰)에서 찾아,
  `"<설정 키>"`가 마침 어느 컬렉션 이름의 키 토큰과 같으면 그 컬렉션이 됐다. 사이트 층에만 있는 토픽의 설정 키는 이름표에 없어 아무것도 안 됐다.
- 인덱스(`_topic_attr_calls`): config 경로 호출의 한 칸이 `self.<속성>`이고 나머지가 문자열이면, 가족(자기·조상·후손)이 정의한 클래스 속성 문자열마다 경로를 푼다.
  - 구독 경로면 토픽 읽기, 발행 경로면 토픽 쓰기(넘긴 동사는 그 함수 안에서 — ⑭와 같다).
  - `attr:<속성>:<클래스>`로 붙어 `code.resources`가 그 클래스의 MRO에서 가장 가까운 정의만 고른다(R3-5f ③과 같다) — 하위 클래스마다 자기 토픽 하나.
  - 이름은 GBM에 그 key_path가 있으면 값, 없으면 key_path이고 사이트 행이 바꾼다(레포마다 — ⑫).
  - 토픽 경로로 푼 속성은 키 토큰 이름표로 다른 종류에 안 붙인다. 토픽 경로가 아니면 자원이 아니다.
- 받는 쪽 범위(`message_keys`): 읽기 자원이 `attr:`이면 받는 클래스는 그 문자열을 정의한 클래스다. 범위는 그 클래스 파일과 진입에서 닿는 부모 메서드 파일이라,
  부모의 구독 메서드와 받는 메서드(부모 것이든 하위 클래스의 재정의든)가 함께 든다.
- 실제 소비자 확인: `output/`의 측정판 사본에서 받는 쪽을 부모 `LoaderBase`(`config.get(…, "consumer", "topic", self._topic_key)` 구독, `save(key=message.target)`)와
  하위 클래스 `AlarmLoader`(`_topic_key = "topic5"` — 사이트 층에만 있는 소비 토픽)로 바꾸고, 범위 밖 파일에 다른 `save(key=msg.other)`를 뒀다.
  - `code resources AlarmLoader`: `gumi.alarm.load [topic] — api.loader_base.LoaderBase.run (api/loader_base.py:L9)`.
  - `case walk`: `… → api(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 api/loader_base.py:L13 · 쓴 쪽 명령의 target= 인자에 이 키 processor/source_sink.py:L22) → alarm:source:L1`
    — `그 토픽을 읽는 클래스 밖` 없음.
- 테스트 먼저(RED → GREEN): 인덱스(부모 구독·하위 클래스 둘·GBM 이름·발행 경로·토픽 아닌 경로·컬렉션 이름표 함정·MRO 질의), 받는 쪽 범위(하위 클래스의 재정의·부모 메서드).
  스윕 +9(1569). 기존 사례 하나(⑭ — 발행 경로 동사)는 같은 돌연변이로 앵커만 넓혔다.
  **`code graph` 재생성 필요**(인덱스가 바뀐다).

#### R3-5z ⑯ (11-15) ✅ — `**` 펼침: 쓴 쪽 명령의 펼침이 가리키는 메서드의 반환 딕셔너리에서 필드를 찾는다 (측정 #34 2: `<f>= 인자 못 찾음` 28건이 전부 펼침)

- 측정 #34 2: 쓴 쪽은 `에 이 키` 18, 인자만 4, `<f>= 인자 못 찾음` 28이었다. 28건이 전부 `<명령 DTO>(topic=…, **<식>)`이다 —
  (a) `**<처리기 결과>`(처리기 부모 메서드가 `{"<f>": self.<f>, …}` 리터럴을 돌려준다), (b) `**<페이로드 DTO>(…).<변환 메서드>()`(그 메서드가 `{"<f>": self.<속성>}`를 돌려준다).
- 원인: 쓴 쪽 필드(`filled_fields`)는 키워드 인자 이름만 봤다. `**<식>`은 이름이 없어 늘 못 찾음이었다.
- 어댑터:
  - `unpacked_calls`(AST): 생성자 호출(이름이 대문자로 시작)의 `**<식>`이 `self.<메서드>()`·`self.<프로퍼티>`면 쓴 클래스의 MRO에서, `<클래스>(…).<메서드>()`면 그 클래스
    (같은 레포에 하나, 없으면 모든 레포에서 하나)의 MRO에서 그 메서드를 찾는다. 그 식을 같은 함수에서 한 번만 받은 변수도 같다.
  - `returned_dicts`(AST): 그 메서드의 `return {…}` 딕셔너리 리터럴마다 키의 자리. `"<f>"` 키가 있으면 키워드 인자처럼 채우는 자리다(`filled_via` — 그 메서드).
  - 매개변수·`dict(…)`·다른 객체의 메서드·딕셔너리 리터럴을 안 돌려주는 메서드는 못 따라간다. 채우는 자리가 없고 그런 펼침이 있으면 그 자리를 적는다(`unfollowed`).
    따라갔는데 그 키가 없으면 전처럼 못 찾음이다.
- 걷기 쓰기 경로:
  - 펼침으로 채우면 `… · 쓴 쪽 명령의 ** 펼침 — <메서드>() 반환 딕셔너리의 "<f>" 키 <파일>:L<n>) → <키>`.
  - 못 따라가면 `… <파일>:L<n>) — 쓴 쪽 명령이 ** 펼침이라 못 따라감 <파일>:L<n>`(못 찾음 `— 쓴 쪽 코드에 <f>= 인자 못 찾음`과 가른다).
- 실제 소비자 확인: `output/`의 측정판 사본(⑮의 받는 쪽 모양 위)에서 쓴 쪽 `SourceSink`를 `SnapshotCommand(topic=…, **self._payload(<키>, rows))`로 바꾸고, 부모
  `SnapshotSink._payload`가 `{"target": key, "rows": rows}`를 돌려주게 했다. `case walk`의 행:
  `… → api(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 api/loader_base.py:L13 · 쓴 쪽 명령의 ** 펼침 — processor.source_sink.SnapshotSink._payload() 반환 딕셔너리의 "target" 키 processor/source_sink.py:L16) → alarm:source:L1`.
- 테스트 먼저(RED → GREEN): 펼침 모양(부모 메서드·프로퍼티·생성자 메서드·변수 한 단계·매개변수·`dict(…)`·다른 객체·소문자 호출), 반환 딕셔너리(여러 return·데코레이터 줄·
  리터럴 아님), 어댑터(부모 메서드·DTO 변환 메서드·매개변수·키 없음·리터럴 아님), 걷기 문구. 스윕 +15(1584). 기존 사례 하나(⑬ — 쓴 쪽을 못 봄)는 같은 돌연변이로
  다시 겨눴다. `code graph` 재생성은 필요 없다(질의 때 스냅샷을 본다).

#### R3-5z ⑰ (11-15) ✅ — 쓰기 경로 비용: 받는 쪽·쓴 쪽 조회를 기억하고, 쓰기 경로는 걷기가 끝난 뒤 상한 밖에서 (측정 #34 3: A 꼬리 걷기 20초 → 40초, c-1이 30초 상한)

- 측정 #34 3: A 꼬리가 있는 걷기만 느려졌다(c-1 20.4초 → 38~40초, 키 걷기 합 172 → 277초). c-1은 3회 모두 원천 유형 0건 사실 전에 30초 상한에 걸렸다.
- 원인(⑬의 `message_keys`):
  - 결과를 기억하지 않았다. 없는 키 홉마다(50갈래) 같은 받는 쪽을 다시 봤다.
  - 부를 때마다 인덱스 심볼 전부를 훑어 받는 클래스를 찾았고, 못 찾으면(⑮ 전에는 늘) 그 서비스 코드 파일을 **전부 다시 파싱**했다.
  - 그 시간이 걷기의 30초 상한 안에 들었다 — 구독 토픽 범위를 읽기 전이다.
- 어댑터: 같은 질의(토픽·구독 서비스 집합·쓴 쪽·쓰기 줄·인자)는 기억한 결과를 돌려준다. 다른 질의도 레포별 토픽 → 받는 클래스 표, 클래스별 범위 파일, 파일별 파싱
  (`message_key_lines`·`filled_fields`), 서비스별 파일 목록, 쓴 클래스별 범위·펼침은 한 번만 만든다. 스냅샷은 배포 커밋으로 고정이라 인덱스를 붙일 때만 비운다.
- 걷기: 쓰기 경로는 걷기가 끝난 뒤 한 번에 본다 — 읽기 수·시간 상한 밖이다. 행과 멈춤 문구는 같다(멈춤은 그 뒤에 만든다). 걸린 시간은 걷기 초에 그대로 든다.
- 근거(합성 — 받는 쪽 서비스 파일 1500개, 같은 토픽·쓴 쪽에 쓰기 줄 자리만 다른 갈래 50개):
  - 받는 클래스를 인덱스가 모를 때(서비스 코드 전체): 13.46초 → 0.26초.
  - 받는 클래스를 알 때(⑮ 뒤 사내 모양): 0.09초 → 0.00초.
  - 두 경우 모두 결과(줄·범위 밖 표시·이 키 포함)가 전후 같다. 측정판 사본(⑯)의 `case walk` 행·멈춤도 전후 같다.
- 테스트 먼저(RED → GREEN): 같은 질의 기억(서비스 차례만 다른 것 포함), 다른 질의의 파일 재파싱 없음, 인덱스를 붙이면 비움, 걷기 안에서 31초 걸리는 조회가 상한을 먹지 않고
  구독 토픽 범위까지 읽음. 스윕 +6(1590). 기존 사례 하나(⑥ — 쓰기 경로를 행에 싣기)는 같은 돌연변이로 걷기 뒤 자리로 다시 겨눴다.
  `code graph` 재생성은 필요 없다.

#### R3-5z ⑱ (11-15) ✅ — 병합 키 ← 입력 필드: 병합 뒤 채움값이 이어 온 나쁜 값과 같으면 그 병합 키를 입력 필드까지 잇는다 (측정 #34 4: 작업자 2-b 틀림 6 중 5)

- 측정 #34 4: 작업자 걷기가 `<처리기>`에서 `입력이 다 정상`으로 멈추고 판정문이 원천 공백을 말하지 않았다. 나쁜 단일값 `<v>`는 그 클래스의 outer 병합 바로 뒤
  `fillna("<v>")`와 같고, 그 병합 키 `<병합 키>`는 같은 클래스에서 `"<병합 키>": df.get("<입력 필드>")`로 만들며, 입력 메시지의 `<입력 필드>`는 모든 행이 `<공백>`이다.
- 원인: 병합 뒤 채움값(R3-5h ②)은 두 입력의 키 열이 안 겹칠 때만 봤다. 이 병합의 키는 입력 열이 아니라 같은 클래스에서 만든 열이라 두 입력에서 못 찾고 "겹침을 못
  센다" 주로만 남았다.
- 어댑터: 단일값 조회(`filter_lines`)의 병합식마다 같은 범위 파일에서 그 키(왼쪽·오른쪽)를 입력 필드로 만든 자리를 싣는다(`MergeHit.sources`).
  `key_sources`(AST)는 딕셔너리 리터럴의 `"<열>": <식>.get("<필드>")`·`<식>["<필드>"]`와 `<식>["<열>"] = <식>.get("<필드>")`·`<식>["<필드>"]`를 읽는다.
- 걷기: 멈춘 클래스로 이어 온 나쁜 단일값이 그 범위 병합의 이어진 채움 호출 값과 같고, 그 병합 키를 입력 필드로 만든 자리가 있고, 그 클래스 입력에서 그 필드가 모든
  행에 같은 값이면 멈춤 줄에 붙인다 — `병합 뒤 <호출>(<v>)가 이어 온 단일값 <f>=<v>와 같다(<병합 자리>) · 병합 키 <열> ← 입력 필드 <필드>(<자리>): <입력> n행 전부 <값>`.
  아니면 전처럼이다. 사실만 적는다(원인이라 하지 않는다).
- 실제 소비자 확인: `output/`의 측정판 사본(chain-filtered)에서 원천 병합 `SourceMerger`를 사내 작업자 모양으로 바꿨다 — 병합 키를 `"wg": e.get("ws_code")`로 만들고 outer
  병합 바로 뒤 `fillna("-")`, 입력 이벤트의 `ws_code`는 모든 행이 `''`. `case walk`의 멈춤:
  `입력이 다 정상 — SourceMerger · 병합 뒤 fillna('-')가 이어 온 단일값 state='-'와 같다(common/merge.py:L15) · 병합 키 wg ← 입력 필드 ws_code(common/merge.py:L14): feed:events:L1 4행 전부 '' (단일값이 든 비교식 batch/components.py:L11)`.
- 테스트 먼저(RED → GREEN): 입력 필드로 만든 열(딕셔너리·대괄호 대입·리터럴 값·변수 키), 조회의 병합식 출처, 걷기 멈춤 줄(같은 값·다른 채움값·출처 없음·단일값 아님·
  필드 없는 행·이어 온 값 없음·한 행). 스윕 +13(1603). `code graph` 재생성은 필요 없다(질의 때 스냅샷을 본다).

#### R3-5z ⑲ (11-15) ✅ — graphify 동시 실행·캐시: 레포마다 작업 수는 코어 ÷ 동시 레포 수, 캐시는 worktree 밖에 (측정 #34 5: 그래프 654초 중 graphify가 대부분)

- 측정 #34 5: 우리 인덱스는 79초에 끝나고 나머지가 graphify extract였다. 레포 4개를 동시에 돌리면 각 약 6분, 같은 레포 혼자면 61초(작업자 22 = 코어 수).
  worktree를 지울 때 graphify 캐시도 함께 지워졌다(캐시가 있으면 61 → 48초).
- 원인: `graphify_width`는 CPU 수와 4 중 작은 수만큼 레포를 겹쳐 돌리고, graphify는 레포마다 코어 수만큼 작업 프로세스를 띄운다 — 코어의 네 배다. graphify 캐시는
  `graphify-out/cache/`(worktree 안)라 worktree와 함께 지워진다.
- 고침:
  - 레포마다 graphify 작업 수를 코어 ÷ 동시 레포 수로 넘긴다(`GRAPHIFY_MAX_WORKERS` — graphify가 읽는 환경변수, `--max-workers`와 같다). 사내 22코어·4레포면 5다.
    `code graph` 진행 줄에 `(레포마다 작업 n개)`가 나온다.
  - graphify가 끝나면 그 캐시를 번들 자리의 `graphify-cache/<레포>`로 옮겨 두고, 다음 worktree에서 돌기 전에 되돌린다. graphify 캐시 키는 파일 내용 + 레포 안 상대
    경로라 자리가 달라도 맞는다. 캐시를 못 옮겨도 그래프는 그대로다(다음 번이 느릴 뿐).
- 근거(여기 4코어 — 사내 22코어보다 겹침이 작다, 합성 레포 4개 × 파일 1500개, 진짜 graphify 0.9.65, 노드 수 전후 같음):
  - 작업 수 기본(코어 수) 25.5초 → 코어 ÷ 폭 24.6초.
  - 캐시 없는 첫 판 24.6초 → 캐시를 되돌린 둘째 판 20.9초.
  - 사내에서 재야 한다 — 겹침 비용은 코어·프로세스 수에 따라 커진다(사내는 프로세스마다 백신이 붙는다는 기록이 `graphify_width`에 있다).
- 테스트 먼저(RED → GREEN): 작업 수 환경변수(주면 넘기고 안 주면 안 건드림), 캐시를 worktree 밖으로 옮김·다음 자리에 되돌림(worktree가 지워져도), 레포마다 작업 수·캐시
  자리, `code graph`가 캐시 자리를 줌. 가짜 graphify(`tests/support.py`)가 받은 작업 수와 캐시 유무를 남긴다. 스윕 +8(1611). 기존 사례 하나(`code graph`의
  레포 병렬 길)는 같은 돌연변이로 앵커만 넓혔다. `code graph` 재생성 때부터 적용된다.

#### R3-5z ⑳ (11-17) ✅ — 컬럼 이름 변환: 병합 키를 만든 필드가 입력 행에 없으면 범위의 camel → snake 변환을 거쳐 잇는다 (측정 #35 후속 1)

- 측정 #35 후속 1: `<워커 처리기>`가 `<정규화 함수>`에서 `df.columns = [<변환 함수>(c) for c in df.columns]`로 camel → snake 변환한 뒤 snake 이름을 읽는다. 메시지 원천 필드는
  camel이라 `fill_source`(⑱)가 둘을 잇지 못했다 — 병합 키를 만든 코드의 필드 이름 그대로 입력 행에서 찾았다.
- 어댑터(단일값 조회의 병합 사실):
  - `column_renames`(AST): 범위 파일(클래스·진입에서 닿는 부모 멤버·이은 컴포넌트)에서 `<x>.columns = [F(v) for v in <x>.columns]` — 두 `<x>`가 같은 식이고 거르는 조건이
    없을 때만. F는 맨이름이나 `<모듈>.<이름>`.
  - F는 같은 파일의 모듈 수준 함수, 아니면 import 대상 파일(`from m import F`·`import m as a` + `a.F`·상대 import — 레포 뿌리에서 못 찾으면 경로 끝이 같은 파일 하나)에서 찾는다.
  - `rename_steps`: F(인자 하나)의 본문이 `re.sub(<리터럴>, <리터럴>, …)` 단계와 `.lower()`로만 이뤄졌을 때만 그 단계를 쓴다 — 문장은 이름 하나에 대입과 return뿐(앞 문서 문자열은
    된다). `strip`·다른 호출·다른 문장이 하나라도 있거나 단계가 없거나 정규식이 안 읽히면 이름 변환이 아니다.
  - 병합 키를 입력 필드로 만든 자리가 있는 병합식에 그 단계와 자리 `F(<파일>:L<n>)`(그 대입 줄)를 싣는다(`MergeHit.rename`·`rename_at`).
- 걷기(`fill_source`): 입력 행에 그 필드 이름이 없으면 입력 행의 키를 그 단계로 바꿔 같은 이름을 찾는다. 단일값이면 사실 끝에 `— 입력 필드 <원이름>가 F(<자리>) 뒤 <변환이름>`.
  이름이 그대로 있거나 변환이 없으면 전과 같다.
- 실제 소비자 확인: `output/`의 측정판 사본(⑱ 모양)에 부모 `Normalizer._normalize`(`df.columns = [to_snake(c) for c in df.columns]`, `to_snake`는 `common/text.py`에서 import —
  `re.sub` 둘과 `lower`)를 더하고 이벤트 필드를 camel `wsCode`로 바꿨다. `case walk`의 멈춤:
  `… · 병합 키 wg ← 입력 필드 ws_code(common/merge.py:L15): feed:events:L1 4행 전부 '' — 입력 필드 wsCode가 to_snake(common/normalize.py:L7) 뒤 ws_code (단일값이 든 비교식 …)`.
  변환이 없는 ⑱ 사본의 멈춤은 전과 같다.
- 테스트 먼저(RED → GREEN): 변환 모양(같은 프레임·거르는 조건·모듈 속성), 변환 함수(`re.sub`·`lower`만, `strip`·`upper`·다른 문장·단계 없음·안 읽히는 정규식), import 대상의 변환
  함수와 병합 사실, 걷기 사실(camel → snake, 변환 없음, 이름 그대로, 단일값 아님). 스윕 +13(1624). `code graph` 재생성은 필요 없다(질의 때 스냅샷을 본다).

#### R3-5z ㉑ (11-17) ✅ — 키를 싣는 명령의 토픽 줄: 다시 대입되기 전의 토픽과 키를 짝짓지 않는다 · 받는 쪽 폴백은 읽는 클래스를 모를 때만 (측정 #35 후속 2)

- 측정 #35 후속 2: `<알람 정리 파이프라인>.run`에서 `topic`이 L<a>(알람)에서 L<b>(데이터)로 다시 대입되는데, 키를 싣는 명령(L<c>, `<명령 DTO>(topic=topic, **payload…)`)이 L<a>의
  알람 토픽과도 짝지어졌다. 읽는 클래스를 이미 아는데도 "그 토픽을 읽는 클래스 밖" 폴백이 돌았다.
- 원인: 쓰기 경로는 쓴 클래스 `code.resources` 쓰기 구간의 토픽마다 그 키와 짝지었다 — 어느 호출이 그 키를 싣는지와 무관했다. 폴백 조건은 `if not found:`였다.
- 어댑터(`key_topic_lines`, AST — `message_keys`가 쓴 쪽 파일의 키 줄로 부른다):
  - 키 줄을 품은 함수에서 그 줄부터 for·컴프리헨션 대상과 대입(보통·주석·증강)으로 오염을 고정점까지 퍼뜨린다.
  - `topic=` 키워드를 가진 생성자 호출(이름이 대문자로 시작)의 다른 인자(`**` 펼침 포함)가 오염됐으면 그 호출이 그 키를 싣는다.
  - 그 `topic=` 이름에 그 호출 앞 같은 문장 목록에서(못 찾으면 바깥 목록으로 올라가며) 마지막으로 대입한 문장의 줄들이 그 키의 토픽 줄이다(`MessageKeys.topic_lines`,
    `<파일>:L<n>` — 여러 줄 문장이면 그 줄 전부).
  - 판단 못 하면 None — 싣는 호출이 없다, `topic=`이 이름이 아니다, 그 사이 문장 안쪽(갈래·반복·with·try)에서도 그 이름을 바꾼다, 대입이 없다(매개변수). 쓴 쪽 파일 하나라도
    판단 못 하면 None.
- 걷기 쓰기 경로: 받는 쪽이 있고 그 키를 선언한 곳이 없을 때(메시지 필드로 잇는 길), 토픽 줄 목록이 있으면 그 줄에 없는 토픽 출력은 건너뛴다 — 같은 `keys_of` 결과를 쓰므로
  조회 수는 그대로다. 목록이 None이면 전처럼.
- 받는 쪽 폴백: `if not found and not readers` — 그 토픽을 읽는 클래스를 알면 그 범위에 줄이 없어도 서비스 코드 전체로 넓히지 않는다.
- 실제 소비자 확인: `output/`의 측정판 사본(⑯ 위)에서 쓴 쪽 `SourceSink`가 `topic`을 알람 토픽(`gumi.alarm.notice`, L25)에서 데이터 토픽(`gumi.alarm.load`, L27)으로 다시
  대입하고 키는 데이터 쪽 명령만 싣게 했다. 받는 쪽 api는 두 토픽을 다 구독한다(하위 클래스 둘).
  - 전: `… → gumi.alarm.load(코드의 쓰기 줄 processor/source_sink.py:L27) → api(…) → alarm:source:L1 / → gumi.alarm.notice(코드의 쓰기 줄 processor/source_sink.py:L25) → api(…) → alarm:source:L1`.
  - 뒤: `… → gumi.alarm.load(코드의 쓰기 줄 processor/source_sink.py:L27) → api(…) → alarm:source:L1`만 — 알람 토픽 꼬리 0. `클래스 밖` 0.
- 참고(안 고침, 평가자 기록): 인덱스가 루프 리터럴 config 키(`for name in ("<키>", …): config.get("redis_key", name)`)를 쓰기가 아닌 읽기로 적는다 — 측정판에서 그 모양이면
  쓴 쪽을 못 찾는 것도 확인했다.
- 테스트 먼저(RED → GREEN): 토픽 줄(for 대상·대입·`**` 펼침·두 줄 문장·같은 목록 안 대입·갈래 안 대입·매개변수·속성·싣는 호출 없음), 조회 결과의 토픽 줄과 폴백, 걷기
  (토픽 줄에 없는 토픽 건너뜀·조회 수 그대로·모르면 전처럼). 스윕 +10(1634). 기존 사례 둘(⑬ — 폴백·쓴 쪽 못 봄)은 같은 돌연변이로 다시 겨눴다.
  `code graph` 재생성은 필요 없다.

#### R3-5z ㉒ (11-17) ✅ — graphify worktree 자리: OS temp의 `dt-graphify-<gbm>-*`, 끝나면 지우고 add 전에 남은 기록을 치운다 (측정 #35 후속 3)

- 측정 #35 후속 3: worktree가 `<출력 폴더>/graph/<gbm>/worktrees`(저장소 안)에 생겨 graphify가 약 440초 걸렸다.
- 고침:
  - `code graph`는 worktree 루트를 `tempfile.mkdtemp(prefix="dt-graphify-<gbm>-")`로 OS temp에 만들고(`gb.scratch_root`), 끝나면 실패해도 그 루트를 지운다(`finally`).
  - 진행 줄에 그 자리를 적는다 — `graphify worktree 자리: <temp 루트> — OS temp(TMPDIR로 바꾼다), 끝나면 지운다`. graphify가 없으면 안 적는다.
  - `run_graphify_at`은 worktree add 전에 그 레포의 `git worktree prune`으로 강제 종료로 남은 기록(폴더가 지워진 것)을 치운다. prune이 실패해도 add는 해 본다.
- worktree 자리가 달라도 graphify 그래프는 같다 — graphify 캐시 키와 노드에 절대 경로가 안 든다(⑲에서 본 대로 파일 내용 + 레포 안 상대 경로).
- 실제 소비자 확인(진짜 graphify 0.9.65, `output/`의 측정판 사본): 고치기 전 코드와 뒤 코드로 `code graph`를 돌려 `graph.json`(노드 181)이 같았다. 뒤에는 `/tmp`에 `dt-graphify-*`가
  안 남고 대상 레포 둘의 `git worktree list`가 자기 하나뿐이다. 측정판은 작아 시간 차이는 없다(1.6초 → 1.2초) — 약 440초 → 200초 이하는 평가자 PC에서 재야 한다.
- 테스트 먼저(RED → GREEN): temp 루트(자리·접두), 남은 기록 prune(지워진 worktree 폴더), `code graph`(진짜 경로 — 가짜 graphify로: 진행 줄의 자리와 TMPDIR, 끝나면 temp에 안 남음,
  출력 폴더에 worktrees 없음, 대상 레포 worktree 목록이 하나). 스윕 +5(1639). 기존 사례 하나(`code graph`의 레포 병렬 길)는 같은 돌연변이로 앵커만 다시 겨눴다.

#### R3-5z ⑳b (11-18) ✅ — 이름 변환 조회 범위: 이은 컴포넌트 클래스마다 진입에서 닿는 멤버 파일을 더한다 (측정 #36 걷기 20b)

- 측정 #36 걷기 20b: `<워커 케이스>` 3건에서 변환 사실이 0건이었다. ⑳은 이름 변환을 비교 범위 `files`에서만 찾았는데, 그 범위에는 이은 컴포넌트의 **클래스 파일**만 들고 그
  클래스가 진입에서 닿는 부모 멤버 파일은 없다. 실제 변환(`<x>.columns = [F(v) …]`)은 그 컴포넌트의 부모 클래스 파일에 있었다(⑳ 문단의 "이은 컴포넌트"는 클래스 파일뿐이었다).
- 어댑터(`filter_lines`): 이은 컴포넌트 클래스를 모아 두고, 병합 키를 입력 필드로 만든 병합식이 있을 때 이름 변환 조회에만 `files` + 그 클래스마다 `_member_files`(클래스 파일과
  `reachable_members`로 닿는 부모 멤버 파일, 클래스마다 한 번)를 넘긴다. 비교식·병합식·키 자리·코드가 읽는 필드의 범위(`files`)와 `FilterScan.files`는 그대로다.
- 실제 소비자 확인: `output/`의 측정판 사본(⑳ 모양)에서 정규화를 등록된 컴포넌트 `NormComp(Normalizer)`로 옮겼다 — `SourceMerger._run`이
  `self.components.get("normalizer").apply(…)`, `NormComp.apply`가 부모의 `self._normalize`를 부르고, 변환(`to_snake`)은 부모 파일 `common/normalize.py`에 있다.
  - 이 단계 전 코드의 멈춤: `입력이 다 정상 — SourceMerger (단일값이 든 비교식 batch/components.py:L11)` — 병합 키 사실이 없다(입력 행에 snake 이름이 없어 못 이었다).
  - 이 단계 뒤: `… · 병합 키 wg ← 입력 필드 ws_code(common/merge.py:L14): feed:events:L1 4행 전부 '' — 입력 필드 wsCode가 to_snake(common/normalize.py:L7) 뒤 ws_code (…)`.
    키 행은 전부 같고 멈춤 줄과 다음 홉 줄만 바뀌었다. ⑳ 사본(부모 상속 모양)의 멈춤도 전과 같다.
  - 관찰(고치지 않음): 진입 메서드(`apply`)를 컴포넌트가 아니라 부모가 가지면, 다른 클래스의 `.apply(…)` 호출이 이름으로 그 메서드에 후보 엣지를 걸어 `reachable_members`가 그것을
    진입으로 안 보고 부모 파일이 범위에 안 든다. `reachable_members`를 바꾸면 `code.resources`와 다른 걷기가 바뀌므로 이번 범위가 아니다.
- 테스트 먼저(RED → GREEN): 변환이 부모 파일에만 있는 이은 컴포넌트 — 변환 사실이 붙고 `files`는 그대로, 부모 파일의 비교식은 안 센다. 병합 키 자리가 없으면 변환을 안 싣는다.
  스윕 +3(1642). `code graph` 재생성은 필요 없다(질의 때 스냅샷을 본다).

#### R3-5z ㉑b (11-18) ✅ — 키 자리를 읽기 구간까지: 쓰기 구간에 그 키가 없으면 `code.resources` 글 전체의 같은 키 이름 자리로 토픽 줄을 묻는다 (측정 #36 걷기 21b)

- 측정 #36 걷기 21b: `<알람 정리 파이프라인>`의 키들은 인덱스에 읽기로만 적혀(루프 리터럴 config 키 — #35 후속 2의 참고) `write_path`의 키 자리(`at_key`, 쓰기 구간)가 비었다.
  조회가 키 줄 없이 불려 토픽 줄이 None이었고 ㉑의 건너뛰기가 안 돌아 L<a> 알람 토픽 꼬리가 남았다. `key_topic_lines`는 키 줄을 주면 [L<b>]를 맞게 돌려준다.
- 걷기(`write_path`): 쓰기 구간에서 그 키 이름의 자리를 못 찾으면 `code.resources` 글 전체(읽기 구간 포함)에서 같은 키 이름의 자리로 채운다. 쓰기 구간에 있으면 그것만 —
  전과 같다. 조회 수는 그대로다(토픽 출력마다 한 번, 같은 결과를 건너뛰기에 다시 쓴다).
- 실제 소비자 확인: `output/`의 측정판 사본(㉑ 모양)에서 키를 루프 리터럴 config 키(`for name in ("alarm_source",): … self.cfg.get("redis_key", name)`)로 만들었다 — 인덱스가
  읽기로만 적고(`code.uses` 쓰기 줄 0), 쓴 쪽 `SourceSink`는 sevt의 같은 키 값이 댄다(사내와 같은 길 — 이 사이트 파이프라인 항목에 켜져 있다).
  - 이 단계 전: 키 행의 쓰기 경로에 `→ gumi.alarm.load(…:L27) → api(…) → alarm:source:L1`과 `→ gumi.alarm.notice(…:L25) → api(…) → alarm:source:L1`(알람 토픽 꼬리)이 둘 다.
  - 이 단계 뒤: `gumi.alarm.load`(L27) 경로만. "클래스 밖" 0. 걷기 출력에서 그 키 행과 그것을 옮겨 적는 멈춤·다음 홉 줄 밖은 같다.
- 테스트 먼저(RED → GREEN): 키가 읽기 구간에만 있으면 그 자리로 묻고 알람 토픽 꼬리가 없다, 쓰기 구간에 있으면 그 자리만 쓴다. 스윕 +3(1645).
  `code graph` 재생성은 필요 없다.

#### R3-5z ㉓ (11-19) ✅ — 읽는 쪽 탓 다시 묻기: 우리 안 토픽이 비었거나 그 유형이 없는 멈춤에서 최상위 서비스가 그 발행 선언에 없으면 verify 문제 (측정 #36 c-1 r1)

- 측정 #36 c-1 r1: 걷기가 `구독 토픽에 그 유형이 없다 — <원천 토픽>(…, 발행 선언: <발행 서비스>)`에서 멈췄는데 판정은 그 토픽을 **읽는** 서비스를 최상위로 댔다(config_error —
  그 서비스의 출력 기본 토픽 설정을 원천이 빈 원인으로 읽었다). 사실은 맞고 방향이 뒤집혔다. 걷기와 어긋난 최상위를 보는 것은 `caveat_walk_disagreement`뿐이었는데
  `입력…` 멈춤에서만 돌고 caveat라 검증을 통과했다.
- verify(`topic_reader_problems`, `check_discovery`일 때 `not_a_defect_problems` 옆): 모두 참이면 문제 하나.
  - 멈춤이 `구독 토픽이 비었다`·`구독 토픽에 그 유형이 없다`로 시작하고, `stop_at` 홉이 토픽 홉이며 그 `candidates`(발행 선언 서비스)가 비지 않았다(우리 밖 토픽은 바깥 쪽
    규칙 R3-5u ②).
  - 판정 유형이 external·not_a_defect·inconclusive·degraded가 아니다(not_a_defect는 모델이 최상위를 막아 늘 빠진다).
  - 최상위가 서비스(`deps.components`)이고 그 발행 선언에 없다 — 토픽 이름 같은 서비스 아닌 최상위는 안 건드린다.
  - 문제 글: `최상위 <component>는 걷기가 멈춘 토픽 <토픽>의 발행 쪽(<발행 서비스>)이 아니다 — 걷기: <멈춤>. 토픽이 비었거나 그 유형이 없다는 것은 발행 쪽의 일이다.
    <component>가 원인이라면 그 유형이 다른 토픽에 있다는 증거를 인용하고, 아니면 발행 쪽이나 그 토픽을 원인으로 다시 적어라`
  - 기존 되묻기 흐름 그대로: 첫 번째는 되묻기(`verify_attempts` 1, 재작성 블록), 두 번째도 같으면 기존 강등(확신 low, `검증 미통과` caveat — 최상위는 서비스라 그대로).
- 실제 소비자 확인(스크립트, 실제 노드·라우터·판정 프롬프트 필드): 읽는 쪽 탓 판정 → `route_after_verify`가 conclude로, `conclude_fields`의 재작성 블록에 위 문제 글이 그대로.
  발행 쪽으로 고친 답은 통과(확신 high 그대로), 같은 답을 다시 내면 config_error·low·`검증 미통과: 최상위 processor는 …`.
- 테스트 먼저(RED → GREEN): 읽는 쪽 탓(빈 토픽·그 유형 없음, 발행 쪽이 아닌 다른 서비스, 발행 선언 둘)이면 문제 하나, 발행 쪽·토픽 이름·external·inconclusive·degraded·우리 밖
  토픽·다른 멈춤·토픽 홉이 아닌 멈춤·걷기 없음이면 통과; verify 노드의 되묻기·고친 답 통과·두 번째 강등·대본 경로. 스윕 +11(1656).

#### R3-5z ㉔ (11-19) ✅ — 프록시 예비 접속 1: 스위치·(사이트, 자원) 고정·원 → 프록시 시도·기동 줄 (사람 요청 11-18)

- 공용 `src/infrastructure/fallback.py`:
  - 스위치 `AGENT_PROXY_FALLBACK` — 기본 켬, `0`·`false`·`off`·`no`(대소문자·앞뒤 공백 무시)면 끈다. 레포 밖 재생 도구가 프록시 기록 없는 옛 녹화를 돌릴 때 끈다.
  - `Route(사이트, 자원, 예비 주소)` — 예비 주소가 비면(None·빈 문자열·빈 리스트) 또는 스위치가 꺼지면 대체가 없다(`armed`가 거짓, 지금과 같다).
  - `attempt(run, connect_failure=…)`: 고정됐으면 프록시만. 아니면 원 → 원의 예외가 **접속 단계 실패**(어댑터가 대는 판정)일 때만 (사이트, 자원)을 프로세스 고정 집합에
    넣고 프록시로 한 번 더. 프록시도 실패하면 `ProxyAlsoFailed`(`원 <오류> → 프록시 <오류>`). 그 밖의 예외는 그대로 — 어댑터의 최외곽이 `ProbeResult.failed`로 바꾼다.
  - 고정은 어댑터가 아니라 프로세스 — 어댑터는 케이스마다 다시 만들어진다. 다른 사이트·다른 자원은 따로다.
  - `mark(프록시인가)` — 대체가 걸린 접속에서만 `source` 끝에 ` · 경로=원`/` · 경로=프록시`. 걸리지 않으면 빈 글자(옛 녹화와 같은 `source`).
- 기동 줄: `boot`(통과·실패 둘 다)와 `schedule` 머리에 `프록시 예비 접속: 켬|끔 (AGENT_PROXY_FALLBACK — 0·false·off·no면 끈다)`.
- 순서를 바꿨다: 스키마 키는 이 단계가 아니라 그 키를 읽는 어댑터와 같이 들어간다(㉕ redis·mongodb, ㉖ rest, ㉗ kafka). `tests/config/test_dead_settings.py`가 읽는 곳 없는
  설정 항목을 막는다 — 사람이 적어도 아무 일이 없는 칸을 한 단계라도 두지 않는다.
- 테스트 먼저(RED → GREEN): 스위치 값, 원 성공 / 원 접속 실패 → 고정·프록시 / 고정 뒤 원을 다시 안 침(새 경로도) / 다른 사이트·자원은 원 / 둘 다 실패 / 대상이 답한 실패는
  대체 안 함 / 예비 없음·빈 값·스위치 끔은 지금과 같음(고정돼 있어도), boot·schedule 줄. 스윕 +10(1666) — boot 주의 사례의 앵커를 스위치 줄 뒤로 옮겼다(같은 변이).

#### R3-5z ㉕ (11-19) ✅ — 프록시 예비 접속 2: Redis·Mongo (사람 요청 11-18)

- 스키마: `infra.redis.proxy_url`·`infra.mongodb.proxy_url` — 선택, 빈 문자열(공백만도)은 프록시 없음(형식 검사 전에 None으로 바꾼다), 값이 있으면 원 주소와 같은 스킴 규칙.
- factory: (사이트 `gbm/fct`, 스위치)를 어댑터에 넘긴다 — 스위치는 인자가 없으면 여기서 env를 한 번 읽는다(어댑터가 env를 몰래 읽지 않게).
- Redis(`redis_reader`): 원·프록시 클라이언트 둘(지연 연결). 대체가 걸렸을 때만 원은 `socket_connect_timeout` 3초에 재시도 0(redis-py는 연결 실패를 기본으로 다시
  시도한다), 프록시와 대체 없는 접속은 지금 값(5초, 기본 재시도). 접속 단계 판정: `ConnectionError`·`TimeoutError` 중 글에 `connecting to`가 든 것(거부·이름 해석·
  접속 타임아웃) — 인증·권한(`ConnectionError`의 하위 타입)과 읽기 타임아웃, `NOPERM` 같은 응답 오류는 아니다. 키 없음은 성공(None)이라 대체할 일이 없다.
- Mongo(`mongo_reader`): 원·프록시 클라이언트 둘. 대체가 걸렸을 때만 원은 서버 선택·접속 3초, 프록시는 지금 5초. 접속 단계 판정: `ServerSelectionTimeoutError`만 — 인증
  실패·권한 없음(`OperationFailure`)은 아니다. 직접 접속 옵션은 사람의 실측 결과를 받은 뒤(멤버 탐색이 원 주소로 돌아가는지) — 그전에는 프록시 경로 실패 글(토폴로지
  설명)을 그대로 남긴다.
- `source` 끝에 ` · 경로=원`/` · 경로=프록시`(대체가 걸린 접속에서만). 둘 다 실패하면 `ProxyAlsoFailed: 원 … → 프록시 …`.
- 실제 소비자 확인(실제 redis-py·redis-server 둘, 실제 pymongo):
  - Redis 원 거부·이름 해석 실패 → 프록시(살아 있는 redis-server)로 읽음, `경로=프록시`, 두 번째 읽기는 원을 안 침; 원 인증 실패 → `AuthenticationError` 그대로·`경로=원`·고정
    없음; 둘 다 거부 → 두 오류; 스위치 끔 → 지금과 같은 오류·같은 `source`.
  - Mongo 둘 다 거부 → 8.1초(원 3 + 프록시 5)에 두 오류, 고정 뒤 두 번째는 5.0초(프록시만); 스위치 끔 → 지금처럼 5.0초·같은 `source`.
  - 이 환경은 블랙홀 주소를 바로 거부해 원 접속 타임아웃(3초) 자체는 실물로 못 쟀다 — 판정(`Timeout connecting to server`)은 테스트가 본다.
- 테스트 먼저(RED → GREEN, 자원마다): 원 성공(짧은 타임아웃·재시도 0) / 원 접속 실패 → 프록시·고정·새 어댑터도 / 둘 다 실패 / 대상이 답한 실패(인증·권한·읽기 타임아웃·
  `OperationFailure`)는 대체 안 함 / 예비 없음·빈 값·스위치 끔은 지금과 같음(고정돼 있어도); 스키마; factory 배선. 스윕 +18(1684) — 운영 주소(`_url`) 사례 넷의
  앵커를 새 줄로 옮겼다(같은 변이).

#### R3-5z ㉖ (11-19) ✅ — 프록시 예비 접속 3: REST (사람 요청 11-18)

- 스키마: `infra.rest.proxy_base_url` — 선택, 빈 값은 프록시 없음, 값이 있으면 `http(s)://`에 경로 접두어까지(`http://<프록시>:<포트>/<fct>/rest/<서비스>/`), 끝 `/`를 뗀다
  (지금처럼 `+ spec.path`로 잇는다). 형식 오류 글에 어느 칸인지(`base_url`·`proxy_base_url`)를 적는다.
- `rest_prober`: 원 → (접속 단계 실패면) `proxy_base_url + spec.path`. 접속 단계 판정은 `httpx.ConnectError`(연결 거부·이름 해석)·`ConnectTimeout`만 — 4xx·5xx는 응답이라
  대체할 일이 없고, 읽기 타임아웃도 아니다. 대체가 걸렸을 때만 원의 접속 타임아웃 3초(`httpx.Timeout(timeout_s, connect=3)` — 읽기는 그대로), 프록시는 지금 `timeout_s`.
  `source` 끝 경로 표시, 둘 다 실패면 두 오류. 프록시 경유 의심 꼬리(`HTTPS_PROXY`·`NO_PROXY`)는 마지막에 부른 주소로 본다.
- factory가 사이트·스위치를 넘긴다.
- 실제 소비자 확인(실제 httpx, 로컬 http 서버를 프록시 접두어 자리로): 원 거부 → 프록시 접두어로 200, `경로=프록시`, 두 번째도 프록시; 원 404 → 그대로 실패·`경로=원`·고정 없음;
  둘 다 거부 → `ProxyAlsoFailed: 원 ConnectError: … → 프록시 ConnectError: …`.
- 테스트 먼저(RED → GREEN): 원 성공(접속 3초·읽기 그대로) / 원 `ConnectError`·`ConnectTimeout` → 프록시 접두어·고정 / 둘 다 실패 / 404·401·403·읽기 타임아웃은 대체 안 함 /
  예비 없음·빈 값·스위치 끔은 지금과 같음; 스키마; factory 배선. 스윕 +11(1695).

#### R3-5z ㉗ (11-19) ✅ — 프록시 예비 접속 4: Kafka·브로커가 알려 준 주소 (사람 요청 11-18)

- 스키마: `infra.kafka.consumer.proxy_bootstrap_server` — 선택, 빈 리스트(빈 문자열만 든 것도)는 프록시 없음, 항목은 `host:port`.
- `kafka_inspector`: aiokafka는 접속 타임아웃이 요청 타임아웃(기본 40초) 하나뿐이고 부트스트랩 주소를 차례로 그만큼씩 기다린다 — 요청 타임아웃을 줄이지 않고 **접속 단계만**
  따로 잰다. 대체가 걸렸을 때만 읽기 전에 원 부트스트랩 주소들에 TCP 접속 시험(3초, 동시에): 하나라도 열리면 원(이 어댑터 동안 기억), 하나도 안 열리면 접속 단계 실패라
  (사이트, kafka)를 고정하고 프록시 부트스트랩으로 읽는다. 대체가 없으면 시험 접속도 없다(지금과 같다).
  - 포트 읽기 여섯(`group_offsets`·`list_topics`·`tail`·`message_at`·`count_type`·`offsets`)이 전부 같은 길을 탄다 — 본문은 `_…`로 옮기고 그대로다. 관리·컨슈머 클라이언트는
    지금 경로의 부트스트랩으로 만든다.
  - 프록시 경로가 실패하면 `원 <TCP 시험 실패> → 프록시 <오류>`, 그 읽기가 시작한 클라이언트가 메타데이터로 받은 브로커 주소 중 프록시가 아닌 것을 덧붙인다:
    `· 브로커가 알려 준 주소 <host:port> — 프록시(<…>)로 붙은 뒤 이 주소로 다시 붙는다(인프라 확인 대상: 리스너 주소)`. 읽기마다(태스크마다) 따로 모은다(`ContextVar`).
- factory가 사이트·스위치를 넘긴다. README에 운영 절(`proxy_` 키·스위치·타임아웃·경로 표시·mongo 실측 대기·kafka 리스너)을 더했다.
- 실제 소비자 확인(실제 aiokafka, 브로커 없음): 원·프록시 부트스트랩 둘 다 거부 → `원 부트스트랩 주소에 TCP로 못 붙는다 — 127.0.0.1:1 ConnectionRefusedError: … → 프록시
  KafkaConnectionError: … Unable to bootstrap …`, `경로=프록시`, 고정; 스위치 끔 → 지금과 같은 오류·같은 `source`. 프록시 뒤 브로커가 알려 준 주소로 다시 붙는 경우는 실제
  브로커가 없어 실물로 못 봤다 — 테스트(가짜 메타데이터)가 본다.
- 테스트 먼저(RED → GREEN): TCP 시험 통과 → 원(시험은 어댑터마다 한 번) / 시험 실패 → 프록시·고정(시험도 다시 안 함)·새 어댑터도 / 둘 다 실패 + 알려 준 주소 / 원에 붙은 뒤의
  실패(토픽 없음·읽기 실패)는 대체 안 함 / 예비 없음·빈 값·스위치 끔은 지금과 같고 시험 접속도 없음 / 포트 읽기 여섯이 전부 지금 경로로; 스키마; factory 배선. 스윕 +19(1714).

#### R3-5z ㉙ (11-20) ✅ — 채움값 입력 탓 다시 묻기: 채움 사실이 선 걷기에서 최상위가 멈춘 클래스의 서비스면 verify 문제 (측정 #37 후속)

- 측정 #37 c-13 r2: 걷기가 `입력이 다 정상 — <클래스> · 병합 뒤 fillna(<v>)가 이어 온 단일값 … · 병합 키 <열> ← 입력 필드 <필드>(…): <원천> n행 전부 <값>`에서 멈췄는데, 서술은 원천
  필드가 모두 공백이라 쓰고도 판정은 그 클래스의 서비스를 logic_bug(high)로 댔다. 채움 사실은 멈춤 글 꼬리에만 있었고, `caveat_walk_disagreement`는 최상위가 멈춘 홉의 후보
  **밖**일 때만 caveat를 단다 — 이번은 후보 **안**이라 아무 검사도 없었다.
- `Walk.fill`: 멈춘 클래스에서 `fill_source`가 낸 글(R3-5z ⑱의 채움 사실). `run_walk`이 멈춤 글에 붙이는 자리에서 따로 담는다 — 멈춤 글은 그대로다. 사실이 안 서면 빈 문자열.
- verify(`fill_blame_problems`, `check_discovery`일 때 `topic_reader_problems` 옆): `walk.fill`이 있고, 판정 유형이 external·not_a_defect·inconclusive·degraded가 아니고,
  멈춘 홉(`stop_at`)의 후보가 있고, 최상위가 서비스이면서 그 후보 안(그 클래스의 서비스 — 공유 레포면 그중 어느 것이든)이면 문제 하나:
  `최상위 <component>는 걷기가 멈춘 클래스 <writer>의 서비스다 — 그 클래스의 채움값은 입력 필드에서 왔다: <walk.fill>. 입력 필드가 전부 한 값이면 병합이 못 맞는 것은 입력의
  일이다. <component>가 원인이라면 그 값이 그 필드의 정상 값이라는 증거를 인용하고, 아니면 그 입력이나 그 입력을 낸 쪽을 원인으로 다시 적어라`. 입력을 낸 쪽·아래쪽 서비스·
  서비스 아닌 최상위는 안 건드린다. 기존 되묻기 흐름 그대로(첫 번째 되묻기, 두 번째도 같으면 low 강등).
- 실제 소비자 확인: ⑳ 측정판 사본에서 실제 `case walk`의 걷기를 잡아(`walk_only`를 감싸) 실제 verify 노드에 그 클래스의 서비스를 탓한 판정을 넣었다. `Walk.fill`은 채움 사실
  (camel → snake 꼬리까지), 멈춘 홉 후보는 공유 레포의 서비스 셋, 문제 하나가 `route_after_verify`로 conclude에 가고 `conclude_fields`의 재작성 블록에 위 글이 그대로 실린다.
- 테스트 먼저(RED → GREEN): 걷기(채움 사실이 서면 `walk.fill`이 그 글, 아니면 빈 문자열) / 그 클래스의 서비스(공유 레포의 다른 서비스도)를 탓하면 문제 하나(logic_bug·data_loss) /
  입력을 낸 쪽·아래쪽·서비스 아닌 것·external·inconclusive·degraded·채움 없음·후보 없음·걷기 없음은 통과 / verify 노드의 되묻기·입력 쪽으로 고친 답 통과·두 번째 강등·대본 경로.
  스윕 +10(1724) — `Walk(...)` 줄에 걸린 사례 둘의 앵커를 옮겼다(같은 변이).

#### 메일 ① (11-23) ✅ — 메일 본문 잘림: 한도 config·행 끝에서 자르기·리포트 HTML 줄이기 (사람 요청 11-23)

- 원인: `mail_agent.py`의 `MAX_BODY_CHARS = 100000`인데 리포트 HTML이 약 147000자라 태그 중간에서 잘렸다(Outlook의 Word 엔진은 안 닫힌 태그에서 표를 통째로 잃는다).
- `MailConfig.max_body_chars`(기본 300000, 양수) — 코드 상수는 없앴다(한도는 한 곳).
- `cut_body`: 한도를 넘으면 한도 안의 마지막 `</tr>` 직후에서 자른다 — 안내 행과 닫는 태그 자리(2000자)를 남긴 앞의 행 끝. 그 표 안에 보이는 안내 행
  (`<tr><td colspan=<그 표의 마지막 행 칸 수> style="…배경 명시…">…(본문이 N자를 넘어 여기서 잘렸다 — 전체 M자 중 K자까지)</td></tr>`)을 붙이고 열린 태그를 차례로 닫는다.
  주석이 아니라 행이라 받는 사람이 잘린 줄 안다. 표 행이 없는 본문(글 보고서)은 전처럼 글자 자리에서.
- `report_html.py`: `WRAP`(`word-break:keep-all;overflow-wrap:break-word;`)을 배너·표 칸·칸 안 목록·글머리·차트 경고·각주에서 빼고 바깥 720px 표 style에 한 번 — 두 속성은
  상속된다. 표 칸·타일·글머리·칸 안 목록의 `vertical-align:top`(과 목록 칸의 `valign`)을 빼고 그 행에 `valign="top"`. padding·border·color는 칸에 그대로.
- 측정(같은 합성 데이터 — 10개 법인 × 6라인 × 5시나리오 × 7일, 1500행, 차트 3장, 칸 402개): 86,333자 → 64,690자(**25.1% 짧다**), `WRAP` 352회 → 1회,
  `vertical-align:top` 355회 → 0회. 줄어드는 몫은 칸 수에 비례한다 — 사내 리포트의 비율은 칸·차트의 비중에 따라 다를 수 있다.
- 실제 소비자 확인: 렌더한 리포트를 `compose_input_value`에 한도 40000자로 넣어 자른 본문을 Chromium에 열었다 — 자른 자리까지의 표 9개가 그대로 그려지고 안내 행이 720px
  폭으로 보인다. 기본 한도에서는 64,690자 리포트가 그대로 나간다.
- 테스트 먼저(RED → GREEN): 한도 config(기본 300000, 0 거부, 상수 없음) / 150000자 리포트 꼴 본문은 그대로 / 400000자는 한도 안, 행 경계에서 잘리고 원문의 앞부분이며 안내 행이
  그 표 안에 보이고(`colspan`·배경) 남은 태그를 차례로 닫아 짝이 맞는다(작은 한도도) / 표 행 없는 본문은 글자 자리 / 리포트의 `WRAP`은 바깥 720px 표에 한 번 / 칸에
  `vertical-align:top` 없음·행마다 `valign="top"`·칸의 padding·border·color 그대로. 스윕 +17(1741).

## 범위 밖 — 12b·13으로

- 판정이 사람에게 닿는 경로(보고서·이벤트·메일)는 12b. 지금은 CLI 출력과 `--trace`의 `summary.md`뿐이다.
- `ask`(사람에게 묻기)는 13. `Decision`에 자리를 안 만들었다 — 만들면 route가 END로 흘려보내는 구멍이 생긴다.
- 판정이 케이스 저장소에 남지 않는다(12b가 보고서와 함께 정한다).

#### R3-5z ㉚ (12-02) ✅ — 프록시 예비 접속 5: 원이 아직 답한 적 없으면 무응답도 원 실패 (사람 요청 12-02, 실접속 판)

- 실접속 판: 세 사이트의 redis와 두 사이트의 kafka가 접속은 받고 답하지 않았다(프록시는 모두 정상). 접속 단계만 보던 판정이 이것을 "닿았다"로 봤다. kafka는 ㉛.
- `Route`: 경로(어댑터) 하나 동안 `answered`를 기억한다 — 원 경로의 읽기 하나가 끝나거나, 대상이 오류로 답하면(접속 실패도 무응답도 아닌 예외) 참. `attempt(…, no_answer=)`는
  원이 아직 답한 적 없을 때 무응답도 접속 단계 실패처럼 고정 → 프록시 한 번(둘 다 실패면 두 오류). 한 번 답한 뒤의 무응답은 그대로 실패 — 대상이 느린 것이고 프록시도 같은
  대상에 닿는다. 고정·경로 표시·스위치·예비 없음은 그대로. 판정 함수를 안 주면(kafka) 지금과 같다.
- 판정 함수 `no_answer`(접속 단계 실패를 포함한다):
  - redis: `ConnectionError`·`TimeoutError` — 붙은 뒤 첫 명령(접속 직후의 인증·DB 선택·`CLIENT SETINFO` 포함)의 `Timeout reading from …`·`Connection closed by server.`·
    `Error while reading from …`. 대상의 답은 뺀다: `AuthenticationError`·`AuthorizationError`·`BusyLoadingError`(LOADING)·서버 글 `max number of clients reached`.
  - mongo: `AutoReconnect` 계열(서버 선택 타임아웃·`NetworkTimeout`·연결 닫힘). `NotPrimaryError`는 그 하위지만 대상의 답이라 뺀다. 인증·권한(`OperationFailure`)과
    연결 풀 대기(`WaitQueueTimeoutError`)는 아니다.
  - rest: `ConnectError`·`ConnectTimeout`·`ReadTimeout`·`WriteTimeout`·`ReadError`·`WriteError`, `RemoteProtocolError`는 `without sending a response`만(깨진 응답은 대상이
    보낸 것). 4xx·5xx는 예외가 아닌 응답이라 답으로 친다. 프록시 오류·연결 풀 시간 초과는 아니다.
- 타임아웃은 그대로다: redis 원 읽기 5초(접속 3초·재시도 0), rest 원 읽기 `timeout_s`(기본 10초), mongo 원 서버 선택 3초.
- 실제 소비자 확인(실제 redis-py·httpx, 로컬): 접속만 받고 답 안 하는 서버와 받자마자 끊는 서버를 원으로, 진짜 `redis-server`와 로컬 HTTP 서버를 프록시로 띄웠다.
  - redis 무응답 → 5.0초 뒤 `경로=프록시`로 값, 고정, 다음 읽기는 원을 안 친다. 받자마자 끊음 → 0.0초에 프록시.
  - 스위치 끔 → `TimeoutError: Timeout reading from …`·`ConnectionError: Connection closed by server.`, 경로 표시 없는 `source` — 지금과 같다.
  - rest 무응답(`timeout_s=4`) → 4.1초 뒤 프록시, 받자마자 끊음 → 0.0초에 프록시. 진짜 redis를 원으로 읽으면 `경로=원`이고 그 경로는 답한 것으로 남는다.
- 테스트 먼저(RED → GREEN): 공용 경로(답한 적 없는 무응답 → 프록시·고정·둘 다 실패 / 답한 뒤의 무응답은 그대로·오류로 답한 것도 답·접속 단계 실패는 언제든 / 예비 없음·
  스위치 끔·판정 없음은 지금과 같다) / 자원마다 판정 함수의 표, 첫 요청 무응답 → 프록시, 한 번 답한 뒤의 시간 초과는 그대로. 첫 요청의 읽기 시간 초과를 "대상의 답"으로
  박아 둔 기존 테스트 둘(redis·rest)은 규칙이 바뀌어 고쳤다 — 그 자리에 LOADING·권한·연결 수 초과(redis), 503·깨진 응답(rest)을 넣었다. 스윕 +17(1758) — 공용 경로의 판정
  줄에 걸린 사례 하나의 앵커를 옮겼고(같은 변이), 읽기 시간 초과 사례 둘(redis·rest)은 "한 번 답한 뒤" 테스트를 더 본다. 스윕에서 "rest 접속 타임아웃은
  대체 안 한다"가 초록이 됐다 — 첫 요청에서는 무응답 규칙이 접속 타임아웃도 덮어 그 변이가 가려진다. rest의 "한 번 답한 뒤" 테스트에 답한 뒤의 접속 실패(거부·
  접속 타임아웃)는 대체한다는 것을 넣고 그 사례가 이 테스트를 보게 했다.

#### R3-5z ㉛ (12-02) ✅ — 프록시 예비 접속 6: Kafka 원 부트스트랩의 메타데이터 시험 (사람 요청 12-02, 실접속 판)

- 실접속 판: 두 사이트의 kafka 원 부트스트랩이 TCP는 받고 부트스트랩에서 연결을 닫았다. TCP 시험만 보던 판정이 원 정상으로 보고, 읽기가 58~100초 뒤에야 실패했다.
  그 실패는 `ProbeResult`로 돌아와 대체 판정에 닿지도 않았다.
- `_check_origin`: TCP 시험(3초)을 통과한 주소마다 그 주소 하나로 메타데이터를 묻는다(`_ask_metadata` — `AIOKafkaClient.bootstrap`, 요청 타임아웃과 바깥
  `wait_for` 모두 `ORIGIN_CONNECT_S` 3초, 주소들 동시에). 하나라도 답하면 원(이 어댑터 동안 기억), 하나도 못 답하면 `OriginUnreachable` → 고정 → 프록시. TCP가 막힌 주소는
  묻지 않는다. 원 판정의 최악은 TCP 3초 + 메타데이터 3초다.
- 오류 글: 주소마다 멈춘 단계를 적는다 — TCP면 지금 글(`<주소> ConnectionRefusedError: …`), 메타데이터면 `<주소> TCP는 붙었는데 메타데이터 요청에 답이 없다 — <예외>`(글이
  없는 시간 초과는 `TimeoutError(3초)`). 머리는 전부 TCP면 지금 그대로 `부트스트랩 주소에 TCP로 못 붙는다`, 아니면 `부트스트랩 주소가 답하지 않는다`.
- 읽기의 요청 타임아웃(40초)은 그대로다 — 원 판정만 짧게 잰다. 고정·경로 표시·스위치·예비 없음(시험 접속도 없다)은 그대로.
- 실제 소비자 확인(실제 aiokafka, 브로커 없음): 원 = 접속만 받는 서버 → 3.0초에 `TCP는 붙었는데 메타데이터 요청에 답이 없다 — TimeoutError(3초)`, 고정, `경로=프록시`(프록시는
  거부 주소라 두 오류를 다 든 실패), 다음 읽기는 0.00초에 원을 안 친다. 원 = 받자마자 끊는 서버 → 0.0초에 `KafkaConnectionError: … Unable to bootstrap …`로 같은 길.
  스위치 끔 → 지금과 같은 오류·같은 `source`. 프록시로 읽어 성공하는 길은 브로커가 없어 실물로 못 봤다 — 테스트가 본다.
- 테스트 먼저(RED → GREEN): TCP는 받는데 메타데이터가 실패·무응답 → 짧게 재고 프록시·고정(시험도 다시 안 함) / 주소마다 동시에, 하나라도 답하면 원, 어댑터마다 한 번,
  TCP가 막힌 주소는 안 묻는다 / 둘 다 실패면 주소마다 멈춘 단계 / `_ask_metadata`는 그 주소 하나·요청 타임아웃 3000ms·실패해도 닫는다. 기존 kafka 프록시 테스트의 가짜는
  메타데이터 시험 이음매(`asker`)를 받는다(기본은 답한다). 스윕 +8(1766).

#### 메일 ② (12-02) ✅ — 메일 리포트 제목 날짜: 기준일 → 발송일 (사람 요청 12-02)

- 제목 날짜가 기준일(리포트가 다루는 직전 평일)이었다. 받는 사람은 메일이 온 날로 찾으므로 발송일, 곧 기준일 다음 평일로 바꿨다 — 기준일 12-01(화) →
  `[운영리포트] 일일 알람 리포트 2026-12-02(수)`, 금요일 기준일 → 다음 월요일.
- `report/window.py`: `next_business_day(day, excluded)` — `previous_business_day`의 거울이다(그 날 자신은 안 세고, 7요일 전부 제외면 계약 위반 신호).
- `report/publish.py`: `subject_for_day`만 바꿨다 — 시나리오의 `window.excluded()`로 발송일을 센다. 시계가 아니라 기준일에서 세므로 재발송(`report/resend`)·실패 알림·테스트 메일
  (`mail/test`)이 같은 기준일에 같은 제목을 붙인다. 파일 이름(`report_path`·`preview_path`)과 발송 장부 키는 기준일 그대로다. 모듈 머리 설명을 "제목에 발송일이
  들어간다"로 고쳤다. 실패 알림 본문의 `기준일:` 줄은 기준일 그대로다.
- 실제 소비자 확인: 레포의 실제 `config/` 시나리오(`daily-alarm`, 빼는 요일 sat·sun)를 로더로 읽었다. 수요일 12-02에 돌면 기준일 12-01 → 제목 `2026-12-02(수)`·파일
  `daily-alarm-2026-12-01.html`. 토요일 12-05에 늦게 돌아도 월요일 12-07에 돌아도 기준일 12-04 → 제목 `2026-12-07(월)`로 같다.
- 테스트 먼저(RED → GREEN): 다음 평일(화 → 수, 금·토·일 → 월, 빼는 요일을 따른다) / 제목은 발송일(화 → 수, 금 → 월, 시나리오가 월요일도 빼면 금 → 화, 늦게 돌아도 같은
  제목) / 발행은 제목에 발송일, 파일 이름에 기준일 / CLI `report run`의 제목·파일 이름. 제목 문자열을 박아 둔 테스트(실패 알림·재발송·테스트 메일·장부)를 발송일로 고쳤다.
  CLI에 제목을 그대로 넘기는 `mail send` 테스트와 장부 기록 고정값은 입력이라 그대로다. 스윕 +5(1771).

#### R3-5z ㉜ (12-02) ✅ — 걷기 시간 상한은 안전장치: 30초 → 120초 (실접속 판 #41 2-a)

- 실접속 판 #41: <PGM 배지> 케이스가 3회 모두 조사 안 걷기의 30초 상한(홉 8)에 멈춰 원천 토픽의 "그 유형 0건" 사실이 판정에 못 실렸다. 재생 판은 같은 데이터·같은
  코드로 홉 9까지 간다 — 걷기 결과가 망 속도에 따라 달라졌다(실접속 읽기 1건 ≈ 3.5초, 37회 중 6회가 30초 상한).
- `walk.py`: `MAX_SECONDS` 30 → 120(읽기 15 × 8초). 걷기는 깊이·읽기 수(4·15)로 멈추고 시간은 안전장치다 — 걸리면 지금처럼 `120초 상한 — <쓴 쪽>의 <자리>부터는
  리드가`가 멈춤 사실이고, verify의 확신 상한(`cap_unseen_stop`)은 ` 상한 — `로 읽어 그대로다. 시간에서 메시지 읽기를 빼는 것(R3-5e ⑥), 유형 세기·쓰기 경로가 걷기
  뒤인 것은 그대로. 짧게 둔 까닭이던 죽은 원 주소는 ㉚·㉛ 뒤로 3~6초 안에 프록시로 고정된다.
- 30초를 지금 값으로 전제한 주석(노드의 시계, `fallback.py`의 고정 이유, `kafka_inspector.py`의 원 판정)을 고쳤다. 지난 측정을 적은 주석의 "30초"는 그때의 사실이라 둔다.
- 테스트 먼저(RED → GREEN): 읽기마다 3.5초·8초가 흘러도 읽기 15 상한까지 가고 홉·다음 칸·멈춤이 시간 없이 돈 걷기와 같다 / 8초 사슬은 깊이 4 상한 / 9초면 14번째 읽기 뒤
  `120초 상한`. 30초를 전제로 시계가 20초씩 가던 테스트 둘(상한 셋, 메시지 읽기를 뺀 시간)은 상한의 2/3씩 가게 고쳤다 — 뜻은 그대로. 스윕 +3(1774).

#### 메일 ③ (12-24) ✅ — 메일 발송 API를 A2A로 (사람 요청 12-24)

- 사내 메일 Agent가 A2A 1.0(JSON-RPC `SendStreamingMessage`, 답은 SSE)으로 바뀌었다. 요청·사내 답·코드 대조는 [review-12a-4.md](review-12a-4.md), 지금 모양과 결과 읽는
  법은 [step-08-mail.md](step-08-mail.md).
- `mail_agent.py`: 수신자(세미콜론)·제목·본문을 `json.dumps` 한 덩어리로. 평문 본문은 escape + `<br>`. 마지막 상태가 `TASK_STATE_COMPLETED`일 때만 `sent`. 상대에 중복 제거가
  없어 다시 보내지 않고, 요청 본문을 소켓에 쓰기 시작한 뒤의 실패에만 "메일이 나갔을 수 있다. 받은 편지함 확인"을 붙인다. `timeout_s`는 전체 상한(httpx의 타임아웃은 읽기 한
  번마다라 조각이 계속 오면 안 걸린다). 머리글 무력화·`neutralized_lines`·`warnings`·응답 메아리 정리는 걷었다.
- `schema_mail.py`: `api_key` → `client_key`·`pass_key`·`user_email`(켜면 필수), `trust_env_proxy`. 헤더에 못 싣는 값은 기동에서 거부 — 줄바꿈이 섞인 키로 보내 보니 라이브러리
  오류 글에 키가 통째로 찍혔다.
- 요청에 없던 것 둘:
  - `cut_body`의 글자 자리 자르기가 태그·엔티티 중간이면 그 앞에서 자른다. 평문도 이제 HTML이라 `<b` 뒤에 붙은 안내가 안 보였다.
  - `report run`·`mail send`의 실패 사유를 stderr에도 찍는다. 스케줄의 실패 알림은 `report/resend`를 안내하면서 stderr 끝만 싣는데, 사유는 stdout에만 있었다.
- 실제 소비자 확인: 가짜 Agent에 진짜 CLI로 보내고, 받은 `text`를 Node의 `eval`·`new Function`·`JSON.parse`로 읽어 따옴표·역슬래시·`${}`·U+2028이 든 본문이 셋 다 글자 그대로
  나왔다. 끊김·응답 전 끊김·시간 초과·504는 붙임말이 붙고 요청은 한 번, FAILED·429·CONNECT를 거절한 프록시는 안 붙는다. **실제 사내 Agent로는 안 보내 봤다.**
- 테스트 먼저(RED → GREEN). 스윕 +53(1827).

#### 메일 ④ (12-30) ✅ — 빈 리포트와 중복 발송 막기 (사람 요청 12-30)

- 재현된 문제 셋: 전 법인을 못 읽어도 메일이 나가고 "보냄"이 됨 / 두 프로세스가 동시에 돌면 2통 / 보내다 죽으면 장부가 없어 재실행 때 또 나감. 요청·코드 확인은
  [review-12a-4.md](review-12a-4.md), 장부의 상태와 할 일은 [step-08-mail.md](step-08-mail.md) "발송 장부".
- `publish.py`: 잡고(`claim`) → HTML → 발송 → 적는다(`settle`). 잡는 것이 HTML보다도 먼저라 진 쪽은 파일도 안 쓴다 — 쓰면 이긴 쪽이 **보낸** HTML이 다른 숫자로 덮이고
  `resend`가 그것을 보낸다. 조립이 한 곳이라 CLI `schedule`도 같이 막힌다. `why_not_send`는 집계 뒤, LLM 전에 본다.
- `ledger.py`: `state`, `claim`(`open("x")`), `settle`, `mark_unknown`, 상태마다 할 말(`explain` — CLI와 409 둘이 같이 쓴다). 지우거나 모름으로 바꾸는 것은 장부가 아직 내가
  잡은 그대로일 때만이고, 나갔다는 사실은 넘겨받은 장부 위에도 적는다. 폴더를 못 만든 것도 `FileExistsError`라 "이미 있음"과 섞이지 않게 따로 받는다.
- `MailResult.maybe_sent`: 어댑터가 사유와 함께 정한다. 발송 중 예외도 참(`publish.deliver` — `mail send`도 이것을 거쳐 상수를 stderr에 남긴다). `MailPort.recipients`를 더했다 —
  꺼진 메일은 비어 있어, 발행이 "정말 보낼 실행인가"를 안다.
- `/report/resend`: 같은 `claim`·`settle`. 하위 프로세스의 결과는 `sent.mail_outcome`이 읽는다 — 시간 초과, 상수, 그리고 **밖에서 죽은 것(음수 종료 코드)**도 모름이다. 자리가
  없으면 장부를 놓고, 장부를 못 쓰면 500으로 안 보낸다.
- `watch.py`(새 파일)와 스케줄러의 둘째 태스크: 5분마다 `stuck`·`missing`. 같은 날 것은 달력 하루에 한 번 시도. 실패 알림이 **실제로 간** 날만 뺀다. 도는 작업이 있으면 다음 번에.
- 요청에 없던 것:
  - 예약 실행이 잡은 채 죽은 장부는 그 실패 알림이 나간 뒤 `unknown`으로 바꾼다(작업 id가 같을 때만 — 남이 지금 보내는 중일 수 있다).
  - 실패한 실행의 장부가 `sent`면(HTML만 못 쓴 날) 알림이 "메일은 나갔다"고 한다. 전에는 "안 나갔을 수 있다"면서 다시 보내라고 했다.
  - "장부 없음" 알림은 일시정지 중이어도 가고 그렇다고 말한다. 앱이 슬롯 뒤에 떴으면 재시작으로 장부가 사라졌을 수 있다고 말한다.
- 바뀐 약속: 디스크가 가득 차 장부를 못 쓰는 날은 메일도 안 나간다(전에는 나갔다 — 요청 3). HTML 자리만 막혔으면 전처럼 나간다.
- 완료 기준은 진짜 CLI 프로세스와 가짜 메일 서버로 본다(`tests/test_report_once.py`): 전 법인 실패 0통 / 둘 동시 1통(종료 코드 0과 4) / 보내는 중 `kill` 뒤 재실행 0통 추가·알림 1통·
  그 뒤 재실행도 0통. 진짜 uvicorn에서도 한 번 봤다: `resend`를 보내는 도중 앱째 `kill -9` → 다시 띄운 앱이 409 "보내는 중이다(claimed …)", `force=true`면 나가고 `sent`.
  **실제 사내 Agent로는 안 보내 봤다.**
- 테스트 먼저(RED → GREEN). 스윕 +77(1904) — 처음에 초록이던 둘(시간 초과를 종료 코드로만 가려냄, resend의 `force`)은 테스트가 느슨한 것이라 조였다.
- `tools/red_sweep.py`: 전체를 돌리니 옛 사례 하나(키 토큰의 조상 수)가 초록이었다. 변이 전후 길이가 같고, 앞 케이스가 되돌린 원본을 다른 케이스의 테스트가 같은 초에
  컴파일해 둬서 그 캐시로 돌았다(그대로 재현된다). 변이를 쓴 직후에도 캐시를 지운다.

#### 요청 B (12-30) ✅ — Mongo `limit` 검사와 `.dockerignore` (사람 요청 12-30)

- `find`는 잘렸는지 알려고 `limit + 1`을 보낸다. -1이면 0이 되고 Mongo에서 0은 무제한이다. 요청·코드 확인은 [review-12a-4.md](review-12a-4.md).
- `mongo_reader.py`: `limit_problems`(1~200000 정수, bool 거부)를 `filter_problems` 옆에 두고 같이 부른다 — 하나라도 걸리면 DB에 안 나간다. 기본값은 None일 때만이라, 전에는
  조용히 50이 되던 0도 실패다. 가짜(`stubs.py`)도 같은 함수다. 전에는 음수면 뒤에서 자른 목록을 성공으로 줬다.
- 요청에 없던 것: 리포트 config의 `source.sample`에도 같은 상한(`ports.MAX_FIND_LIMIT`)을 걸었다. 안 걸면 200000을 넘는 값이 기동은 통과하고 밤에 전 법인이 실패한다.
- `.dockerignore`: 이 폴더(`src/`·`config/`가 있는 곳)에. 이미지에 `.env`가 안 들어가므로 값은 컨테이너 환경 변수로 넣는다([plan-alarm-api.md](plan-alarm-api.md)).
- 실제 소비자 확인: 진짜 pymongo를 로컬 소켓에 붙여 -1·0·True·"5"·200001은 접속 0번, 120000은 접속을 시도한다. `peek mongo --limit`도 같은 사유로 종료 코드 1. 임시로 띄운
  Docker 데몬에서 `COPY . /`로 빌드해 비밀·캐시·산출물(하위 폴더의 `__pycache__` 포함)이 하나도 안 들어가고 `src`·`config`는 전부 들어가는 것을 봤다.
- 안 고친 것: `kafka.tail`의 `limit`에도 범위 검사가 없다. 0·음수면 메시지가 있어도 빈 목록이 성공으로 온다("끝에서 -1건만"으로 잘렸다고는 적힌다. 읽기량은 안 는다). 아주 크면 읽기 시간 상한까지 읽는다.
- 테스트 먼저(RED → GREEN). 스윕 +9(1913) — 전체 1913개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.

#### 요청 C (12-30) ✅ — API 인증 (사람 요청 12-30)

- 메일 발송·output 삭제·스케줄 정지를 아무나 부를 수 있었다. 요청·코드 확인은 [review-12a-4.md](review-12a-4.md), 배포에서 할 일은 [plan-alarm-api.md](plan-alarm-api.md).
- `src/presentation/api/auth.py`(`BasicAuth` 미들웨어) 하나. 순서: `/health`·`/ready` 통과 → env가 비면 503 → 남의 Origin 403 → 인증 401. 등록 안 된 경로도 401이다(404가 아니라).
- 아이디와 비밀번호는 한 덩어리로 `secrets.compare_digest` 한 번. `WWW-Authenticate`는 `Basic realm="ops-agent", charset="UTF-8"` — RFC 7617이 realm을 요구한다.
- Origin은 Host나 X-Forwarded-Host 어느 하나와 같으면 통과. `null`·빈 값은 남의 것이다. 기본 포트(`:80`·`:443`)는 떼고 견준다.
- `/ready`에 `api_auth` 칸. `.env.example`에 이름 둘(값 없음) — config가 참조하지 않는 이름이라 그 파일을 보는 시험이 이 둘을 따로 안다. 그 시험이 값이 비었는지도 본다.
- 실제 소비자 확인: 진짜 uvicorn에 curl로(값 있음·없음), Chromium으로. 로그인한 브라우저에서 **남의 페이지의 폼**이 정지를 보내면 인증이 실려 오고(그래서 Origin을 본다) 403이다. 같은 곳의
  POST는 200. uvicorn 로그에 값이 없다. FastAPI 0.115.0에서도 통과.
- 테스트 먼저(RED → GREEN). 스윕 +30(1943) — 전체 1943개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.

#### 1-1 (12-30) ✅ — 조립을 한 곳으로, 서로 import 금지 (사람 요청 12-30)

- `case walk`와 `case investigate`가 코드 + 어댑터 조립을 각자 갖고 있었고, `__main__`에 있어 도구 서버가 쓸 수 없었다. 요청·코드 확인은 [review-12a-4.md](review-12a-4.md).
- `src/toolkit/assemble.py`: `build_code`·`code_if_ready`·`resolved_commits`·`flow_graph_if_fresh`(전에는 `__main__`에서 밑줄을 단 이름 — 앞 절들의 `_code_if_ready`가 이것이다. 본문은
  글자까지 같다)와 `open_site` → `SiteTools`. 두 명령은 `open_site`만 부르고, `code` 명령들은 `build_code`·`resolved_commits`를 여기서 가져다 쓴다.
- `SiteTools.code`는 `code_if_ready`의 답이다. 가짜 데이터에 `code` 절이 있으면 `adapters.code`는 대본인데 `SiteTools.code`는 None일 수 있다 — 전부터 걷기는 진짜 코드만 걸었다.
- `tests/domain/test_layering.py`: 재료(toolkit·infrastructure·knowledge·config·domain)와 쓰는 쪽(application·patrol·report·schedule·presentation)은 서로 import하지 않는다(쓰는 쪽은 `config`·`domain`만).
  함수 안의 import, `from src import boot`, 상대 import도 본다. 새 폴더는 어느 쪽인지 정해야 통과한다. 예외 7개는 `KNOWN`에 — 늘리지 않고, 고치면 거기서도 지운다.
- `boot`를 import해도 되는 것은 `__main__` 하나다(맨 바깥 경계라 규칙의 대상이 아니다). 예외 7개에 안 센다.
- 고치기 전 사본과 견줬다: `report aggregate`는 바이트까지 같고 `report render` HTML은 "생성" 시각만 다르다. `case walk`(측정판 17가지 × 대상 2, `--key` 1)와 `case investigate`(LLM만 대본, 3가지, 트레이스
  파일까지)는 시각·걸린 시간만 다르다. `assemble`만 import하면 `src` 안에서 `config`·`domain`·`infrastructure`만 따라온다.
- 테스트 먼저(RED → GREEN). 스윕 +27(1970), 옮긴 코드를 가리키던 9개는 새 파일로, 두 명령의 조립 줄을 끼고 있던 2개는 새 줄로 — 전체 1970개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.
- 사내에서 난 실패(12-30): "같은 인자로 연다" 시험이 `open_site(` 줄을 글자로 견줬는데 사내 포매터가 호출을 여러 줄로 나눠 깨졌다. 구문(`ast`)으로 견준다. black(88자·120자)을 돌린 사본에서
  전체 테스트를 돌려 같은 까닭으로 깨지는 것이 더 없음을 봤다(실패는 원래 실패하는 2개뿐).

#### 1-2 (12-31) ✅ — 도구로 읽을 때의 상한과 오류 코드 (사람 요청 12-31)

- 드문 패턴의 redis SCAN은 키 전체를 훑고, mongo는 시간 제한이 없고, 실패가 문장뿐이었다. 요청·코드 확인은 [review-12a-4.md](review-12a-4.md).
- `src/config/schema_tools.py`의 `ToolLimits`, app 설정의 `tools` 칸. 0·음수는 기동에서 거부한다(Mongo에서 0은 무제한). `mongo_rows`는 `find` 자체의 최대치(200,000)를 못 넘는다.
- `open_site`·`build_adapters`에 `limits=None`. 주는 곳은 아직 없다(도구 서버가 줄 것이다). `call_seconds`·`result_bytes`·`per_site`·`kafka_per_site`·`code_parallel`은 서버가 읽을 칸이라 지금은
  아무도 안 읽는다 — `test_dead_settings`에 까닭과 함께 적었고, 읽기 시작하면 그 목록에서 지우라고 시험이 말한다.
- redis `get`: `TYPE` → `STRLEN`(문자열)이나 `MEMORY USAGE`(그 밖) → 넘으면 값을 안 받고 거절. `scan`: `count=1000`, 횟수나 초에서 멈추면 받은 키와 `complete=False`, 까닭. 200개 끊음은 전과 같다.
- mongo: `max_time_ms`·`maxTimeMS`(1 아래로 안 내린다). kafka `tail`: `fetch_max_bytes`, 받은 바이트(키 + 값)가 넘으면 하나도 안 준다. `kafka_seconds`는 접속부터 닫기까지 전체다 — 끊길 때 관리
  클라이언트도 닫히게 `_partitions_of`의 시작을 `try` 안으로 옮겼다.
- 요청에 없어 정한 것: `mongo_rows`·`kafka_messages`보다 많이 달라고 하면 줄여 주지 않고 `rejected_limit`(대상에 안 나간다). `limit`를 안 준 `find`는 50과 `mongo_rows` 중 작은 쪽.
- `src/infrastructure/error_code.py`: 이름 표 하나. 가까운 이름이 이긴다 — redis의 `AuthenticationError`는 `ConnectionError`의 하위라 따로 적었다. 우리 연결 풀이 찬 것은 `failed`(대상 탓이 아니다).
  원·프록시가 둘 다 실패하면 프록시 쪽 코드다. HTTP 4xx는 `site_refused`, 5xx는 `failed`.
- 가짜도 크기·건수·바이트 상한을 진짜와 같은 함수로 본다. "스냅샷 …"으로 시작하는 실패는 전부 `not_recorded`(TTL 없음, 형식이 틀린 것 포함).
- 코드가 없는(None) 실패로 남긴 것: 코드 읽기(`deployed_code`·`git_reader`), 재계산, 실행기 자신의 거절(`run_action`). 대상을 읽는 실패가 아니다.
- 실제 소비자 확인:
  - 임시로 띄운 진짜 redis-server: 1,000,000바이트는 `STRLEN` 1번·`GET` 1번, 1,000,001바이트는 `STRLEN` 1번·`GET` 0번. 키 40만 개에서 드문 패턴은 상한이 없으면 SCAN 3,985번, 있으면 100번
    (3번 상한이면 3번)에 `complete=False`. 접속 거부·이름 해석 실패·인증 실패·권한 없음·무응답의 코드도 봤다.
  - 진짜 pymongo + 로컬 소켓의 흉내 서버: 상한이 있으면 `find`·`count` 명령에 `maxTimeMS: 10000`이 실리고, 없으면 그 칸이 없다. 서버의 시간 초과 답(코드 50)은 `site_timeout`.
  - 진짜 aiokafka: 인자를 받는 것, 접속 거부, 답 없는 소켓(2초 상한이면 2.0초에 `site_timeout`)까지. **진짜 브로커에서 메시지를 받는 것은 못 봤다** — 바이트 상한은 가짜 컨슈머로만 봤다.
- `limits`를 안 주는 쪽은 1-1의 기준선과 같다: `report aggregate`는 바이트까지, `report render`·걷기 35번·조사 3번은 시각만 빼고.
- 테스트 먼저(RED → GREEN). 스윕 +73(2043), 옛 줄을 가리키던 14개는 새 줄로 — 전체 2043개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.

#### 1-3 (01-01) ✅ — 도구의 문 (사람 요청 01-01)

- 바깥의 에이전트가 대상을 읽는 길 하나. 요청·코드 확인·정한 것은 [review-12a-4.md](review-12a-4.md).
- `src/toolkit/door.py`의 `ToolDoor(limits, clock, audit).call(site_tools, action, params, caller)` → `src/domain/tool_result.py`의 `ToolResult`. 읽기는 `run_action`이 하고 문은 그 앞뒤만 본다. 던지지 않는다
  (부른 쪽이 그만둔 `CancelledError`만 그대로 올린다). **문은 프로세스에 하나다** — 자리가 문에 있어, 둘을 만들면 사이트당 둘이 넷이 된다.
- 여는 것은 상수 `OPEN` 하나: 요청에 적힌 여섯 + `kafka.tail` + `code.*` 아홉. **뒤의 둘은 요청의 3번 목록에는 없다** — 1·4·5·6번이 둘의 동작을 정하고 있어 빠진 것으로 읽었다. 사람의 답으로 바뀌었다 — 아래 1-3 보충.
- 자리: 사이트마다 (kafka 차례, 사이트 자리), 프로세스에 code 자리. kafka는 차례 → 자리 순서로 잡는다. 시간이 다 되면 답은 바로 주고 자리는 취소된 읽기가 정말 끝날 때 빈다 — 그사이 부르면 `busy`일 수 있다.
- 나가는 글: `source`는 action과 인자. `site_unreachable`·`site_timeout`은 예외 이름만, 나머지 코드는 주소 꼴(URL, `호스트:포트`, `('호스트', 포트)`, IPv4)을 `<주소>`로. 코드 읽기의 글은 안 가린다(`파일:줄`이 같은 꼴이다).
- `data`는 크기를 잰 JSON을 도로 푼 것이다 — 날짜·튜플·NaN·짝 없는 서로게이트가 남으면 서버가 적을 때 잰 것과 달라지거나 터진다.
- 감사: 비밀 이름은 `filter` 안쪽까지 가리고, 객체가 아닌 `params`는 내용을 안 적는다(이름으로 가릴 수 없다). 여덟 겹보다 깊으면 `…`.
- `git_reader`: 기다리기를 그만두면(시간 초과·취소) git 프로세스를 죽인다. 전에는 답이 끝나도 git이 돌았다 — 걷기·조사가 쓰는 같은 함수지만, 달라지는 것은 시간 초과 뒤뿐이다.
- CLI `tool`: `peek`와 달리 상한·거절·감사를 다 거친다. JSON이 아닌 `--params`도 문이 거절하고 감사에 남는다. 감사의 `at`은 재생에서도 지금이다.
- 1-2의 시험 둘: 상한을 주는 곳은 `toolkit/assemble.py`의 `open_site`와 `__main__.py`의 `cmd_tool` 함수 둘뿐이고, `test_dead_settings`의 여섯 칸을 지웠다.
- 실제 소비자 확인:
  - 임시로 띄운 진짜 redis-server: 여섯을 한꺼번에 불러도 접속 2개. 서버를 멈추면(`CLIENT PAUSE`) 먼저 간 둘은 `site_timeout`, 나머지 넷은 `busy`, 풀리면 바로 다시 읽힌다.
  - 답 없는 소켓에 진짜 aiokafka·pymongo·redis-py: kafka 1초 상한이면 1.0초, 나머지 3초 상한이면 3.0초에 `site_timeout`이고 연 소켓은 다 닫혔다. 원·프록시가 둘 다 죽은 주소여도 결과에 주소가 없다.
  - `python -m src tool`을 프로세스로: stdout은 JSON 하나, 감사 한 줄은 stderr, 실패면 종료 코드 1. aiokafka는 접속 실패를 stderr에 스스로 한 줄 적는다(거기엔 주소가 있다).
  - 무작위로 취소하고 시간을 넘긴 60판(40부름씩) 뒤에 자리가 전부 돌아왔다. 진짜 Kafka 브로커에서 메시지를 받는 것은 여전히 못 봤다.
- `src/application`·`patrol`·`report`는 안 고쳤다. `report aggregate`는 바이트까지, `report render`·걷기·조사의 출력 56개는 시각만 빼고 기준선과 같다.
- 테스트 먼저(RED → GREEN). 스윕 +79(2122): 새 사례는 전부 RED이고 문법 오류로 빨개진 것은 없다. 전체 2122개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.

#### 1-3 보충 (01-01) ✅ — 여는 목록 17개 (사람 답 01-01)

- `OPEN`은 17개다: redis 3, mongo 3, kafka 5(`list_topics`·`group_offsets`·`tail`·`message_at`·`offsets`), code 6(`services`·`flow`·`trace`·`callers`·`uses`·`resources`). 나머지 등재된 읽기 일곱(`code.config`·`code.grep`·
  `code.read`·`rest.query`·`kafka.count_type`·`recompute.*`)은 인자가 맞아도 `bad_request`이고 대상에 안 나간다. 등재 표에 새 줄이 생기면 열지 닫을지 정하라고 시험이 말한다.
- `code.config`·`code.grep`·`code.read`는 대상 레포의 줄을 원문으로 준다. 거기 비밀값이 있다고 보고 닫았다. 값 가리기는 2단계에서 만들고 그때 연다.
- 열어 둔 code 여섯이 다른 길로 그 줄을 내보내지 않는지 봤다. 흐름 그래프(`overlay.json`)는 근거로 설정·코드 줄의 원문을 들고 있지만 답에는 `파일:줄`만 싣는다. 한 줄로 붙여 쓴 설정과 코드 줄에 가짜 비밀값을 넣고 진짜
  `code graph`로 번들을 만들어 여섯을 다 불러 본 시험으로 고정했다. 다만 `code.trace`의 답에는 "나머지는 code.read로 본다"는 안내가 남는다(조사와 같은 글이다) — 부르면 `bad_request`다.
- 동시 읽기는 프로세스마다 센다(`door.py` 설명에 적었다). POD 2개(워커 1개씩)면 사이트당 최대 4(kafka 2), code는 합쳐서 4다.
- 새로 연 kafka 넷은 어댑터에 시간 상한이 없다 — 문의 kafka 20초가 끊는다. 진짜 aiokafka로 봤다: 답 없는 소켓이면 상한(1.5초로 줄여 봄)에 `site_timeout`이고 소켓이 다 닫히며, 죽은 주소면 `site_unreachable`이고
  주소가 안 나온다. `kafka.message_at`이 가리킨 메시지가 `result_bytes`(1MB)를 넘으면 받은 뒤에 `rejected_limit`다.
- 감사의 `rows`: `tail`은 메시지 수, `group_offsets`·`offsets`는 파티션 수, `message_at`은 메시지가 없으면 0.
- 지시 10번은 `324faf3`에 들어 있다: 상한을 줘도 되는 곳은 `toolkit/assemble.py`의 `open_site`와 `__main__.py`의 `cmd_tool` 함수뿐이고, `test_dead_settings`의 `ALLOWED`에서 여섯 칸을 지웠다.
- 테스트 먼저(RED → GREEN). 스윕 +10(2132), 옛 줄을 가리키던 3개는 새 줄로. 문의 사례 89개는 전부 RED이고 문법 오류로 빨개진 것은 없다. 전체 2132개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.

#### 1-3a (01-01) ✅ — 틀린 `limit`과 넘은 `limit`을 가른다 (사람 요청 01-01)

- 1 이상의 정수가 아닌 `limit`(0, 음수, 글자, 소수, `true`, `null`)는 `bad_request`, 상한을 넘은 정수는 전처럼 `rejected_limit`. 둘 다 대상에 안 나간다. 전에는 둘 다 `rejected_limit`이라 0을 보낸 쪽에도 "limit를 줄여
  다시"라고 했다. 1-3 지시의 4번을 바꾼 것이다.
- 상한보다 큰 소수(`1000.0`)도 `bad_request`다 — 줄여도 소수면 또 틀린다.
- `error`는 틀린 값을 보낸 그대로 보인다(`"5"`, `true`, `null`). 글자 `"5"`를 `5`로 적으면 "1 이상의 정수다 — 5"가 되어 무엇을 고칠지 모른다.
- `python -m src tool mongo.find`를 프로세스로 돌려 여섯 값은 `bad_request`, 201은 `rejected_limit`(둘 다 0ms), 200은 대상까지 나가는 것을 봤다.
- 테스트 먼저(RED → GREEN). 스윕 +3(2135), 옛 시험을 가리키던 것은 새 시험으로. 문의 사례 92개는 전부 RED. 전체 2135개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.
- 사내 실제 사이트(01-01): `redis.get` 391ms·1건, `kafka.tail` 297ms·50건(`complete=false`), `mongo.list_collections` 891ms·22건 — 셋 다 ok이고 결과에 접속 주소가 없다. 진짜 브로커에서 메시지를 받는 것도 이것으로 봤다.

#### 1-3b (01-01) ✅ — 잘린 답의 다음 할 일, `tail`의 거짓 "다 봤다" (사람 답 01-01)

- `complete=false`인 성공의 `next_step`이 읽기마다 다르다. `kafka.tail`은 `limit`를 줄여도 앞이 안 나오니 `kafka.offsets` → `kafka.message_at`으로 보내고, `redis.scan`은 개수에서 끊긴 것(좁힌다)과 다 못 훑은 것(좁혀도
  같다 — 키 이름으로 `redis.get`)을 가른다. 나머지는 전의 글이다.
- `kafka_inspector._tail`: `limit`를 파티션 수로 나눠 읽으므로 1만 건씩 든 파티션 셋에 `limit` 50이면 16건씩 48건이고, 50보다 적어 `complete=true`였다. 이제 (끝 − 시작)이 나눈 몫보다 큰 파티션이 하나라도 있으면
  "파티션마다 끝에서 N건까지만"이라고 적는다. 전부터 `complete=false`이던 답(덜 온 것, `limit`를 채운 것)과 그 글은 그대로다.
- 조사·걷기·`peek`도 같은 함수를 쓴다. 파티션이 여럿인 토픽의 `tail`이 이제 "표본이 잘렸다"로 적히고, 그 증거를 인용한 판정에는 표본이 잘렸다는 단서가 붙는다 — 전에는 안 붙었다.
- `code.trace`의 "code.read로 본다"는 둔다. 2단계에서 `code.read`를 열 때까지 도구 서버를 AI에 붙이지 않는다.
- 사내 실행(실제 사이트 한 곳): `kafka.list_topics`·`offsets`·`message_at`·`group_offsets`·`code.services` 전부 ok, 1초 안, 주소 없음. `code.flow`는 그 PC에 그래프가 없어 `failed`였고, 그래프를 가리키면 ok다 — 도구 서버를 띄울 곳에도
  그래프(`output_dir`의 `graph/`)가 있어야 `code.services`를 뺀 code 다섯이 답한다.
- 남긴 것: 가짜 데이터(`stubs.py`)의 `tail`은 뜬 것이 `limit`보다 많아도 `complete=true`다. 사본에서 진짜와 맞춰 보니 깨지는 시험이 없고 출력 56개도 같았다. 사람이 맞추라고 했다 — 아래 1-3c.
- 테스트 먼저(RED → GREEN). 스윕 +11(2146), 옛 줄을 가리키던 1개는 새 줄로. 이번 사례와 문의 사례 103개는 전부 RED. 전체 스윕은 1-3c와 합쳐 돌렸다.

#### 1-3c (01-01) ✅ — 가짜 `tail`도 잘렸다고 말한다 (사람 요청 01-01)

- `stubs.py`의 `tail`이 `limit`를 채우면 진짜처럼 `complete=false`, "끝에서 N건만"이다. 가짜 토픽은 파티션이 하나라 "파티션마다"의 자리는 없다. 같은 건수(0·5·29·30·100)를 진짜·가짜·재생 꼴에 넣어 답이 같은지 견주는 시험을 뒀다.
- 맞춘 것은 `complete`와 그 까닭뿐이다. 메시지의 모양(가짜는 값만)과 없는 토픽의 답(가짜는 빈 목록)은 재생 판이 기대는 것이라 그대로다.
- `python -m src tool kafka.tail --stub-seeds`로 200건 토픽은 50건·`complete=false`와 새 안내가, 1건 토픽은 `complete=true`가 나오는 것을 봤다. 리포트·걷기·조사의 출력은 시각만 빼고 기준선과 같다.
- 테스트 먼저(RED → GREEN). 스윕 +3(2149). 1-3b·1-3c의 사례 14개는 전부 RED. 전체 2149개 RED. 스트리밍 사례 4개는 원래 실패하는 시험 2개에 걸려 있어 증명이 아니다.
