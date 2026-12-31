# 04. 컨텍스트 관리와 LLM 계층

> 기준: `bdeec36`. 공식 설명은 `docs/reference/context-management.md`이고, 아래는 코드와 대조한 결과다.

## 1. 두 단계 방어

| 단계 | 대상 | 시점 | 비용 |
|---|---|---|---|
| ① 디스크로 빼기(spill) | 도구 결과 **하나** | 도구 실행 직후 | 없음 |
| ② 이력 압축(compaction) | 대화 **전체** | LLM 호출 직전 | LLM 호출 1회 이상 |

### ① `spill_oversized_tool_result` (`holmes/core/tools_utils/tool_context_window_limiter.py`)

- 한도: `min(컨텍스트 × TOOL_MAX_ALLOCATED_CONTEXT_WINDOW_PCT(15%), 25,000토큰)` (`holmes/core/llm.py:578`).
- 초과하면 원문을 `/tmp/.holmes/<uuid>/tool_results/`에 저장하고, 문맥에는 **경로 + 미리보기 +
  `cat … | jq/grep` 사용법**만 남긴다. 이미지도 파일로 빼고 `read_image_file`로 다시 읽게 한다.
- 조건: `bash` toolset이 켜져 있고 allowlist가 `none`이 아닐 것(`tool_calling_llm.py:351`). 아니면
  **데이터를 버리고** "질의를 좁혀라"는 오류를 돌려준다.
- 오류 결과의 인라인 미리보기는 500자.
- **수명 함정**: 디렉터리는 요청이 끝나면 지워지는데(`filesystem_result_storage.py`의 `finally`)
  파일 경로는 대화 이력에 남는다. 후속 턴에서 모델이 그 경로를 읽으면 실패한다 **[추정: 두 코드에서 유추]**.

### ② `compact_if_necessary` (`holmes/core/truncation/input_context_window_limiter.py:85`)

- 조건: `(현재 토큰 + 최대 출력 토큰) > 컨텍스트 × 95%` (`CONTEXT_WINDOW_COMPACTION_THRESHOLD_PCT`).
- 결과: **원래 시스템 프롬프트 + 요약(user 역할) + 마지막 사용자 메시지**.
- 1차 시도는 이력을 원형 그대로 `tools`까지 붙여 보낸다 → 직전 호출의 프롬프트 캐시를 재사용한다.
- 실패하거나 너무 크면 도구 블록을 텍스트로 펴고 **조각 요약**한다: "지금까지 요약 + 다음 조각"을
  반복해 아무 메시지도 버리지 않는다. 길이 초과로 거절되면 예산을 절반으로 줄여 최대 3회 시도.
- 요약을 assistant가 아니라 **user 메시지**로 넣는 이유: 확장 사고 블록의 서명이 깨져 Bedrock이
  거부한다(`compaction.py:379` docstring).
- 요약 프롬프트는 8개 절(요청·개념·리소스·도구 호출 전부와 성패·문제 해결·남은 일·현재 작업·다음 단계)을
  요구한다(`holmes/plugins/prompts/conversation_history_compaction.jinja2`).
- 그래도 안 줄면 `CompactionInsufficientError` — "새 대화를 시작하라".

**감사 관점의 한계**: 압축 뒤 모델의 근거는 원문이 아니라 **자기 요약**이다. 요약이 틀리면 이후
추론이 그 위에 쌓이고, 코드로 대조할 원문 참조도 이력에서 사라진다.

## 2. 토큰 계산과 모델 한도 (`holmes/core/llm.py`)

- `litellm.token_counter`로 메시지별로 세고 메시지 dict의 `token_count`에 캐시한다(`:782`).
  전송 직전 이 내부 필드를 벗긴다.
- Anthropic 이미지는 litellm이 과소평가해 `(w×h)/750`으로 따로 센다.
- 컨텍스트 크기: 모델 설정 → `OVERRIDE_MAX_CONTENT_SIZE` → litellm 비용표 → **기본 200,000** (`:352`).
- 출력 상한: `max(64,000, 컨텍스트 12%)`를 모델 실제 한도로 자른다(`:391`). 항상 명시해 보낸다 —
  안 보내면 litellm이 비용표에 없는 Anthropic 별칭에 4,096을 넣어 답이 잘린다.

> **사내 모델 게이트웨이를 쓰면 주의**: 별칭이 비용표에 없으면 컨텍스트를 20만으로 가정한다.
> 실제가 더 작으면 압축이 너무 늦게 걸린다. 반드시 override하라. 비용표에서 모델을 못 찾으면
> 외부 URL에서 비용표를 다시 받으려 시도하므로(`:79`) 폐쇄망에서는 실패 로그가 남는다.

## 3. 공급자 추상화

- 모든 호출은 **litellm** 하나를 거친다. 모델은 `model_list`(이름 → 파라미터)로 여러 개 등록하고
  요청이 이름으로 고른다. `LLMModelRegistry` (`:1043`).
- **없는 모델 이름을 요청하면 오류가 아니라 폴백 모델로 답한다**(`get_model_params` `:1412`: 로그만
  남기고 `_fallback_model()`). 문서(`docs/reference/http-api.md`)는 "실패한다"고 적어 코드와 다르다.
  UI에서 모델 선택을 제공한다면 실제 사용 모델을 되돌려 보여줘야 한다.
- 프롬프트 캐시: 마지막 메시지에 `cache_control` 주입(`:884` 이하). Gemini 경로는 제외.
- 공급자별 우회가 많다: Bedrock의 strict 스키마 제거, Azure Entra 토큰, `temperature` 미지원 모델 등.

## 4. 재시도 (`holmes/core/llm_rate_limit.py`)

- 대상: rate limit, 과부하(529), 503. 할당량 소진(`insufficient_quota` 등)은 기다려도 안 풀리므로 제외.
- **대기 시간 총예산** 30초(`LLM_RATE_LIMIT_MAX_WAIT_SECONDS`). 횟수가 아니라 시간으로 제한한다.
- `Retry-After`는 정확한 시각이 아니라 **하한**으로 쓰고 지터를 더한다(동시 기상 방지).
- LLM 호출 **하나만** 재시도한다. 조사 전체를 다시 돌리지 않으므로 이미 한 도구 작업이 보존된다.
- 취소 이벤트가 대기를 깨운다. 요청 자체의 타임아웃은 600초.

## 5. 오류 정보 (`holmes/core/error_info.py`)

사용자에게 보일 공급자 메시지를 "비밀 마스킹"이 아니라 **허용 목록 방식**으로 거른다. 최대
2문장·200자이고 단어가 순수 알파벳일 때만 통과시키므로 키·호스트·경로·id가 형식상 실릴 수 없다.
웹 포탈에 LLM 오류를 노출할 때 그대로 본받을 만하다.

## 6. 이 리포에 주는 시사점

| Holmes 기법 | 이 리포에서의 필요성 |
|---|---|
| 이력 압축 | 낮음. 서브에이전트가 문맥을 격리하고 리드는 요약과 id만 본다 |
| 큰 결과를 저장하고 경로만 남기기 | 원리는 같다. 이 리포는 임시 파일이 아니라 **증거 저장소**에 남기므로 감사에 더 낫다 |
| 출력 상한 항상 명시 | 확인 권장. 사내 게이트웨이에서 조용히 잘리는 문제는 어디서나 난다 |
| 대기 시간 예산 재시도 | 채용 가치 있음. 횟수 제한보다 lease·라운드 시간 계산에 유리하다 |
| 토큰·비용 기록 | 이 리포의 미측정 항목([backlog](../backlog.md) 3.4). `RequestStats` 구조가 참고가 된다 |
