# 03. 에이전트 루프 — `ToolCallingLLM`

> 기준: HolmesGPT `bdeec36`(2026-12-30). 경로는 HolmesGPT 리포 기준. 표기 규칙은 [README](README.md).

**한 줄 요약**: 그래프도 플래너도 서브에이전트도 없다. "LLM 호출 → 도구 병렬 실행 → 결과를
메시지에 추가"를 LLM이 도구를 더 안 부를 때까지 반복하는 **단일 `while` 루프**이고, 조사
상태는 전부 **메시지 배열 하나**에 있다.

## 1. 진입점과 계층

| 메서드 | 위치 | 역할 |
|---|---|---|
| `call()` | `holmes/core/tool_calling_llm.py:720` | 동기 래퍼. `call_stream()`을 소진해 `LLMResult`로 재조립. 승인이 필요하면 콜백을 부르고 다시 돈다 |
| `call_stream()` | `:1192` | 공개 제너레이터. 실패 시 그때까지의 사용량을 예외에 실어 보낸다 |
| `_call_stream()` | `:1241` | 실제 루프 |
| `_invoke_llm_tool_call()` | `:1019` | 도구 호출 하나: 파싱 → 반복 가드 → 실행 → 크기 제한 → 계측 |
| `_directly_invoke_tool_call()` | `:896` | 지연 초기화 + `tool.invoke()` + 예외 흡수 |

CLI·HTTP·대화 워커·헬스체크·예약 프롬프트가 **같은 루프**를 쓴다. 동기 경로가 스트리밍
경로의 래퍼라 두 구현이 갈라지지 않는다 — 참고할 만한 구조다.

`call_stream`은 이름과 달리 **토큰 스트리밍이 아니다**. LLM은 `stream=False`로 부르고
(`:1380`) 반복 단위의 이벤트만 흘린다. UI에 글자가 흐르는 효과는 없다.

## 2. 루프 한 바퀴

```mermaid
flowchart TD
    A[요청 메시지] --> B[승인 결정·프론트엔드 도구 결과 반영]
    B --> C[고아 tool_call 정리]
    C --> D{i < max_steps?}
    D -- 아니오 --> X[예외: Too many LLM calls]
    D -- 예 --> E[마지막 회차면 tools=None]
    E --> F[컨텍스트 압축 필요하면 수행]
    F --> G[LLM 호출 stream=False]
    G --> H{tool_calls 있나?}
    H -- 없음 --> I[ANSWER_END 종료]
    H -- 있음 --> J[ThreadPool 16으로 병렬 실행]
    J --> K{승인/프론트엔드 대기?}
    K -- 예 --> L[서명 토큰 발급 → APPROVAL_REQUIRED 종료]
    K -- 아니오 --> M[도구 목록 변화 확인] --> D
```

1. **재개 처리** (`:1256` 이후) — `tool_decisions`가 있으면 승인된 도구를 실행하고 거절은
   오류 결과로 넣는다. `frontend_tool_results`도 여기서 이력에 끼운다.
2. **고아 정리** `_resolve_orphaned_tool_calls` (`:558`) — 승인 창을 닫고 새 질문을 하면
   결과 없는 `tool_call`이 남고, Anthropic/Bedrock은 그런 이력을 거부한다. "사용자가 취소"
   오류 결과를 합성해 짝을 맞춘다. **채팅 UI를 만들면 반드시 만나는 문제다.**
3. **마지막 회차 강제 결론** (`:1309`) — `tools = None if i == max_steps`. 상한 도달 시 도구를
   빼앗아 답을 강제한다. 기본 `max_steps`는 **100** (`holmes/config.py:113`).
4. **압축** (`:1318`) — [04](04-context-and-llm.md).
5. **LLM 호출** — `drop_params=True`, `TEMPERATURE` 기본 `1e-8` (`holmes/common/env_vars.py`).
6. **응답 정규화** `_merge_choices` (`:135`) — Responses API가 텍스트와 도구 호출을 여러
   choice로 나눠 주는 것을 하나로 접는다.
7. **빈 답 방어** `_empty_answer_message` (`:246`) — 도구 호출도 본문도 없으면 finish_reason별
   안내문으로 대체하고 **이력에도** 그 문장을 넣는다(다음 턴이 사용자가 본 것과 같은 것을 본다).
8. **병렬 실행** (`:1554`) — 회차마다 `ThreadPoolExecutor(max_workers=16)`. 병렬 **폭을 LLM이**
   정한다. 결과는 완료 순서대로 메시지에 붙는다(`as_completed`).
9. **도구 목록 갱신** — 회차 끝에 이름 집합을 비교해 바뀌었으면(OAuth 인증 등) 교체한다.

## 3. 가드레일 — 있는 것과 없는 것

| 가드 | 동작 | 위치 |
|---|---|---|
| 반복 호출 차단 | **같은 이름 + 완전히 같은 params**면 거부 오류. 비슷한 호출은 통과 | `holmes/core/safeguards.py` |
| 압축 후 가드 | 압축되면 기본적으로 반복 기록을 비운다. 단, 이력이 요청 하나에 안 들어갈 만큼 컸던 경우 큰 출력을 낸 호출은 계속 차단(압축 무한 루프 방지) | `tool_calling_llm.py:1354-1363` |
| 회차 상한 | 100, 마지막은 도구 없이 | `:1302-1309` |
| 도구 결과 크기 | 컨텍스트의 15%와 25,000토큰 중 작은 값. 초과 시 디스크로 | [04](04-context-and-llm.md) |
| 도구 예외 | 전부 `StructuredToolResult(status=ERROR)`로 흡수 | `:950` 부근 |
| 미승인 도구 | "실행도 대기도 되지 않았다"고 **명시**한 오류 | `:1615` 부근 |

반복 가드의 주석은 스스로 한계를 적는다: "Holmes가 읽기 전용일 때만 합리적이며, 변경을
가하게 되면 제거하거나 바꿔야 한다" (`safeguards.py`).

**코드에 없는 것** (판정 신뢰성 관점에서 중요):

- 최종 답의 근거 대조. 답은 자유 마크다운이고, 인용한 사실이 실제 도구 출력에 있는지
  **코드가 확인하지 않는다**. "근거 없는 추론 금지"는 프롬프트로만 요구한다([05](05-prompts-and-skills.md)).
- 총 도구 호출 수·총 비용·총 시간 상한. 루프에는 `max_steps`와 `cancel_event`뿐이다.
- 가설·태스크의 구조화 상태. `TodoWrite`가 있지만 **받은 목록을 그대로 되돌려 주는** 도구이고
  (`holmes/plugins/toolsets/investigator/core_investigation.py`) 기본 꺼짐이다. 응답 문구는
  "세션에 저장됐다"지만 별도 저장소는 없고 대화 이력에만 남는다.
- 결론 구조(원인·확신도·대안). 호출자가 `response_format`으로 JSON 스키마를 줄 때만 구조화된다.

## 4. 승인 흐름 — 서버 무상태 + 서명 토큰

승인 대기를 서버 메모리가 아니라 **클라이언트가 들고 있는 대화 이력**에 싣는다.

1. 도구가 `APPROVAL_REQUIRED`를 돌려준다.
2. 이력의 해당 `tool_call`에 `pending_approval`과 `approval_token`을 붙인다(`:1694`).
3. `approval_required` 이벤트로 이력 전체를 보내고 스트림을 끝낸다.
4. 클라이언트가 이력 + `tool_decisions`로 새 요청을 보낸다.
5. 토큰을 검증하고(`:399`), 1회용 필드를 지운 뒤 실행한다.

토큰은 HS256 JWT이고 `{tool_call_id, tool_name, args_hash}`에 묶이며 30일 유효하다
(`holmes/utils/approval_tokens.py`). 인자를 바꿔치기하면 해시가 달라져 거절된다. 과거에
이력을 위조해 승인된 척할 수 있었던 취약점(GHSA-6m4w-cmhp-f95f)의 수정이라고 모듈
docstring이 적고 있다.

운영 함정:

- `HOLMES_APPROVAL_SIGNING_KEY`를 안 주면 프로세스 시작 때 난수 키를 만든다 → **재시작하거나
  replica가 둘 이상이면 승인이 실패한다**.
- "다시 묻지 않기"로 저장한 bash prefix도 서명해 이력에 싣고 **클러스터(agent)별로 격리**한다
  (`:154`, `:164`).
- 토큰에 사용자나 대화 id는 없다. 재사용 방지는 "이력에서 필드를 지우는 것"이라, 클라이언트가
  지우기 전 이력을 다시 보내면 같은 호출이 다시 실행될 수 있다 **[추정 — 코드 구조에서 유추, 실증 안 함]**.
- HTTP API에서는 `ENABLE_CHAT_API_TOOL_APPROVAL=true`일 때만 켜진다. 기본은 꺼짐이고 요청의
  승인 필드를 무시한다(`server.py`의 `chat()`).

## 5. 취소

`cancel_event`를 회차 시작, LLM 응답 직후, 도구 완료 시점에 확인하고 rate-limit 대기도 깨운다.
이미 도는 도구 스레드는 못 죽이고, executor의 `with` 블록이 끝날 때까지 기다린다 **[추정: 파이썬
`ThreadPoolExecutor` 의미론]**. `server.py`의 `/api/chat`은 `cancel_event`를 **넘기지 않는다** —
클라이언트가 끊어도 즉시 멈추는 배선은 없다.

## 6. 이 리포와의 대조

| 관점 | HolmesGPT | 이 리포 |
|---|---|---|
| 제어 | LLM이 매 회차 결정 | 그래프·라운드·병렬 폭·종료를 코드가 결정 |
| 상태 | 메시지 배열 | 구조화 State(가설·태스크·증거 참조) |
| 문맥 격리 | 없음. 모든 도구 출력이 한 문맥에 쌓임 → 압축 필요 | 서브에이전트가 원문을 소화하고 요약과 증거 id만 올림 |
| 병렬 | LLM이 정하는 폭(최대 16 스레드) | `parallel_width`(기본 3) |
| 상한 | 100회차 | `max_rounds` + 역할별 `recursion_limit` |
| 검증 | 없음(프롬프트 요구) | `verify` 노드(LLM 없는 결정론) |
| 중단·재개 | 클라이언트가 이력을 다시 보냄 | 체크포인터 + `interrupt` |

가져올 만한 것: ① 완전 동일 호출 거부 ② "아무것도 대기 중이 아니다"를 명시하는 거절 문구
③ 고아 tool_call 정리 ④ 빈 답 방어 ⑤ 실패해도 사용량을 예외에 실어 보내기.
구체적 적용안은 [12](12-comparison.md)와 [13](13-adoption-decision.md).
