# 08. 웹 포탈 — HolmesGPT는 어떻게 했고, 우리는 무엇을 가져올 것인가

> 기준: `bdeec36`. 표기 규칙은 [README](README.md). 이 리포 쪽 사실은 `src/api/`를 직접 읽고 적었다.

## 1. 결론 먼저

1. **HolmesGPT를 도입해도 웹 포탈은 따라오지 않는다.** 완성된 웹 UI는 Robusta라는 별도 상용 플랫폼이고
   그 소스는 이 리포에 없다. 문서도 "Install Web UI (3rd party)"라고 부른다
   (`docs/installation/ui-installation.md`). SaaS 또는 self-hosted로 제공된다고 적혀 있다.
2. 리포에 있는 UI 소스는 `experimental/ag-ui` **데모** 하나이고, 운영용이 아니라고 명시한다.
3. 그러나 Robusta UI와 맞물리는 **서버 쪽 코드(대화 워커)는 공개**돼 있다. 여기서 배울 것이 가장 많다.
4. 이 리포의 `api`는 이벤트 로그·재접속·사용자 권한에서 이미 Holmes의 공개 API보다 포탈에 적합하다.
   빠진 것은 주로 **목록·검색·화면용 조회 API**다(§7).

## 2. HolmesGPT의 UI 표면 전체

| 표면 | 상태 | 상태 보관 | 참고 가치 |
|---|---|---|---|
| Robusta 웹 UI | 상용, 소스 없음 | Supabase | 서버 계약만 관찰 가능 — §3 |
| `/api/chat` + 자작 프런트엔드 | 공식 지원 API | 클라이언트 | [07](07-http-api.md) |
| AG-UI 데모 | 실험 | 클라이언트 | §5 |
| Backstage | `docs/installation/backstage-integration.md`, 3rd party 비공개 베타 | — | 사내 포탈에 끼우는 형태라는 점 |
| Slack·Teams | 문서 있음, Robusta 경유 | — | 알림에서 바로 질문하는 흐름 |
| 터미널 대화형 | `holmes ask` | 프로세스 메모리 | 슬래시 명령, 승인 프롬프트 |

## 3. 운영 UI의 백엔드 — 대화 워커

`holmes/core/conversations_worker/`. 브라우저가 Holmes에 직접 붙지 않는다. **DB를 가운데 두고
UI와 에이전트가 서로를 모른다.**

```mermaid
sequenceDiagram
    participant UI as 브라우저(Robusta UI)
    participant DB as Supabase(Conversations / ConversationEvents)
    participant H as Holmes(클러스터 안)
    UI->>DB: 대화 행(pending) + user_message 이벤트
    DB-->>H: broadcast holmes:submit:{account}:{cluster}
    H->>DB: claim RPC(빈 슬롯 수만큼) → running
    H->>DB: 이벤트 배치 추가(약 1초 간격)
    DB-->>UI: 실시간 구독으로 이벤트 전달
    H->>DB: 종료 이벤트 + 상태 completed/failed
```

Holmes는 **밖으로 나가는 연결만** 쓴다. 클러스터에 인바운드를 열 필요가 없다.

### 상태와 소유권

- 상태: `pending → running → completed / failed / stopped / timeout`.
- 모든 쓰기가 `assignee` + `request_sequence`로 보호된다. 다른 워커가 가져갔거나 사용자가 중지하면
  쓰기가 거절되고(`ConversationReassignedError`) 워커는 **상태를 건드리지 않고** 물러난다
  (`processor.py:97`). 이 리포의 lease + `question_seq`와 같은 목적이다.
- `approval_required`로 멈춘 대화도 상태는 `completed`다. "사람을 기다리는 중"을 상태만으로 구별할 수 없다.
  이 리포의 `awaiting_human`이 더 명확하다.

### 동시성 — 실행 풀(executor)

- 풀 이름별로 동시 실행 수가 다르다: `manual`=10, `auto`=1, 그 외 5. 풀당 상한 64, 풀 개수 상한 16.
- **의도**: 자동 조사가 몰려도 사람이 직접 물은 대화가 밀리지 않는다.
- 계정 설정으로 크기를 바꾸면 재시작 없이 다음 점검 주기에 반영된다(`registry.py:231`).
- 만들 수 없는 풀을 가리키는 행은 `pending`에 방치하지 않고 **가져와서 실패 처리**한다(`registry.py:254`).
  사용자가 이유를 보게 하려는 것이다.

### 깨우기

방송은 유실될 수 있다고 보고 폴링을 안전망으로 겸한다. 실시간 연결이 살아 있으면 300초, 끊기면 30초.

### 이벤트 저장 (`event_publisher.py`)

- 약 1초 단위로 묶어 쓴다. 종료·`token_count`·압축 이벤트는 즉시 밀어낸다.
- 전체 이력이 담긴 이벤트가 오면 이전 이벤트를 `compacted=true`로 표시한다. 다시 읽을 때 그것을 건너뛰어
  재생 비용을 제한한다.
- 다음 턴의 이력은 마지막 종료 이벤트의 `messages`에서 복원한다(`processor.py:259`).
  이미 답한 질문은 다시 실행하지 않는다.

### 신원

`user_id`는 DB의 행 수준 보안에 묶인 **대화 행에서만** 읽는다. 이벤트 payload의 `user_id`가 행과 다르면
그 턴을 거절한다. 브라우저가 쓸 수 있는 필드를 신원으로 믿지 않는다는 원칙이다. 자동 워크플로가 만든
사람의 OAuth 토큰을 쓰지 않게 하는 `oauth_enabled=false`도 있다.

### 종료와 장애

- 정상 종료 시 진행 중인 대화를 오류 5205로 정리한다. 비정상 종료는 DB 쪽 주기 작업이 치운다고 주석이 설명한다.
- **조사 중간 체크포인트가 없다.** 중단된 턴은 사용자가 다시 물어야 한다. 이 리포는 LangGraph 체크포인트로 이어 간다.

## 4. 화면이 필요로 하는 세부 장치

| 장치 | 방식 | 근거 |
|---|---|---|
| **프론트엔드 도구** | 클라이언트가 요청마다 JSON 스키마로 도구를 선언하고 LLM이 부른다. `pause`는 멈추고 결과를 기다리며, `noop`은 즉시 성공 처리한다. 매 요청 다시 보내야 하고 기존 도구와 이름이 겹치면 400 | `holmes/core/tools_utils/frontend_tools.py` |
| **그래프 삽입** | 답에 `<< {"type":"promql","tool_call_id":"…"} >>`. UI가 해당 도구 결과를 찾아 차트로 그린다. LLM이 수치를 옮겨 적지 않는다 | `plugins/toolsets/prometheus/prometheus_instructions.jinja2:21` |
| **변경 증거 링크** | `<< {"type":"diff","evidence_id":"…"} >>` | `plugins/toolsets/robusta/robusta_instructions.jinja2:15` |
| **도구 이미지** | `![설명](tool-image://<tool_call_id>)` | `holmes/core/models.py:65` |
| **개체 언급** | 질문 속 `<<{type,name,…}>>`를 사람이 읽는 문장으로 바꿔 LLM에 준다 | `holmes/utils/tags.py` |
| **출처 링크 검증** | 시스템 프롬프트에 들어갈 링크를 허용 호스트·길이·문자로 거른다. 프롬프트 인젝션과 피싱 링크 세탁을 막는다 | `holmes/core/conversation_links.py` |
| **안전한 오류 문구** | 평문 두 문장까지만 통과 | `holmes/core/error_info.py` |
| **피드백 손잡이** | 응답 `metadata.request_id`. UI가 나중에 평가를 붙인다 | `server.py`의 `chat()` 주석 |
| **사용량 기록** | 토큰·비용·종류·출처를 별도 스레드풀(4)로 저장해 응답을 막지 않는다 | `holmes/core/usage_recorder.py` |

> 참조 태그 방식의 핵심은 **LLM은 id만 쓰고 데이터는 UI가 원본에서 가져온다**는 점이다. 이 리포의 evidence id와
> 정확히 맞는다. 다만 Holmes는 태그 속 id가 실재하는지 서버에서 검사하지 않는다. 우리는 규율 3에 따라
> 실재하는 id만 렌더해야 한다.

## 5. AG-UI 데모에서 볼 것

- 서버 `experimental/ag-ui/server-agui.py`(510줄): Holmes 이벤트를 AG-UI 프로토콜 이벤트로 바꾸는 어댑터.
- 화면: React 18 + CRA(`react-scripts` 5), `@ag-ui/client` 0.0.38, Chart.js, react-markdown.
- 도구 셋(`graph_timeseries_data`, `execute_promql_query`, `execute_ppl_query`)으로 채팅이 차트를 띄우고
  Metrics·Logs 페이지를 이동시킨다. 현재 화면 문맥(`pageContext`)을 매 요청에 실어 "이 그래프 왜 이래?"가 통한다.
- **따라 하지 말 것**: CORS `*`에 credentials 허용. 화면 도구 호출을 LLM이 아니라 서버의 도구 이름 조건문이
  만든다. 화면이 돌려준 도구 결과를 무시한다. 클라이언트가 120초에 포기하는데 `Promise.race`라 **요청은 계속 돈다**.

가져올 것은 코드가 아니라 **"채팅이 화면을 움직이고, 화면이 문맥을 준다"**는 상호작용이다.

## 6. 이 리포의 포탈 준비 상태

| 필요 | Holmes 공개 API | 이 리포 `api` |
|---|---|---|
| 서버 측 영속 | 없음(Robusta가 담당) | 있음(케이스·증거·판정·이벤트) |
| 진행 상황 실시간 | SSE, 재접속 불가 | SSE + `?since=N` 재생, `id:`에 seq |
| 엔진과의 분리 | 도구 이름이 노출됨 | 6종 도메인 이벤트 |
| 사용자 인증 | 공유 키 하나 | 토큰→주체, 사이트별 권한, 404로 숨김 |
| 질문·답 경합 방지 | 없음 | `question_seq` → 409 |
| 답변 중복 방지 | 없음 | `key` |
| 결과 형식 | 자유 마크다운 | 구조화 판정 + HTML/MD 보고서 |
| 사람 피드백 | Robusta 쪽 RPC | `POST /cases/{id}/label` |
| 자유 대화 | **강함** | 없음(증상 접수와 되묻기만) |
| 화면 제어 도구 | **있음** | 없음 |
| 이미지 입력 | **있음** | 없음 |

## 7. 포탈을 만들기 전에 메울 것

앞의 다섯은 실제 코드에서 확인한 빈자리다.

1. **목록 페이지네이션** — `GET /cases`가 상태별 전체를 읽어 파이썬에서 거른다(`src/api/routes_reads.py`). `cases`는
   계속 자란다([backlog](../backlog.md) §1.1과 같은 뿌리). 커서, 기간·`concern`·판정 필터, 최신순 정렬이 필요하다.
2. **사이트 목록 API** — 모든 조회가 `gbm`+`fct`를 요구하는데 **내가 볼 수 있는 사이트**를 알려 주는 경로가 없다. 첫 화면을 못 그린다.
3. **`GET /scenarios`** — 이미 backlog 3.7.
4. **SSE 자동 재접속** — `id:`는 보내지만 `Last-Event-ID` 헤더는 읽지 않는다. 브라우저가 자동 재접속하면
   처음 URL의 `since`부터 **중복 수신**한다. 헤더를 읽거나 클라이언트가 seq로 중복을 제거해야 한다.
5. **브라우저 인증** — 기본 `EventSource`는 `Authorization` 헤더를 못 붙인다. `fetch` 스트리밍이나 같은 출처의
   BFF + 쿠키 세션이 필요하다. `src/api/auth.py`가 이미 "발급·세션은 프록시의 일"로 정했으므로 BFF/SSO 프록시가 맞는다.
6. **증거 원문 조회** — 보고서는 있지만 증거 하나를 id로 여는 API가 없다. §4의 참조 태그를 쓰려면 필요하다.
   원문에 민감 데이터가 있을 수 있으니 권한과 마스킹을 먼저 정한다.
7. **응답 모델 고정** — 일부가 `dict` 그대로다(backlog P13-6, P14-5). 타입 생성을 쓰려면 먼저 닫아야 한다.
8. **SSE 부하** — 접속자마다 저장소를 폴링한다(backlog 3.15). 케이스별 폴러 하나를 공유하거나 Mongo change stream을 검토.
9. **취소** — 진행 중인 조사를 멈추는 API가 없다. Holmes의 `request_sequence` 증가 방식이 참고가 된다.

## 8. 권장 구성

```mermaid
flowchart LR
    B[브라우저 SPA] -->|쿠키 세션| P[SSO 프록시 / BFF]
    P -->|Bearer 주체 토큰| A[api 프로세스]
    A --> M[(Mongo: 케이스·이벤트·증거)]
    W[워커·순찰 데몬] --> M
    W --> T[(대상 시스템: 읽기 전용)]
```

- 지금의 `api`/워커 분리를 유지한다. Holmes의 운영 구조(UI ↔ DB ↔ 에이전트)와 이미 같은 모양이다.
- 화면 순서: ① 케이스 목록 ② 케이스 상세(타임라인·판정·대안·증거) ③ 질문 답변 ④ 라벨 피드백 ⑤ 순찰·집계 현황.
  여기까지는 대화형 LLM 없이 된다.
- 그다음 단계로 **"이 케이스에 대해 묻기"**를 얹는다. 자유 대화 조사가 아니라 저장된 증거만 읽는 질의응답으로 시작하면
  `api`가 대상 시스템에 붙지 않는다는 규율 9를 지킬 수 있다.
- 화면 도구를 도입한다면 `noop`형(화면 이동·필터)부터. `pause`형은 재개 경로가 하나 더 생긴다.
- 사람이 연 케이스와 순찰이 연 케이스의 실행 슬롯을 나누는 것을 검토한다(Holmes의 `manual`/`auto`).
