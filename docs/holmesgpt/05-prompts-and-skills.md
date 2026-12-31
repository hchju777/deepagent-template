# 05. 프롬프트와 Skill(구 Runbook)

> 기준: `bdeec36`. 표기 규칙은 [README](README.md).

## 1. 프롬프트 조립 (`holmes/core/prompt.py`)

프롬프트는 켜고 끌 수 있는 절(`PromptComponent`)의 조합이다.

| 메시지 | 절 |
|---|---|
| user | `files`, `todowrite_reminder`, `time_skills`(현재 UTC 시각 + skill 목록) |
| system | `intro`, `ask_user`, `todowrite_instructions`, `toolset_instructions`, `permission_errors`, `general_instructions`, `style_guide`, `cluster_name`, `scoped_namespaces`, `conversation_link`, `system_prompt_additions` |

- 우선순위: 환경변수 `ENABLED_PROMPTS` > API의 `behavior_controls` > 기본값.
- **기본이 "빠른 모드"다**: TodoWrite 계획 절이 꺼져 있다. CLI `--extended-planning`이나 `behavior_controls`로 켠다.
- 시스템 프롬프트는 매 턴 새로 만들어 이력의 첫 메시지를 교체한다(`holmes/core/conversations.py`). 버전을 올리면 옛 대화에도 새 지시가 적용된다.
- 바뀌는 것(시각·skill 목록)을 user 쪽에 두어 시스템 프롬프트의 캐시 적중을 지킨다 **[추정: 배치에서 유추]**.

## 2. 조사 방법론은 전부 프롬프트에 있다

`holmes/plugins/prompts/generic_ask.jinja2`와 포함 파일들이 요구하는 것:

- 독립적인 도구 호출은 한 번에 병렬로.
- five whys로 근본 원인까지 내려가되 **확인한 것과 가설을 문장에서 구분**.
- 이름이 비슷한 다른 개체를 찾았으면 요청한 것과 다르다고 밝힐 것.
- 여러 클러스터를 볼 때 데이터 출처를 밝힐 것.
- 로그를 가져왔으면 **기간·줄 수 제한·필터를 답에 적을 것**(`_fetch_logs.jinja2`).
- **영향 범위 보고 형식**: Affected / Checked healthy / Changed for another reason / Not checked로 나누고, 상태 근거는 도구 출력의 원문 토큰을 인용.
- 잘린 메트릭으로 답하지 말고 질의를 좁힐 것(`prometheus_instructions.jinja2:35`).
- 꺼져 있거나 고장 난 toolset 목록과 오류를 프롬프트에 넣고, 필요하면 사용자에게 설정 URL을 안내(`_toolsets_instructions.jinja2`).

> 이 규칙들은 좋다. 그러나 **지켰는지 코드가 확인하지 않는다.** 이 리포에서 채용한다면 프롬프트에 넣는 동시에
> `Verdict` 필드나 `verify` 규칙으로 옮길 수 있는지 먼저 본다. 예: "확인하지 않은 범위"는 구조화 필드로 만들 수 있다.

## 3. Skill 형식과 출처

- `<디렉터리>/SKILL.md` = YAML frontmatter + 마크다운. 읽는 키는 `description`(필수)과 `name`(선택) 둘뿐이다
  (`holmes/plugins/skills/skill_loader.py:125-174`). 문서가 권하는 `last_updated`는 무시된다.
- 버전·소유자·만료·필요 toolset을 선언하는 자리가 없다.

| 출처 | 방법 | OSS 단독으로 가능 |
|---|---|---|
| builtin | 패키지 안 `builtin/` 스캔. **현재 내용이 비어 있다**(`__init__.py`뿐) | 예(0개) |
| custom | `custom_skill_paths`: 파일·ConfigMap·git 저장소 | 예 |
| global | Robusta Supabase | 아니오 |
| personal | 최종 사용자별, Supabase | 아니오 |

- 깨진 파일은 그것만 건너뛰고 문제로 남긴다. **"못 읽음"과 "비어 있음"을 `sources_ok`로 구분**해, 읽기 실패를 삭제로 오인하지 않는다(`:177-199`).

### Git 동기화 (`git_skill_repos.py`)

- 커밋별 worktree를 만들고 `current` 심볼릭 링크를 원자적으로 교체. 실패하면 마지막 정상본을 계속 쓴다. 기본 5분 주기.
- 첫 요청은 동기화를 최대 5초만 기다리고, 넘으면 skill 없이 답한다.
- 토큰은 명령행 인자가 아니라 `GIT_CONFIG_*` 환경변수로 넘긴다. `core.symlinks=false`로 저장소에 심은 링크가 서비스어카운트 토큰을 읽는 길을 막는다.
- 커밋 고정이나 서명 검증 필드는 없다. **저장소 쓰기 권한 = 에이전트에게 지시할 권한** **[추정]**.

## 4. 선택과 실행

1. 요청마다 목록(`이름 | 설명`)을 user 프롬프트에 넣는다.
2. **LLM이 설명을 읽고 고른다.** 임베딩도 규칙도 아니다. 유일한 코드 필터는 alert 이름 범위인데, 그 값을 넘기는 곳은 대화 워커뿐이다.
3. `fetch_skill(id)`로 본문을 가져온다(점진적 공개).
4. 결과에 "이것은 지시이지 실제 결과가 아니다"와 단계별 ✅/❌ 보고 지시를 붙인다(`toolsets/skills/skills_fetcher.py:198-231`).

- 단계 이행을 검증하는 코드는 찾지 못했다. **체크 표시는 모델의 자기 보고**다.
- 목록의 크기 상한이 없어 skill이 늘면 매 요청 비용이 는다 **[추정]**.
- id로 본문을 가져올 때는 계정과 활성 여부만 보고 클러스터 범위는 보지 않는다(`holmes/core/supabase_dal.py:809`). 목록에 없는 skill도 id를 알면 읽힐 수 있다 **[추정: 미실행]**.
- 조사 끝에 LLM이 새 skill을 제안하는 기능이 있다. 평가에 "불필요한 제안"이 실패로 잡힐 만큼 잡음도 있다([10](10-evaluation.md)).

## 5. 이 리포와의 대조

| 관점 | HolmesGPT | 이 리포 |
|---|---|---|
| 조사 절차 지식 | SKILL.md, 사람이 자유롭게 추가 | 토폴로지·배포·pinned OpenAPI. **자유 문서는 미구현**(backlog 3.1) |
| 선택 주체 | LLM | 스펙상 코드가 골라야 한다(규율 6) |
| 과거 사례 | skill 제안(사람이 채택) | `history.py`의 tier 1~4 검색 |
| 신뢰 | 본문이 최우선 지시가 됨 | 지식은 브리핑 재료, 권한은 config |

**절충안**: 문서 frontmatter에 `components`·`concern`·`verdict_types`를 필수로 두고, **코드가 케이스와 맞는 문서를 최대 N개** 고른다.
LLM에게는 고른 문서의 설명만 보이고 본문은 도구로 연다. Holmes의 점진적 공개와 이 리포의 통제 경계를 함께 지킨다.
