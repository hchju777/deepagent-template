# 09. CLI·Operator·배포·폐쇄망

> 기준: `bdeec36`. Helm 렌더와 operator 실행은 하지 않았다. 표기 규칙은 [README](README.md).

## 1. 설치 형태

| 형태 | 내용 |
|---|---|
| CLI | Homebrew, pipx, Poetry, 바이너리, 컨테이너 |
| 서버 | Helm 차트 또는 docker-compose(127.0.0.1에만 바인드) |
| Operator | Helm `operator.enabled: true`, 별도 이미지 |
| Python SDK | `docs/reference/python-sdk.md` |

## 2. CLI

- 명령: `ask`, `investigate {alertmanager, jira, ticket, github, pagerduty, opsgenie}`, `toolset {list, refresh, config}`, `checks run`, `version`.
- `investigate`는 **한 번 끌어와 차례로 처리**한다. 알림을 받는 웹훅은 없다. `--update`면 이슈에 댓글이나 노트를 쓴다.
- 대화형 슬래시 명령: `/config /tools /context /show /last /auto /run /shell /clear /feedback /help /exit`. 토큰 사용량을 보는 `/context`와 도구 원문을 펼치는 `/show`는 웹 화면에도 있으면 좋은 기능이다.
- `checks run`은 PASS가 아닌 결과가 있으면 종료 코드 1이라 CI에 넣을 수 있다.

## 3. Operator — 선언적 헬스체크

kopf 기반 단일 replica. CRD가 바뀌면 Holmes의 `/api/checks/execute`를 부른다.

| CRD | 역할 |
|---|---|
| `HealthCheck` | 1회 점검. 질문(1~5000자), timeout, 알림 대상 |
| `ScheduledHealthCheck` | cron 반복. 자식 `HealthCheck`를 만들고 최근 10건을 남긴다 |
| `TriggeredHealthCheck` | Deployment 롤아웃 감지 → 기본 300초 뒤 점검. 질문에 이전·새 이미지를 끼워 넣는다 |

판정은 LLM이 `{rationale, passed}`로 낸다. 결과는 CRD status(etcd)에 남는다.

### 알려진 결함 (코드로 확인)

| 결함 | 근거 |
|---|---|
| 점검 `timeout`이 저장만 되고 **집행되지 않는다** | `holmes/checks/checks_api.py:115`, `:136` 외 사용처 없음 |
| 숫자 요일 cron이 **하루 밀린다**. `0 9 * * 1`이 화요일에 돈다 | `holmes_operator/scheduler/manager.py:89`가 APScheduler `from_crontab` 사용(0=월요일). 3.11.3으로 계산해 확인 |
| 완료 점검 TTL 정리가 **설정만 있고 동작하지 않는다** | `holmes_operator/config.py:22` 외 사용처 없음 |
| PagerDuty 알림이 문서에 있지만 구현이 없다 | API가 `pending`을 돌려주는데 operator enum은 sent/failed/skipped뿐(`checks_api.py:195`, `models.py:35`) |
| LLM 출력 파싱 실패가 ERROR가 아니라 **FAIL**이 된다 | `holmes/checks/checks.py:179` |
| 실패 알림 중복 제거가 없다 | 이슈 id에 시각이 들어감 |

> **이 리포가 APScheduler를 쓴다면 같은 요일 함정이 있다.** §7에 확인 결과를 적었다.

### 이 리포의 순찰과 비교

| | Holmes operator | 이 리포 patrol |
|---|---|---|
| 판정 | LLM이 통과/실패 | rule 6종(결정론) + 선택적 LLM 판정 |
| 비용 | 점검마다 LLM | 프로브만 |
| 중복 억제 | 거의 없음 | 게이트(개설·첨부·억제) |
| 실패 뒤 | 알림 | 케이스 → 조사 → 보고서 |
| 배포 감지 | **있음** | 없음 |

**배포 직후 점검**은 이 리포에 없는 유용한 발상이다. 배포 이벤트 시점의 전후 값을 비교하는 점검으로 옮길 수 있다.

## 4. Kubernetes 배포

- 자원: 메모리 2048Mi, CPU 100m, replica 1. HPA 선택.
- 이미지에 `USER`가 없고 기본 보안 컨텍스트도 비어 있어 **root로 돈다**. 루트 파일시스템은 읽기 전용이다.
- 기본 ClusterRole은 전부 get/list/watch이고 `secrets`는 없다. `namespaceScopedRBAC: true`로 좁힐 수 있지만 operator에는 적용되지 않는다.
- NetworkPolicy는 **들어오는 쪽만** 제한한다. 나가는 쪽은 따로 막아야 한다.
- `kubernetes-remediation` MCP 추가 기능은 **쓰기**를 한다. 읽기 전용이 요구면 설치하지 않는다.

## 5. 폐쇄망에서 확인할 외부 통신

| 대상 | 언제 | 끄는 법 |
|---|---|---|
| `raw.githubusercontent.com`(LiteLLM 비용표) | 기동 시, 24시간마다 | `LITELLM_LOCAL_MODEL_COST_MAP=True` 또는 미러 URL |
| 같은 호스트(Anthropic beta 헤더) | 기동 시 | `LITELLM_LOCAL_ANTHROPIC_BETA_HEADERS=True` |
| `api.robusta.dev`(버전 확인) | 대화형 CLI | 0.5초 뒤 포기. 전용 스위치는 못 찾음 |
| Robusta 플랫폼 | 자격 증명을 줬을 때만 | 주지 않는다 |
| Sentry | `ENABLE_TELEMETRY` + DSN | 기본 DSN이 비어 있다 |
| 임의 웹사이트 | `internet` toolset | Helm 기본 켜짐 → 끈다 |
| 이미지 저장소 `us-central1-docker.pkg.dev` | 배포 시 | 사내 미러 |

LLM은 사내 OpenAI 호환 엔드포인트로 돌릴 수 있고, 사내 CA는 `CERTIFICATE` 환경변수로 넣는다. **코드상으로는 폐쇄망 운영이 가능해 보이지만 실제로 돌려 보지는 않았다.**

## 6. Supabase가 있어야만 되는 것

대화 워커와 이력, 예약 프롬프트, 클러스터 간 도구 호출, 전역·개인 skill, 사용량 기록, Robusta 호스팅 모델. 큐의 SQL 함수와 마이그레이션이 리포에 없어
**같은 백엔드를 자체 구축하기는 어렵다 [추정]**.

예약 프롬프트는 실행할 때마다 플랫폼에서 추가 시스템 프롬프트를 내려받는다(`holmes/core/scheduled_prompts/executor.py:230`). 외부가 에이전트 지시를 바꿀 수 있는 지점이다.

## 7. 이 리포에도 있는 cron 요일 문제

`src/patrol/scheduler.py:54`도 `CronTrigger.from_crontab`을 쓴다. APScheduler 3.11.4로 다음 실행 시각을 계산했다.

| 설정 | 표준 cron | 실제 |
|---|---|---|
| `0 9 * * 1` | 월 | **화** |
| `0 9 * * 0` | 일 | **월** |
| `0 9 * * 1-5` | 월~금 | **화~토** (0=월 규칙에 따른 해석) |
| `0 9 * * mon` | 월 | 월 |

[config-reference](../config-reference.md)는 이 필드를 "표준 5필드 cron 표현식"이라고 적고 있어 **숫자 요일을 쓰면 하루 밀린다**. 현재 테스트의 cron은 모두 요일이 `*`라 드러나지 않는다.
이 조사에서는 코드를 고치지 않았다. 고칠 때까지는 `mon`, `mon-fri`처럼 이름으로 적으면 된다.
