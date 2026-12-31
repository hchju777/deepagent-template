# 14. 세부 사항과 문서·코드 불일치

> 기준: `bdeec36`. 본문에서 빠진 작은 사실을 모았다. 표기 규칙은 [README](README.md).

## 1. 공식 문서와 코드가 다른 곳

HTTP API 쪽은 [07 §8](07-http-api.md), operator 쪽은 [09 §3](09-operator-and-deployment.md)에 있다.

| 문서의 주장 | 코드에서 본 것 |
|---|---|
| 내장 skill이 함께 제공된다 | 내장 디렉터리가 비어 있다 |
| 커밋마다 평가를 돌린다 | PR·라벨·댓글·주간 일정으로 돌고, 실패해도 막지 않는 단계가 있다 |
| 주간 벤치마크 10회 반복 | 기본 1회 |
| 평가 150개 이상 | 픽스처 디렉터리 293개 |
| 평가 문서의 `runbooks:` 필드 | 현재 이름은 `skills` |
| 심판 모델 `gpt-4.1` | 다른 모델로 바뀌어 있다 |
| 커버리지 하한 46% | 40% |
| `FEATURES.md`의 조사 `sections` API | 그런 엔드포인트가 없다 |
| bash 문서: `$(…)`는 항상 차단 | 안쪽 명령이 모두 허용 목록에 있으면 통과 |
| 원격 MCP 전송 방식 3종 | 4종(aws 추가) |
| SQL은 읽기 전용 | 정규식 기반의 최선 노력([06](06-toolsets-and-safety.md)) |
| Operator CRD 2종 | 3종 |
| 서버 메모리 권장 1024Mi | Helm 기본 2048Mi |
| "환각 없는 시각화" | 차트 **데이터**에만 해당한다. 해석 문장은 아니다 |

**시사점**: 공식 문서만 읽고 도입을 판단하면 틀린다. 특히 안전 관련 서술은 코드로 확인해야 한다.

## 2. 이름이 바뀐 것

| 옛 이름 | 현재 | 흔적 |
|---|---|---|
| runbook | skill | `/api/info`의 `runbooks_count`, 평가 문서, DB 테이블 `HolmesRunbooks` |
| `/api/investigate`, `/api/issue_chat` | 없음. `/api/chat`으로 통합 | DeepWiki, 헤더 전달 문서 |
| `kubectl_run` toolset | 없음. MCP 추가 기능으로 대체된 것으로 보인다 **[추정]** | DeepWiki |
| 도구 mock 기반 평가 | 실제 환경 기반 | DeepWiki의 용어 |

## 3. 작지만 유용한 설계

- **메모리 상한과 안내**: 도구 명령 앞에 `ulimit -v`를 붙이고, 메모리로 죽으면 "더 좁혀서 다시 시도하라"는 문장을 LLM에게 준다(`holmes/utils/memory_limit.py`).
- **인자 교정**: LLM이 배열을 문자열로 보내는 식의 흔한 실수를 스키마에 맞춰 고친다(`holmes/core/json_schema_coerce.py`). 편하지만 등재 스키마 앞에 두면 느슨해지므로 이 리포에는 권하지 않는다.
- **압축 때 이미지를 제거**하고 "이미지 n개가 있었다"는 문구를 남긴다.
- **최근 로그 우선 절단**: 로그가 넘치면 오래된 쪽부터 자르고 잘렸다고 적는다.
- **Prometheus 메타데이터 상한 100건 + `_truncated`**: 불완전함을 숨기지 않는다.
- **앵커 전용 설정 키**: `anchors:`는 코드가 무시하고 YAML 별칭 정의에만 쓴다.
- **서로 다른 신뢰 경계의 CI**: 포크 PR 코드는 별도 폴더에, 결과 댓글 스크립트는 기준 브랜치에서 가져온다.
- **문서 예제를 시험**: HTTP API 문서의 curl 예제를 테스트가 검증한다. 문서 전용 변경이어도 이 파일이 바뀌면 테스트가 돈다.
- **이메일 대신 요청 id로 피드백 연결**: 답과 평가가 `request_id`로 이어진다.

## 4. 작지만 위험한 동작

- `kubernetes_jq_query`의 실패 함수가 종료 코드 0으로 끝나 **실패가 성공으로 보고**된다.
- 파드 로그는 전부 받은 뒤 거른다. 큰 로그에서 느리고 메모리를 쓴다.
- YAML 도구 명령과 전제조건 명령에는 타임아웃이 없다.
- 로그에 남기지 않는 헤더는 세 가지뿐이다. `X-API-Key`로 보낸 공유 키도 도구 문맥에 들어간다.
- 대화 워커 경로는 `ENABLE_CHAT_API_TOOL_APPROVAL`을 보지 않는다. 플래그를 껐다고 승인 기능 전체가 꺼지는 것이 아니다.
- Alertmanager 소스는 `labels['severity']`를 바로 읽는다. 라벨이 없는 알림에서 실패할 수 있다 **[추정]**.
- Slack에서 온 질문인지를 질문 맨 앞의 정해진 문구로 판별한다(`holmes/core/usage_recorder.py:55`). 보내는 쪽이 문구를 바꾸면 출처 분석이 조용히 깨진다.

## 5. 환경변수 (`holmes/common/env_vars.py`에서 추출)

기본값은 코드의 값이고 Helm이 덮어쓸 수 있다. Robusta 전용 접속 값(`STORE_*`, `ROBUSTA_*`)은 뺐다.

| 변수 | 기본값 | 뜻 |
|---|---|---|
| `HOLMES_HOST` / `HOLMES_PORT` | `0.0.0.0` / 5050 | 바인드 |
| `HOLMES_SSL_CERTFILE`, `_KEYFILE`, `_KEYFILE_PASSWORD`, `_CA_CERTS` | 빈 값 | TLS, mTLS |
| `HOLMES_API_KEY` | 없음 → 무인증 | `server.py`에서 읽음 |
| `HOLMES_APPROVAL_SIGNING_KEY` | 없음 → 난수 | `approval_tokens.py`에서 읽음 |
| `ENABLE_CHAT_API_TOOL_APPROVAL` | false | HTTP 승인 |
| `ENABLED_BY_DEFAULT_TOOLSETS` | `kubernetes/core,kubernetes/logs,robusta,internet` | 기본 활성 |
| `TEMPERATURE` | 1e-8 | 빈 값이나 `none`이면 아예 보내지 않는다. 이 파라미터를 거부하는 모델에 필요하다 |
| `REASONING_EFFORT`, `THINKING` | 빈 값 | 추론 강도 |
| `FALLBACK_CONTEXT_WINDOW_SIZE` | 200000 | 모르는 모델의 컨텍스트 |
| `MAX_OUTPUT_TOKEN_RESERVATION` | 16384 | 출력 예약 |
| `LLM_REQUEST_TIMEOUT` | 600초 | |
| `LLM_RATE_LIMIT_MAX_WAIT_SECONDS` | 30 | 용량 오류 대기 예산 |
| `HOLMES_DISABLE_STRICT_TOOL_CALLS` | false | 켜면 strict 스키마 해제 |
| `TOOL_CALL_SAFEGUARDS_ENABLED` | true | 반복 호출 차단 |
| `TOOL_MAX_ALLOCATED_CONTEXT_WINDOW_PCT` / `_TOKENS` | 15 / 25000 | 결과 하나의 상한 |
| `HOLMES_TOOL_RESULT_STORAGE_PATH` | 임시 폴더의 `.holmes` | spill 위치 |
| `ENABLE_CONVERSATION_HISTORY_COMPACTION` | true | 압축 |
| `CONTEXT_WINDOW_COMPACTION_THRESHOLD_PCT` | 95 | 압축 시작점 |
| `TOOL_MEMORY_LIMIT_MB` | 아키텍처별 | 도구 메모리 |
| `KUBERNETES_LOGS_TIMEOUT_SECONDS` | 60 | |
| `HOLMES_LOGS_DEFAULT_TAIL_LINES` / `MAX` | 500 / 5000 | |
| `MAX_GRAPH_POINTS` / `_HARD_LIMIT` | 300 / 600 | 시계열 점 수 |
| `SSE_READ_TIMEOUT`, `MCP_TOOL_CALL_TIMEOUT_SEC` | 120 | MCP |
| `TOOLSET_STATUS_REFRESH_INTERVAL_SECONDS` | 300 | 상태 재점검 |
| `HOLMES_TOOLSET_PREREQ_TIMEOUT_SECONDS` | 20 | 전제조건 공유 마감 |
| `LITELLM_COST_MAP_REFRESH_INTERVAL_SECONDS` | 86400 | 외부 통신 주기 |
| `ENABLE_CONVERSATION_WORKER` | true | Supabase가 있어야 실제로 돈다 |
| `CONVERSATION_WORKER_MAX_CONCURRENT` | 5 | |
| `CONVERSATION_WORKER_EVENT_BATCH_INTERVAL_SECONDS` | 1.0 | 이벤트 묶음 |
| `CONVERSATION_WORKER_POLL_INTERVAL_SECONDS_WITH_REALTIME` / `_WITHOUT_` | 300 / 30 | 폴링 |
| `CONVERSATION_WORKER_SLOT_STUCK_WARN_SECONDS` | 1800 | 경고만 하고 끊지 않는다 |
| `TOOL_CALLER_MAX_CONCURRENT` | 10 | 원격 도구 |
| `REMOTE_TOOL_RESULT_MAX_BYTES` | 1 MiB | |
| `ENABLED_SCHEDULED_PROMPTS` | true | 폴링 60 / 900초 |
| `ENABLE_TELEMETRY`, `SENTRY_DSN` | false, 빈 값 | |
| `LOG_LLM_USAGE_RESPONSE`, `TRACE_TOKEN_USAGE` | false | |
| `BASH_TOOL_UNSAFE_ALLOW_ALL` | false | **읽는 코드가 없다** |
