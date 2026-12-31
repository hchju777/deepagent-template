# 15. DeepWiki 목차 대응표와 정확도 검사

> 대상: `deepwiki.com/HolmesGPT/holmesgpt`. 2026-12-31에 DeepWiki의 공식 MCP 서버로 전체 68쪽을 받았다.
> 아래 "정확도"는 현재 소스 `bdeec36`와 대조한 결과다. 표기 규칙은 [README](README.md).

## 1. 믿을 수 있는가

**구조를 익히는 데는 쓸 만하고, 도입 판단의 근거로는 부족하다.**

- 기준 커밋이나 색인 날짜가 본문에 없다.
- 68쪽이 인용한 파일 경로와 코드 이름을 스크립트로 현재 소스와 대조했다. 대부분 존재하고, 없는 것은 §3에 있다.
  이름이 존재하는지만 본 검사라 **설명이 맞는지는 보장하지 않는다**.
- 장단점, 결함, 보안 한계를 거의 말하지 않는다. 승인 게이트 결함([06 §4](06-toolsets-and-safety.md))도 나오지 않는다.
- 인용 줄 번호는 현재 소스와 어긋난다. 이 문서 묶음의 줄 번호를 쓰라.

## 2. 절별 대응

| DeepWiki | 내용 | 우리 문서 |
|---|---|---|
| 1 Overview | 소개 | [01](01-overview.md) |
| 2 Getting Started (2.1~2.3) | 설치, 첫 실행, 설정 | [09 §1](09-operator-and-deployment.md), [14 §5](14-details-and-mismatches.md) |
| 3 Core Architecture | 전체 구조 | [02](02-architecture.md) |
| 3.1 Agentic Loop | 루프 | [03](03-agent-loop.md) |
| 3.2 Configuration System | `Config` 조립 | [02 §3](02-architecture.md) |
| 3.3 LLM Integration | 모델 등록부 | [04](04-context-and-llm.md) |
| 3.4 Toolset Architecture | 도구 계층 | [06 §2](06-toolsets-and-safety.md) |
| 3.5 Tool Execution Pipeline | 실행 흐름 | [03](03-agent-loop.md), [06](06-toolsets-and-safety.md) |
| 3.6 Approval & Security | 승인 | [03 §4](03-agent-loop.md), [06 §4](06-toolsets-and-safety.md) |
| 3.7 Data Models | 요청·응답·메시지 | [07](07-http-api.md) |
| 3.8 Context Window | spill, 압축 | [04](04-context-and-llm.md) |
| 3.9 Structured Output | `response_format` | [04](04-context-and-llm.md), [07](07-http-api.md) |
| 4.1~4.2 CLI, Interactive | 터미널 | [09 §2](09-operator-and-deployment.md) |
| 4.3~4.4 REST, SSE | HTTP 계약 | [07](07-http-api.md) |
| 4.5 AG-UI | 프런트엔드 데모 | [08 §5](08-web-portal.md) |
| 5.1~5.3 Multi-Phase, Five Whys, Confidence | 조사 절차 | [05](05-prompts-and-skills.md) |
| 5.4 Runbooks | skill | [05](05-prompts-and-skills.md) |
| 5.5 Health Checks | 점검 | [09 §3](09-operator-and-deployment.md) |
| 6.1~6.9 Toolsets | 연동 | [06](06-toolsets-and-safety.md) |
| 7.1~7.2 Prompt, Messages | 프롬프트 | [05](05-prompts-and-skills.md) |
| 7.3 Transformers | 결과 변환 | [04](04-context-and-llm.md) |
| 8.1, 8.4 DAL, Conversation Worker | 저장·큐 | [08 §3](08-web-portal.md), [09 §6](09-operator-and-deployment.md) |
| 8.2 Sources/Destinations | 알림 연동 | [09 §2](09-operator-and-deployment.md) |
| 8.3 Scheduled Prompts | 예약 실행 | [09 §6](09-operator-and-deployment.md) |
| 9.1~9.5 Deployment, RBAC | 배포 | [09 §4~5](09-operator-and-deployment.md) |
| 9.6 Operator | CRD | [09 §3](09-operator-and-deployment.md) |
| 10.1 Structure | 코드 규모 | [02 §2](02-architecture.md) |
| 10.2~10.4 Testing, Mock, Regression | 평가 | [10](10-evaluation.md) |
| 10.5~10.7 CI/CD, Extending, Contributing | 개발 | [11](11-project-health.md), [06](06-toolsets-and-safety.md) |
| 11.1~11.5 Reference | CLI·설정·API·도구·환경변수 | [09](09-operator-and-deployment.md), [07](07-http-api.md), [06 §7](06-toolsets-and-safety.md), [14 §5](14-details-and-mismatches.md) |
| 12 Glossary | 용어 | [01](01-overview.md) |

## 3. 현재 소스와 다른 서술

| DeepWiki | 현재 소스 |
|---|---|
| 4.3에 `/api/investigate`, `/api/stream/investigate`, `/api/issue_chat` | `server.py`에 없다. 처리 함수 이름도 리포 전체에 없다. 11.3은 이 셋을 싣지 않아 위키 안에서도 어긋난다 |
| 5.1 조사 때 `TodoWrite`와 단계 평가가 **필수** | **기본 꺼짐**이다(`holmes/core/prompt.py:32`). 기본은 빠른 모드다. 가장 크게 오해할 부분이다 |
| 8.4 `conversations_worker/worker.py`의 `ConversationWorker` | 파일과 클래스가 없다. `runtime.py`, `registry.py`, `executor.py`, `processor.py`로 나뉘었다 |
| 8.4 동시 실행 한도 하나 | 풀별 한도(`manual`, `auto` 등)로 바뀌었다 |
| 3.6 bash 해석에 `bashlex` | `tree_sitter_bash`를 쓴다 |
| 3.6 `$(…)`는 항상 수동 승인 | 안쪽 명령이 허용 목록에 있으면 통과 |
| 3.6 `BASH_TOOL_UNSAFE_ALLOW_ALL`로 검증 우회 | 정의만 있고 읽는 코드가 없다 |
| 6.2·11.4 `kubectl_run` toolset | 파일이 없다 |
| 3.1·4.4 `AI_MESSAGE`가 토큰 단위 부분 텍스트 | LLM을 `stream=False`로 부른다. 회차 단위 메시지다 |
| 8.1 자원 추천 조회 `get_resource_recommendation` | 없다 |
| 10.3 "Mock System" | DAL 가짜 구현 설명이다. 도구 응답을 흉내 내는 평가가 있다고 읽으면 틀린다 |
| 9.4·10.5 `cli-performance.yaml` | 워크플로와 스크립트가 없다 |
| 9.6 완료 점검 정리와 TTL 설정 | 설정만 있고 동작하지 않는다 |
| 9.5 "short-lived" 승인 JWT | 기본 30일. 3.6은 30일이라고 바르게 적어 서로 어긋난다 |
| 8.2 들어온 알림이 조사를 **자동으로** 시작 | CLI가 한 번 끌어와 처리한다. 수신 웹훅은 없다 |
