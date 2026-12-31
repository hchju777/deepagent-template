# HolmesGPT 조사 — 도입 판단용

사내 AI와 담당자가 **원본 소스를 다시 읽지 않고** 도입 여부를 정하도록 만든 문서 묶음이다.

| 기준 | 값 |
|---|---|
| HolmesGPT | `bdeec36`(2026-12-30), `0.51.0-alpha-9` |
| 이 리포 | `f2037a5` |
| DeepWiki | 2026-12-31 수신, 68쪽 |
| 방법 | **정적 소스 읽기**. HolmesGPT를 설치하거나 실행하지 않았다 |

## 30초 요약

1. **무엇인가**: LLM에게 많은 도구를 주고 스스로 멈출 때까지 반복시키는 운영 조사 에이전트. LangChain 없이 `while` 루프 하나다.
2. **권고**: 교체하지 말고 **패턴만 차용**한다. 이 리포가 중시하는 읽기 전용 강제, 증거 검증, 재현성이 HolmesGPT에는 구조로 없다.
3. **가져올 것 상위 3개**: 실제 LLM 품질 평가, 절차 문서(skill), 포털용 조회 API.
4. **웹 포털**: HolmesGPT를 도입해도 화면은 오지 않는다. 운영 UI는 Robusta의 비공개 제품이다. 다만 "UI ↔ DB ↔ 에이전트" 구조는 참고할 가치가 크고, 이 리포는 이미 같은 모양이다.
5. **직접 쓴다면 주의**: 도구 이름 기반 승인이 일부 toolset과 CLI에서 무효로 읽힌다. 도입 전에 재현 시험이 필요하다.

## 읽는 순서

| 목적 | 읽을 것 |
|---|---|
| 결정만 | 이 파일 → [13](13-adoption-decision.md) |
| 비교 근거까지 | + [12](12-comparison.md), [02](02-architecture.md) |
| 웹 포털 설계 | [08](08-web-portal.md) → [07](07-http-api.md) |
| 보안 검토 | [06](06-toolsets-and-safety.md) → [09](09-operator-and-deployment.md) |

## 문서

| 문서 | 답하는 질문 |
|---|---|
| [01 개요](01-overview.md) | 무엇이고, 용어가 우리와 어떻게 대응하나 |
| [02 아키텍처](02-architecture.md) | 전체 구조, 요청의 일생, 상태와 동시성 |
| [03 에이전트 루프](03-agent-loop.md) | 루프가 정확히 어떻게 도나, 승인은 어떻게 하나 |
| [04 컨텍스트와 LLM](04-context-and-llm.md) | 큰 결과·긴 대화·모델을 어떻게 다루나 |
| [05 프롬프트와 Skill](05-prompts-and-skills.md) | 조사 방법을 어떻게 가르치나 |
| [06 Toolset과 안전](06-toolsets-and-safety.md) | 무엇에 연결되고, 읽기 전용이 지켜지나 |
| [07 HTTP API](07-http-api.md) | 외부에서 어떻게 부르나 |
| [08 웹 포털](08-web-portal.md) | 화면은 어떻게 했고 우리는 무엇이 필요한가 |
| [09 CLI·Operator·배포](09-operator-and-deployment.md) | 어떻게 운영하고, 폐쇄망에서 무엇을 막나 |
| [10 평가](10-evaluation.md) | 품질을 어떻게 재나 |
| [11 프로젝트 상태](11-project-health.md) | 오래 의존해도 되나 |
| [12 비교](12-comparison.md) | 이 리포와 무엇이 다르고 누가 나은가 |
| [13 도입 판단](13-adoption-decision.md) | 선택지, 권고, 권고가 뒤집힐 조건 |
| [14 세부와 불일치](14-details-and-mismatches.md) | 환경변수, 작은 동작, 틀린 공식 문서 |
| [15 DeepWiki 대응표](15-deepwiki-map.md) | DeepWiki 각 절이 어디에 있고 무엇이 틀렸나 |

## 표기 규칙

- 표시가 없는 서술은 소스나 공식 문서를 읽고 적었다. `파일:줄`은 기준 커밋의 위치다.
- **[추정]**은 코드 구조에서 유추했고 확인하지 않은 것이다.
- 경로는 따로 적지 않으면 HolmesGPT 리포 기준이다. `src/`로 시작하면 이 리포다.
- 실행으로 확인한 것은 두 가지뿐이고 HolmesGPT 본체를 돌린 것은 아니다: APScheduler의 요일 해석, HTTP 클라이언트의 경로 정규화.

## 조사 중 발견한 이 리포의 결함

`schedule.cron`에 **숫자 요일**을 쓰면 하루 늦게 돈다(`0 9 * * 1` → 화요일). 코드는 고치지 않았다. [09 §7](09-operator-and-deployment.md)
