# 07. HTTP 서버와 API 계약

> 기준: `bdeec36`. 구현은 리포 루트의 `server.py`(1,061줄), 계약 문서는 `docs/reference/http-api.md`.

## 1. 엔드포인트

| 메서드·경로 | 용도 | 비고 |
|---|---|---|
| `POST /api/chat` (`server.py:580`) | 조사·대화의 **유일한** 진입점 | `stream=true`면 SSE |
| `GET /api/model` (`:862`) | 모델 이름 목록 | `model_name`이 배열이 아니라 **JSON 문자열**. 두 번 파싱해야 한다 |
| `GET /api/info[?detail=full]` (`:903`) | 버전·가동 시간·toolset 상태 | full은 설정 경로, toolset별 오류, MCP 서버 이름까지 노출 |
| `GET /healthz` (`:956`) | liveness | 일부러 `async`. 스레드풀이 채팅으로 꽉 차도 응답해 pod 재시작을 막는다 |
| `GET /readyz` (`:961`) | readiness | |
| `POST /api/oauth/callback` (`:508`) | toolset OAuth 코드 교환 | |
| `/api/checks/*` | 헬스체크 실행 | [09](09-operator-and-deployment.md) |
| `POST /api/admin/reload[/toolsets\|/models]` | 무중단 재적재 | `ENABLE_ADMIN_API=true`일 때만 등록 |

대화 목록·조회·삭제, 이벤트 재생, 보고서, 사용자, 피드백 엔드포인트는 **없다**.

## 2. `/api/chat` 요청 (`holmes/core/models.py:196`, `:332`)

| 필드 | 의미 |
|---|---|
| `ask` | 질문. 스키마상 필수. 재개 요청이면 빈 문자열을 보낸다 |
| `conversation_history` | 이전 턴에서 받은 **전체** 메시지 배열. 첫 항목은 system이어야 한다 |
| `model` | `model_list`의 이름. 모르는 이름이면 폴백 모델이 답한다([04](04-context-and-llm.md)) |
| `stream` | SSE 여부 |
| `images` | URL, data URI, 또는 `{url, detail, format}` |
| `response_format` | JSON 스키마 구조화 출력 |
| `additional_system_prompt` | 시스템 프롬프트 뒤에 붙는 텍스트 |
| `behavior_controls` | 프롬프트 절 켜고 끄기([05](05-prompts-and-skills.md)) |
| `enable_tool_approval`, `tool_decisions` | 승인 흐름. 서버 플래그가 꺼져 있으면 무시 |
| `frontend_tools`, `frontend_tool_results` | 브라우저가 실행하는 도구([08](08-web-portal.md)) |
| `user_id`, `user_email` | 신원. `user_id`는 승인 플래그가 꺼져 있으면 버려진다. **서버가 검증하지 않는다** |
| `request_type`, `request_source`, `source_ref`, `is_internal`, `meta` | 사용량 분석용 꼬리표 |
| `conversation_id`, `conversation_source`, `conversation_link` | 대화 묶음 키와 출처 링크 |

응답(비스트리밍): `analysis`(마크다운), `conversation_history`, `tool_calls`, `pending_approvals`, `metadata`.

작은 배려: `Content-Type`을 빠뜨린 요청도 body를 직접 파싱해 받는다(`models.py`의 before-validator).

## 3. 상태를 누가 갖는가

`/api/chat`은 **완전 무상태**다. 이력은 클라이언트가 보관해 매번 통째로 다시 보낸다.

- 장점: 서버 수평 확장, DB 불필요, 재개가 "이력을 다시 보내기"로 통일된다.
- 단점: 이력에 도구 원문 출력과 시스템 프롬프트가 다 들어 있어 **브라우저로 그대로 나간다**.
  클라이언트가 과거 도구 결과를 고쳐 보내도 서버는 모른다(승인 토큰만 서명으로 보호). 감사 기록이
  서버에 없다. 요청 크기가 대화에 비례해 자란다.

따라서 포탈을 만든다면 브라우저가 직접 부르지 말고 **BFF(중간 서버)가 이력을 보관**해야 한다.

## 4. SSE 이벤트 9종 (`holmes/utils/stream.py:18`)

| 이벤트 | 의미 | 주요 필드 |
|---|---|---|
| `start_tool_calling` | 도구 시작 | `tool_name`, `id` |
| `tool_calling_result` | 도구 결과 | `tool_call_id`, `name`, `description`, `result{status,data,error,params}` |
| `ai_message` | 중간 발화·추론 | `content`, `reasoning`, `metadata` |
| `token_count` | 매 회차 사용량 | `metadata` |
| `conversation_history_compaction_start` / `conversation_history_compacted` | 압축 시작·완료 | 토큰 전후, 요약문, 새 이력, 비용 |
| `approval_required` | 사람 승인 또는 프론트엔드 도구 대기. **스트림 종료** | `pending_approvals`, `pending_frontend_tool_calls`, `conversation_history` |
| `ai_answer_end` | 최종 답. **스트림 종료** | `analysis`, `conversation_history`, `metadata` |
| `error` | 실패 | `error_code`(5204 rate limit, 1 일반), `msg`, `description` |

포탈을 만들 때 걸리는 점:

- **이벤트 id·순번이 없다.** 끊기면 이어 받을 수 없고 처음부터 다시 물어야 한다.
- `POST`라서 브라우저 기본 `EventSource`를 못 쓴다. `fetch` 기반 파서가 필요하다.
- 스트림이 시작되면 HTTP 상태는 이미 200이다. **오류는 `error` 이벤트로만** 온다.
- 토큰 단위 스트리밍이 아니다. 긴 LLM 호출 동안 아무 이벤트도 없다. 코드에서 heartbeat를 찾지 못했으므로
  프록시 idle timeout을 넉넉히 둬야 한다.
- 이벤트에 `tool_name` 같은 **엔진 내부 이름**이 그대로 실린다. 이 리포의 규율 7이 막는 결합이다.

## 5. 인증 (`server.py:458`)

- `HOLMES_API_KEY` **하나를 모두가 공유**한다. `X-API-Key` 또는 `Authorization: Bearer`.
- 미설정이면 인증이 없다. Helm 차트는 기본으로 키를 만들어 준다. 기본 바인드는 `0.0.0.0:5050`.
- 사용자·역할·대화 소유권·사이트별 접근 제어가 **없다**. 문자열 비교도 상수 시간이 아니다(`!=`).
- 경로 판정에 `request.url.path` 대신 ASGI 원본 경로를 쓴다. 조작된 `Host` 헤더로 우회하는
  CVE-2026-48710 대응이라고 주석이 밝힌다. 경로로 인증을 면제하는 미들웨어를 만들 때 참고할 것.
- TLS·mTLS는 `HOLMES_SSL_*`로 켠다. CORS 미들웨어는 없다.

이 리포의 `src/api/auth.py`(토큰→주체 표, `compare_digest`)와 `access.allow`(사이트별 권한), 미인가를
404로 숨기는 정책이 **이미 더 앞서 있다**.

## 6. 헤더 전달

들어온 요청의 헤더를 toolset 설정의 `{{ request_context.headers['X-…'] }}` 템플릿으로 하류 호출에
실을 수 있다(`docs/data-sources/header-propagation.md`). `Authorization`·`Cookie`·`Set-Cookie`는 기본 차단.
사용자 권한으로 하류 시스템을 조회하는(위임) 설계의 참고가 된다.

## 7. 실행 모델

- 엔드포인트가 동기 `def`라 스레드풀에서 돈다. 채팅 하나가 스레드 하나를 끝까지 점유한다.
- 요청마다 임시 디렉터리를 만들고 스트림이 끝나면 지운다(`:556`).
- toolset 상태를 300초마다 다시 점검하고, 실패한 MCP는 30→60→120초로 더 자주 재시도한다(`:281`, `:295`).

## 8. 문서와 코드가 다른 곳

| 문서의 주장 | 코드 |
|---|---|
| `behavior_controls`에 `ai_safety`가 있다 | `PromptComponent` enum에 없다. 경고만 남기고 무시된다 |
| admin 엔드포인트는 인증이 없다 | 플래그가 켜져야 등록되고, API 키가 있으면 미들웨어가 함께 막는다 |
| `/api/model`이 배열을 준다 | JSON 문자열을 준다 |
| `/api/info`가 runbook 수를 준다 | `runbook`이라는 toolset을 찾는데 이름이 `skills`로 바뀌었다(`toolset_manager.py:58`). 0으로 나올 것이다 **[추정]** |
| 모르는 모델이면 실패한다 | 폴백 모델로 답한다 |
| 헤더 전달 예시가 `/api/investigate`를 든다 | `server.py`에 그 경로가 없다 |
