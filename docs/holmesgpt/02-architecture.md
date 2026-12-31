# 02. 아키텍처

> 기준: `bdeec36`. 표기 규칙은 [README](README.md). 세부는 03~09가 나눠 맡고, 여기는 **전체 구조·수명주기·경계**를 다룬다.

## 1. 전체 구조

```mermaid
flowchart TB
    subgraph entry[진입점]
        CLI[CLI: holmes ask / investigate]
        API[HTTP: /api/chat]
        CONV[대화 워커: Supabase 큐]
        SCHED[예약 프롬프트]
        CHK[헬스체크 API]
    end
    subgraph core[공유 코어]
        CFG[Config: 조립 지점]
        PROMPT[프롬프트 조립]
        LOOP[ToolCallingLLM 루프]
        LLM[LLM 계층: litellm]
        CTX[컨텍스트: spill / 압축]
        EXEC[ToolExecutor]
    end
    subgraph tools[Toolset]
        PY[Python 내장]
        YAML[YAML 명령 템플릿]
        HTTP[HTTP connector]
        MCP[MCP 서버]
        SKILL[fetch_skill]
        FE[프론트엔드 도구]
    end
    entry --> CFG --> LOOP
    PROMPT --> LOOP
    LOOP --> LLM
    LOOP --> CTX
    LOOP --> EXEC --> tools
    CONV <--> SB[(Supabase / Robusta)]
    SCHED <--> SB
    OP[holmes_operator: CRD] --> CHK
```

**설계의 핵심**: 진입점은 여러 개, 루프는 하나, 확장은 모두 toolset이다. 조사 전략은 코드가 아니라 프롬프트와 모델에 있다.

## 2. 코드 규모로 본 무게중심 (Python 줄 수, 직접 셈)

| 영역 | 줄 수 | 의미 |
|---|---|---|
| `holmes/plugins/toolsets` | 28,484 | **제품의 절반이 연동이다** |
| `holmes/core` | 19,675 | 그중 대화 워커 3,726, `supabase_dal.py` 2,147 |
| `holmes/interactive.py` | 2,867 | 터미널 UI |
| `holmes/core/tool_calling_llm.py` | 1,754 | 에이전트 루프 |
| `holmes/core/llm.py` | 1,591 | 모델·한도·공급자 우회 |
| `holmes/checks` | 1,478 | 헬스체크 |
| `holmes/plugins/skills` | 1,386 | git 동기화 포함 |
| `server.py` | 1,061 | HTTP |

이 리포의 `src/`는 전체가 13,705줄이다. HolmesGPT의 가치는 루프가 아니라 **연동 코드와 운영 경험이 쌓인 우회 처리**에 있다.

## 3. 핵심 객체와 소유 관계

| 객체 | 수명 | 역할 |
|---|---|---|
| `Config` (`holmes/config.py`) | 프로세스 | 설정 + **조립 지점**. toolset 관리자, 모델 레지스트리, DAL, 실행기 캐시를 모두 쥔다 |
| `ToolsetManager` (`holmes/core/toolset_manager.py`) | 프로세스 | toolset 적재·병합·활성화·상태 점검 |
| `ToolExecutor` (`holmes/core/tools_utils/tool_executor.py`) | 프로세스(서버는 하나를 캐시) | 이름 → 도구 조회. 요청별 도구는 **복제본**에 추가 |
| `LLMModelRegistry` (`holmes/core/llm.py`) | 프로세스 | 모델 이름 → 파라미터 |
| `SupabaseDal` (`holmes/core/supabase_dal.py`) | 프로세스 | Robusta 플랫폼 연결. 자격 증명이 없으면 `enabled=False`로 전부 조용히 비활성 |
| `ToolCallingLLM` | **요청** | 루프. 대화 상태를 멤버가 아니라 인자(messages)로 받는다 |
| 도구 결과 임시 디렉터리 | 요청 | 큰 결과 저장. 끝나면 삭제 |

- 요청별 변화를 `clone_with_extra_tools()`로 처리해 공유 실행기를 오염시키지 않는다. 배울 만하다.
- 실행기 캐시의 키는 (toolset 태그, 전체 활성화 여부)다. **다른 키로 부르면 통째로 다시 만들어 교체**하므로 모든 서버 호출부가 같은 키를 써야 한다고 주석이 경고한다(`config.py:562`).
- `Config`가 설정 스키마와 서비스 로케이터를 겸한다. 이 리포는 스키마(`src/config/`)와 조립(`factory.py`, `api/assembly.py`)이 나뉘어 있어 더 깨끗하다.

## 4. 진입점별 차이

같은 루프를 쓰지만 활성 도구와 안전 설정이 다르다. **CLI에서 본 동작이 서버에서 같다고 가정하면 안 된다.**

| | CLI `ask` | HTTP `/api/chat` | 대화 워커 |
|---|---|---|---|
| toolset 태그 | CORE + CLI | CORE + CLUSTER | 서버와 같은 실행기 |
| 자동 활성화 | 가능한 toolset을 모두 | 설정에서 켠 것만 | 설정에서 켠 것만 |
| 상태 점검 캐시 | 디스크 | 없음 | 없음 |
| 승인 | 터미널 프롬프트 | 기본 꺼짐 | 이벤트로 요청되면 켜짐 |
| 사용자에게 되묻기 절 | 켜짐 | 꺼짐 | 꺼짐 |
| 대화 저장 | 메모리 | 클라이언트 | Supabase |

`investigate` 하위 명령은 Alertmanager·Jira·티켓·GitHub·PagerDuty·OpsGenie에서 이슈를 가져와 조사하고 되돌려 쓸 수 있다.

## 5. 요청 하나의 일생 (`/api/chat`)

1. 미들웨어가 공유 API 키를 확인한다.
2. 승인 플래그가 꺼져 있으면 승인 필드와 `user_id`를 지운다.
3. skill 목록을 새로 만들고 `behavior_controls`를 해석한다.
4. 허용된 헤더·사용자·대화 id를 `request_context`에 담는다. 도구가 이 값을 LLM 인자보다 신뢰한다.
5. 임시 디렉터리를 연다.
6. 캐시된 실행기로 `ToolCallingLLM`을 만들고 시스템 프롬프트를 교체한 메시지 배열을 만든다.
7. 프론트엔드 도구를 복제 실행기에 넣는다. 이름이 겹치면 400.
8. 루프를 돌리며 SSE로 내보낸다. 바깥을 사용량 기록 → SSE 변환 → 정리 순으로 감싼다.
9. 스트림이 끝나면 임시 디렉터리를 지우고 추적 span을 닫는다.

4번이 중요하다. **신원과 범위를 LLM이 만든 인자에서 받지 않는다**는 원칙이 코드로 있다.

## 6. 프로세스와 동시성

- 전부 **스레드 기반 동기 코드**다. 채팅 하나가 스레드 하나를 쥐고, 도구 실행용으로 회차마다 최대 16 스레드를 더 쓴다.
- 서버 프로세스 하나 안에서 HTTP, 대화 워커, 원격 도구 워커, 예약 프롬프트, toolset 점검, skill 동기화가 함께 돈다. API 부하와 조사가 **자원을 공유**한다.
- 외부 의존(git, Supabase)은 데몬 스레드로 띄워 기동과 liveness를 막지 않는다(`server.py:209-262`).
- 실패해도 기동을 계속한다. toolset 하나가 고장 나면 `FAILED`로 표시하고 LLM에게 알린다. 이 리포의 **기동 거부 철학과 정반대**다.

## 7. 상태는 어디에 있는가

| 상태 | 위치 | 재시작 후 |
|---|---|---|
| 조사 진행 | 메시지 배열(메모리) | 유실 |
| 대화 이력 | 클라이언트 또는 Supabase | 남음 |
| 도구 원문 | 이력 또는 임시 파일 | 임시 파일은 유실 |
| 승인 | 이력 속 서명 토큰 | 서명 키를 고정했을 때만 유효 |
| 판정·증거 | **전용 저장 없음**. 답변 텍스트 | — |

오픈소스 단독 구성에는 **자체 DB가 없다.** 조사 이력·감사·재현이 필요하면 바깥에서 만들어야 한다.

## 8. 오류 처리 원칙

| 층 | 방식 |
|---|---|
| 도구 | 예외를 결과 상태로 흡수 → LLM이 읽고 우회 |
| LLM 용량 오류 | 시간 예산 안에서 재시도, 실패 시 사용량을 실어 raise |
| 루프 | raise → 스트림의 `error` 이벤트 |
| 배경 작업 | 로그 후 계속 |

도구 층은 이 리포의 무raise 규율과 같다. 차이는 그 위다. Holmes는 LLM 실패가 **대화 실패**가 되고, 이 리포는 `degraded` 판정으로 남는다.

## 9. 아키텍처 평가

**강점**: 구조가 단순해 모델이 좋아지면 바로 이득을 본다. 새 데이터 소스 추가가 쉽다. 진입점이 늘어도 루프가 갈라지지 않는다.

**약점(이 리포의 목적에 비추어)**

1. 같은 질문이 같은 경로를 밟는다는 보장이 없다. 재현과 감사가 어렵다.
2. 결론의 근거를 코드가 확인하지 않는다.
3. 긴 조사는 압축된 자기 요약 위에서 이어진다.
4. 조사 도중 죽으면 이어 갈 수 없다.
5. 운영 기능(저장·UI·사용자)이 외부 플랫폼에 있다.

이 리포는 다섯 모두를 반대로 선택했다. 대가는 **연동 폭, 질문의 자유도, 구현 속도**다. 비교는 [12](12-comparison.md).
