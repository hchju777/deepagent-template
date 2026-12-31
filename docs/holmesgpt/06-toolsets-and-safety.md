# 06. Toolset·승인·읽기 전용 강제

> 기준: `bdeec36`. 정적 읽기 결과다. **[추정]** 항목은 실행으로 재현하지 않았다. 표기 규칙은 [README](README.md).

## 1. 결론 먼저

1. **공통 읽기 전용 계층이 없다.** bash는 접두사 목록, HTTP는 메서드 목록, SQL은 정규식, MongoDB·Kafka는 "쓰기 도구를 안 만듦"으로 제각각이고 **MCP에는 아예 없다**. 최종 방어선은 대상 시스템의 계정 권한이다.
2. **도구 이름 기반 승인(`approval_required_tools`)이 여러 toolset에서 조용히 무효로 읽힌다** (§4).
3. **Redis toolset이 없다.** 이 리포의 핵심 대상 하나가 빠진다. MongoDB·Kafka·REST는 있다.

## 2. 구조

| 종류 | 선언 | 예 |
|---|---|---|
| Python 내장 | 클래스 | prometheus, kafka, datadog, elasticsearch |
| YAML | `command`/`script` + Jinja | kubernetes, helm, argocd |
| 타입 지정 config | `type: http / database / mongodb` | 사내 REST, MySQL, MongoDB |
| MCP | `mcp_servers` | GitHub, AWS, Splunk |

- 상태는 enabled / disabled / failed. 태그는 core / cluster / cli.
- 도구 결과 상태는 `success`, `error`, `no_data`, `approval_required`, `frontend_pause`. **`no_data`를 오류와 구분**하는 점이 좋다.
- 전제조건(정적·환경변수·함수·명령)을 싼 것부터 검사하고 toolset별 스레드로 병렬 실행한다. 공유 마감은 기본 20초.
- **설정이 틀린 toolset은 전체를 죽이지 않고 FAILED 자리표시자로 남는다.** LLM 프롬프트에도 오류가 실려 사용자에게 안내된다.
- 이름이 겹치면 MCP 도구는 `{toolset}__{tool}`이 되고, 나머지는 경고 후 마지막 것이 이긴다.
- 설정 병합에서 빈 값(`[]`, `{}`, `""`)은 무시된다. **빈 목록으로 기존 목록을 지울 수 없다.** 이 리포의 "null 삭제 버그"와 같은 계열의 함정이다.
- 한 종류를 여러 대 연결하면 `instance` 파라미터가 붙고, 인증 필드는 묶음 단위로만 상속해 자격 증명이 섞이지 않는다.

## 3. 읽기 전용 강제

| 대상 | 방식 | 한계 |
|---|---|---|
| kubectl | 조회 명령만 정의 + RBAC(get/list/watch) | bash 기본 허용에 `kubectl get`이 통째로 있다. secret 조회는 RBAC이 막아야 한다 |
| bash | tree-sitter로 파싱 → 차단 → deny → allow → 위험 인자 검사 → 승인 | 기본 deny 목록이 비어 있다. 환경변수를 상속해 `echo $…`로 키가 노출될 수 있다 **[추정]** |
| HTTP | 호스트·경로·메서드 허용 목록, 기본 GET | POST를 열면 **body 제약이 없다**. 경로를 정규화하지 않고 매칭한다(`http_toolset.py:559`) |
| SQL | 시작 키워드 + 쓰기 키워드 정규식 (`database.py:92`, `:595`) | `SELECT` 안의 부작용 함수를 못 막는다 **[추정]**. 읽기 전용 트랜잭션 설정 실패를 삼킨다 |
| MongoDB | 쓰기 도구 없음, `$out`·`$merge` 차단 | `$where` 미차단. `aggregate`는 전부 메모리에 올린 뒤 자른다. `maxTimeMS` 없음 |
| Kafka | 쓰기 도구 없음 | `subscribe`로 소비해 임시 그룹이 생긴다. 메시지 기본 10, 최대 1000 |
| Datadog | 경로 정규식 등재 목록. 검색용 POST만 허용 (`toolset_datadog_general.py:185`) | **이 리포의 등재제에 가장 가깝다** |
| MCP | `allowed_tools` 이름 패턴뿐 | 비우면 전부 허용. `readOnlyHint`를 읽지 않는다 |

HTTP 경로 문제: `/api/../admin/x`는 `/api/*`에 맞는다고 판정되지만 HTTP 클라이언트가 `/admin/x`로 보낸다.
별도 스크립트에서 `requests` 2.34.2로 확인했고 Holmes 전체를 실행한 재현은 아니다. **이 리포가 LLM이 준 경로를 받게 된다면 정규화 후 매칭**해야 한다.
현재는 등재 이름만 받으므로 해당이 없다.

## 4. 승인 게이트 — 배울 점과 결함

**좋은 점**: 인자 해시에 묶인 서명 토큰([03](03-agent-loop.md)), 승인 경로가 없으면 "실행도 대기도 안 됐다"고 알림, 승인된 bash 접두사의 클러스터별 격리.

**결함 ① 속성이 없으면 통과한다** (`holmes/core/tools.py:493`)

```python
toolset = getattr(self, "toolset", None)
if not toolset:
    return None          # 승인 불필요로 처리
```

도구가 부모를 `_toolset`에만 저장하면 검사가 건너뛰어진다. 소스에서 `_toolset`만 쓰고 `toolset` 속성을 노출하지 않는 파일:
HTTP, SQL, MongoDB, New Relic, Grafana 대시보드, Tempo, VictoriaLogs, Coralogix, ServiceNow, 파드 로그 공통, OpenSearch query assist. YAML 도구도 부모 참조가 없다.
Loki·Kafka·Prometheus·Datadog·Elasticsearch·MCP·bash는 속성이 있어 해당하지 않는다. 다중 인스턴스 래퍼는 자식의 `invoke`에 위임하므로 자식을 따른다.

**결함 ② CLI의 재검사가 이름 규칙을 보지 않는다** (`tool_calling_llm.py:866`, `:1147`)

사용자에게 묻기 직전 "이미 승인됐나"를 다시 확인하는데, 이때 `requires_approval()`만 부르고 이름 패턴은 보지 않는다. OAuth를 쓰지 않는 MCP 도구는 `None`을
돌려주므로 **묻지 않고 승인된 것으로 처리된다**. 쓰기 도구 `run_kubectl_command`의 사람 승인이 이 규칙에 기댄다(`specs/kubernetes-remediation-mcp.md`). 서버 스트리밍 경로는 이 함수를 쓰지 않는다.

> 둘 다 **코드 읽기로 확인했고 실행 재현은 안 했다**. Holmes를 쓰기 도구와 함께 도입하려면 반드시 먼저 재현하라.
> 설계 교훈: 권한 판정은 한 함수에만 두고, 판정 재료가 없으면 **거부**해야 한다.

**그 밖에**

- 승인된 bash 명령은 검증을 **전부** 건너뛴다(`bash_toolset.py:236`).
- 도구 인자 JSON이 깨지면 경고만 남기고 `{}`로 실행한다(`tool_calling_llm.py:1059`). 이 리포에서는 오류로 돌려야 한다.
- `BASH_TOOL_UNSAFE_ALLOW_ALL`은 정의만 있고 읽는 코드가 없다. DeepWiki는 동작하는 것처럼 설명한다.

## 5. YAML 도구

- `{{ 변수 }}`를 파라미터로 자동 추론하고 값에 `shlex.quote`를 적용한다.
- 템플릿이 값을 큰따옴표로 다시 감싸면 `$(…)`가 실행될 수 있다. 작성자의 규율에 기댄다.
- **실행 타임아웃이 없다**(`tools.py:759`). 메모리만 `ulimit`으로 제한한다.

## 6. MCP

- 전송 4종(sse, streamable-http, stdio, aws). 호출마다 새 세션을 열고 서버별로 직렬화한다.
- OAuth 토큰이 없을 때 정적 `Authorization`을 제거해 **서비스 계정으로 조용히 폴백하지 않는다**. 본받을 설계다.
- 들어온 HTTP 헤더는 세 가지만 빼고 도구 문맥에 들어간다(차단 목록 방식). 허용 목록이 더 안전하다.

## 7. 도구 목록 요약

| 분야 | 내용 |
|---|---|
| 기본 활성(Helm) | kubernetes/core·logs, prometheus/metrics, internet, bash(extended), skills, connectivity_check, robusta |
| 메시징·DB | kafka/admin(10개 도구), rabbitmq, SQL(mysql/postgres/mssql/sqlite/clickhouse/mariadb), mongodb, MongoDB Atlas |
| 관측 | Prometheus, Loki, Tempo, Grafana, Elasticsearch/OpenSearch, Datadog, New Relic, Coralogix, VictoriaLogs |
| 문서·티켓 | Confluence, Notion, ServiceNow, Slab |
| 인프라 | Helm, ArgoCD, Docker, Cilium, Crossplane, KubeVela, AKS, OpenShift, Inspektor Gadget |
| MCP 연동 문서 | GitHub, GitLab, Jenkins, Sentry, Splunk, Zabbix, AWS, Azure, GCP, Atlassian |

**이름은 조회지만 순수 읽기가 아닌 것**: Inspektor Gadget(특권 디버그 파드), `cilium_connectivity_test`(테스트 워크로드), `aks_get_credentials`(kubeconfig 변경). `helm_values`는 값 속 비밀을 드러낼 수 있다 **[추정]**.

`internet` toolset이 Helm 기본값에서 켜져 있다. 사내에서 쓴다면 끄는 것이 안전하다.

## 8. 이 리포와의 대조

| 관점 | HolmesGPT | 이 리포 |
|---|---|---|
| 호출 단위 | 명령·URL·쿼리를 LLM이 작성 | **등재된 항목 이름**과 파라미터 |
| POST | 엔드포인트별 허용, body 자유 | 등재 + body 닫힌 스키마 |
| 결과 불완전 | 문구나 toolset별 표시 | `complete` / `truncated_reason` / `effective_as_of`가 타입에 있음 |
| 증거 | 대화 속 텍스트 | 저장소에 id로 보존 |
| 연동 수 | 수십 종 | Redis, Mongo, Kafka, REST, 코드 리포 |

**가져올 만한 것**: `no_data` 상태 구분, 실패한 연동을 LLM과 사람에게 알리는 방식, 다중 인스턴스의 인증 묶음 상속, 리다이렉트마다 허용 목록 재검사.
**가져오지 말 것**: 범용 bash, 임의 SQL·URL, 이름 기반 fail-open 승인.
