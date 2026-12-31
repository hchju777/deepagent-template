# 01. HolmesGPT 개요

> 기준: `bdeec36`. 표기 규칙은 [README](README.md).

## 무엇인가

운영 문제를 LLM이 도구를 반복 호출하며 조사하는 오픈소스 에이전트. Kubernetes와 관측 도구가 중심이고, Robusta의 상용 플랫폼과 함께 쓰도록 만들어졌지만 단독으로도 돈다.

| 항목 | 값 |
|---|---|
| 언어 | Python >=3.10, <3.14 |
| LLM 연결 | LiteLLM 1.103.10 |
| 에이전트 프레임워크 | **없음**. LangChain·LangGraph를 쓰지 않고 `while` 루프를 직접 구현 |
| 서버 | FastAPI, 포트 5050 |
| 기본 모델 | `gpt-4.1` |
| 라이선스·유지보수 | [11](11-project-health.md) |

## 한 문장 비교

- **HolmesGPT**: LLM에게 많은 도구를 주고 스스로 멈출 때까지 맡긴다. 구조는 단순하고 품질은 모델과 프롬프트에 달려 있다.
- **이 리포**: 코드가 조사 단계·상한·증거 규칙을 쥐고, LLM은 그 안에서 가설과 판정만 정한다.

## 사용 방식 다섯 가지

| 방식 | 용도 | 문서 |
|---|---|---|
| CLI `holmes ask` | 사람이 터미널에서 질문 | [09](09-operator-and-deployment.md) |
| HTTP `/api/chat` | 다른 서비스나 화면에 붙임 | [07](07-http-api.md) |
| 대화 워커 | Robusta 포털의 백엔드 | [08](08-web-portal.md) |
| Operator | CRD로 정기 점검 | [09](09-operator-and-deployment.md) |
| AG-UI 데모 | 프런트엔드가 도구를 실행하는 실험 | [08](08-web-portal.md) |

## 용어

| 용어 | 뜻 | 이 리포의 대응 |
|---|---|---|
| Toolset | 관련 도구 묶음 + 설정 + 전제조건 | 프로브·어댑터 |
| Skill (옛 Runbook) | LLM이 필요할 때 읽는 절차 문서 | 해당 없음 |
| TodoWrite | LLM이 스스로 쓰는 할 일 목록 | `PlanTask`(코드가 상태를 쥔다) |
| Spill | 큰 결과를 파일로 빼고 미리보기만 대화에 남김 | 증거 저장소 |
| Compaction | 대화 이력을 LLM으로 요약 | 라운드별 구조화 State |
| Frontend tool | 브라우저가 실행하는 도구 | 해당 없음 |
| Source / Destination | 알림을 끌어오는 곳 / 결과를 보내는 곳 | patrol finding / 보고서·메일 |
| DAL | Supabase 접근 계층 | `CaseStorePort` |
