# 8단계 — 메일 발송 Agent API

## 목적

보고서를 사내 메일 Agent로 보낸다. 그리고 실패했을 때 **안 나간 것과 나갔는지 모르는 것을 가른다.**

```bash
python -m src mail describe                                # 누구에게 보내게 돼 있는지
python -m src mail send --subject "연결 테스트" --dry-run    # 나갈 요청만
python -m src mail send --subject "연결 테스트"              # 실제 발송
python -m src mail send --subject "mx/gumi" --file output/report.html
```

> 처음에는 수신자·제목·본문을 한 텍스트 필드에 담는 API였고, 그래서 이 단계의 중심이 "본문이 수신자를 바꿀 수 없게"였다.
> 12-24에 A2A로 바꾸면서(메일 ③) 칸이 나뉘었고, 필드 머리글 무력화(`| ` 인용, `neutralized_lines`)와 응답의 `warnings`를 걷어 냈다.
> 바꾼 기록은 [review-12a-4.md](review-12a-4.md)의 "메일 발송 — 사내 Agent API를 A2A로 교체"에 있다.

---

## 이 API의 모양 — A2A 1.0

```
POST {api_base}/{agent_id}
A2A-Version: 1.0
x-generative-ai-client: <client_key>
x-openapi-token: Bearer <pass_key>
x-generative-ai-user-email: <user_email>

{"jsonrpc": "2.0", "id": 1, "method": "SendStreamingMessage",
 "params": {"message": {"contextId": "<새 uuid>", "messageId": "<새 uuid>", "role": "ROLE_USER",
                        "parts": [{"text": "{\"to\": \"a@x;b@x\", \"subject\": \"...\", \"body\": \"<HTML>\"}"}]}}}
```

답은 SSE다. `data:` 한 줄이 JSON-RPC 응답 하나이고, 사내에서 본 차례는 이렇다:

| 차례 | 자리 | 뜻 |
|---|---|---|
| 1 | `result.task.status.state` = `TASK_STATE_SUBMITTED` | 접수 |
| 2 | `result.statusUpdate.status.state` = `TASK_STATE_WORKING` | 하는 중 |
| 3 | `result.artifactUpdate.artifact.parts[].text` | 답(성공할 때) |
| 4 | `result.statusUpdate.status.state` = `TASK_STATE_COMPLETED` / `TASK_STATE_FAILED` | 끝 |

끝까지 읽은 요청은 모두 최종 상태로 끝났지만 **보장하는 문서는 없다.** 그래서 최종 상태를 못 본 것은 전부 실패로 센다.

### ⚠ 키 이름은 LLM 설정과 같고 자리는 반대다

| | client 헤더 | token 헤더 |
|---|---|---|
| LLM(7단계) | `pass_key` | `client_key` |
| 메일 | `client_key` | `pass_key`(앞에 `Bearer `) |

`.env`에서 값을 서로 바꿔 넣으면 401이다. `pass_key`에 `Bearer `가 이미 붙어 있으면 다시 안 붙인다.

### text는 반드시 직렬화한다

상대가 `text`를 **JS로 평가한다.** 문자열을 이어 붙여 만들면 본문의 따옴표 하나가 식을 깨거나 바꾼다. `json.dumps`로 만들고
ASCII로 이스케이프한다 — U+2028 같은 글자를 줄바꿈으로 읽는 JS가 있다.

### 수신자는 공백 없는 세미콜론

쉼표로 이으면 **완료라고 답하면서 아무도 못 받는다**(사내 확인). 그래서 config도 구분자가 든 항목을 거부한다 — 여러 명은 리스트의
별도 항목으로 적는다.

### 본문은 HTML

`<`로 시작하면 그대로, 아니면 escape한 뒤 줄바꿈을 `<br>`로 바꾼다. 평문을 그대로 주면 줄이 전부 붙고 `<`부터 사라진다. 한도
(`max_body_chars`, 기본 30만 자)를 넘으면 표 행 끝에서 자르고 보이는 안내를 붙인다. 표가 없으면 글자 자리에서 자르되 태그나
엔티티 중간이면 그 앞에서 자른다.

---

## 결과를 어떻게 읽는가

**마지막 상태가 `TASK_STATE_COMPLETED`일 때만 `sent`다.** 나머지는 전부 사유를 담은 `error`다.

상대에 중복 제거가 없다. 같은 `messageId`로 다시 보내도 두 통이 가고, 응답을 하나도 못 받고 끊긴 메일이 실제로 도착한 적도 있다.
그래서 **자동 재시도는 없고**, "다시 보내도 되는가"를 `MailResult.maybe_sent`(bool)로 가른다. 참이면 사유 끝에 "메일이 나갔을 수 있다.
받은 편지함 확인"이 붙는다 — 사람과, 결과를 값으로 못 받는 쪽(`mail send`를 하위 프로세스로 띄우는 API)이 읽는다.

| `maybe_sent` | 언제 | 할 일 |
|---|---|---|
| 참 | 요청을 보낸 뒤의 시간 초과·끊김(응답 전 포함), HTTP 5xx, 200이 아닌 2xx, 최종 상태 없이 끝남, 접수 뒤의 JSON-RPC 오류 | 받은 편지함부터 본다 |
| 거짓 | 연결 실패(DNS·TCP·TLS·프록시), HTTP 3xx·4xx, `TASK_STATE_FAILED`·`TASK_STATE_REJECTED`, 접수 전의 JSON-RPC 오류 | 원인을 고치고 다시 보낸다 |

- 기준은 **요청 본문을 소켓에 쓰기 시작했는가**다. 예외의 종류로 가르면 프록시·TLS에서 멈춘 시간 초과를 "나갔을 수 있다"로 읽는다.
- `TASK_STATE_CANCELED`·`TASK_STATE_INPUT_REQUIRED`·`TASK_STATE_AUTH_REQUIRED`로 끝나면 붙인다 — 도구를 부른 뒤일 수 있다.
- 완료를 본 뒤에 끊긴 것은 `sent`다.
- 429면 응답의 `nextAccessTime`을 UTC로 `error`에 담는다. 기다렸다 다시 보내지 않는다.
- `timeout_s`(기본 60초)는 접속부터 마지막 조각까지의 **전체** 상한이다. 첫 응답이 15초 걸린 적이 있다.
- `report run`·`mail send`는 실패 사유를 stderr에도 찍는다. 스케줄의 실패 알림은 재발송을 안내하면서 stderr 끝만 싣는다 — 거기에
  "나갔을 수 있다"가 없으면 읽은 사람이 두 통을 보내게 된다.

### 발송 장부 — 두 통이 안 가게

`output/sent/<시나리오>-<기준일>.json`. 보내기 직전에 잡고(파일이 없을 때만 만들어진다 — 여럿이 와도 하나만 성공한다) 결과대로 적는다.
`report run`·`schedule`·`/report/resend`가 같은 함수(`src/report/ledger.py`의 `claim`·`settle`)를 쓴다.

| `state` | 뜻 | 할 일 |
|---|---|---|
| `claimed` | 보내는 중 | 기다린다. 15분이 지났으면 보내다 죽은 것 — 스케줄러가 `notify_to`에 알리고 `unknown`으로 바꾼다 |
| `sent` | 나갔다 | 없다. `state`가 없는 옛 장부도 이것이다 |
| `unknown` | 나갔는지 모른다 | 받은 편지함부터 본다. 안 왔으면 `force=true`(CLI는 `--force`) |
| 장부가 없다 | 안 보냈거나, 확실히 안 나갔다 | 그냥 다시 돌린다 |

- 장부가 있으면 상태가 무엇이든 안 보낸다. CLI는 종료 코드 4, API는 409이고 둘 다 상태를 말한다.
- 장부를 **못 쓰면 안 보낸다**(종료 코드 1). 기록 없이 나간 메일은 다음 실행이 또 보낸다.
- `--force`로 보냈는데 확실히 안 나갔으면 원래 장부로 되돌린다.
- 읽은 법인이 없거나 못 읽은 법인이 절반 이상이면 보내는 실행은 **파일도 메일도 내지 않고** 1로 끝난다. 설정으로 뺀 법인은 안 센다.
  dry-run·no-mail·`mail.enabled=false`는 전처럼 파일을 만든다.

`MailResult.response`에 작업 번호·마지막 상태·답의 글을 남긴다. **완료가 도착을 뜻하지는 않으므로**, 못 받았다는 말이 나오면 여기서부터
찾는다.

---

## 그 밖의 방어

### 수신자는 config에서만 온다

```python
class MailPort(ABC):
    @abstractmethod
    async def send(self, subject: str, body: str) -> MailResult:
        """수신자는 **인자가 아니다** — config가 정한다."""
```

포트가 수신자를 인자로 받지 않으므로 **호출부가 정할 방법이 아예 없다.** LLM이 만든 문자열이 흘러들 자리가 없다. 2단계에서 포트에
쓰기 메서드를 안 만든 것과 같은 발상이다 — 표현할 수 없으면 실수할 수 없다. 제목·본문에 `to : …` 줄이 있어도 JSON의 다른 칸이라
수신자가 안 바뀐다.

### 켜 두고 반쯤 채우면 거부한다

```console
$ python -m src boot
[app.json] mail: mail.enabled=true인데 비어 있다 — client_key, pass_key, user_email
```

"보내는 줄 알았는데 안 갔다"는 조용해서 몇 주 뒤 "왜 메일이 안 오지"로 발견된다. 옛 `api_key`가 app.json에 남아 있어도 거부한다.

키에 줄바꿈·앞뒤 공백·전각 문자가 섞여도 기동에서 거부한다. 그대로 두면 첫 발송에서 HTTP 라이브러리가 **키를 통째로 담은** 오류
(`Illegal header value b'…'`)를 낸다.

### 꺼져 있으면 **건너뛴다고 말한다**

```json
{"status": "skipped", "reason": "mail.enabled=false", "recipients": []}
```

조용히 아무것도 안 하면 호출부는 성공으로 읽는다. `sent`/`skipped`/`error` 셋을
구별하는 것이 요점이다.

### TLS와 프록시는 이 커넥션에만

7단계와 같다. `mail.tls`로 방침을 고른다 — `use_system_store`(권장) / `ca_bundle` / `verify: false`(매 발송에 경고).
`mail.trust_env_proxy: false`면 이 커넥션만 env의 프록시를 무시한다. `/net` 진단이 그 값을 같이 말한다.

---

## `--dry-run`이 있는 이유

메일은 **되돌릴 수 없다.** 잘못 보내면 사과 메일이 한 통 더 나갈 뿐이다.

```console
$ python -m src mail send --subject "연결 테스트" --body "가 < 나" --dry-run
{
  "url": "https://.../a2a/agent-abc",
  "headers": { "A2A-Version": "1.0", "x-generative-ai-client": "***", "x-openapi-token": "***",
               "x-generative-ai-user-email": "sender@example.com", ... },
  "body": { ... "parts": [{"text": "{\"to\": \"ops@example.com;lead@example.com\", \"subject\": \"[운영리포트] 연결 테스트\", \"body\": \"가 &lt; 나\"}"}] ... },
  "recipients": ["ops@example.com", "lead@example.com"]
}
```

실제로 나가는 `text`는 한글이 `\uXXXX`로 이스케이프돼 있다. 미리보기는 그것을 **읽을 수 있게 풀어서** 보여 준다. 키는 `***`로 가린다.

---

## 사내에서 확인된 것

| 확인 | 결과 |
|---|---|
| 수신자 여러 명 | ✅ 세미콜론으로 2명까지. 상한은 모른다 |
| 본문 크기 | ✅ 약 15만 자까지 잘림 없이 도착. 상한은 모른다 |
| 본문 렌더링 | ✅ HTML로 그려진다 → **보고서를 HTML로 쓴다** |
| 보낸 사람 | Agent를 만든 사람으로 표시된다(`user_email`) |
| 끊긴 요청 | 응답을 하나도 못 받아도 도착할 수 있다. 같은 `messageId`로 다시 보내면 두 통 |
| 429 | 분 단위로 보이나 횟수는 모른다 |

### HTML이 된다는 것의 무게

평문이었다면 보고서에 표를 쓸 수 없고, 수십 개 지표를 줄글로 늘어놓아야 했다.
HTML이 되면 **표·강조·색**을 쓸 수 있고, 그러면 "커버리지를 숫자보다 먼저"
같은 원칙을 **시각적으로도** 지킬 수 있다 — 읽는 사람이 첫 화면에서 결론을
내리기 때문에 순서와 강조가 곧 방어선이다.

그래서 리포트 렌더러는 **마크다운과 HTML 두 벌**을 같은 데이터에서 만든다.
파일로 남길 때는 마크다운(diff가 읽힌다), 메일로 보낼 때는 HTML.

## 사내에서 확인할 것

```powershell
# 1. .env — MAIL_CLIENT_KEY, MAIL_PASS_KEY, MAIL_USER_EMAIL (+ 필요하면 MAIL_AGENT_ID). 옛 MAIL_AGENT_API_KEY는 지운다
# 2. config/app.json의 mail 블록 — api_key를 지우고 client_key·pass_key·user_email을, api_base는 A2A 주소로.
#    recipients는 **본인 주소로** 먼저
.venv\Scripts\python.exe -m src boot
.venv\Scripts\python.exe -m src mail describe
.venv\Scripts\python.exe -m src mail send --subject "연결 테스트" --dry-run
.venv\Scripts\python.exe -m src mail send --subject "연결 테스트"

# 3. 특수문자 본문까지 실제 Agent로 (메일 2통이 갑니다)
.venv\Scripts\python.exe -m pytest tests/live -m live_mail -v -s
```

**수신자를 먼저 본인 주소로** 두고 확인하시라. 운영 배포 목록은 그다음이다.

live 테스트 두 번째에서 볼 것: 받은 메일의 따옴표·역슬래시·꺾쇠·`${x}`가 글자 그대로인가, 제목이 끝까지 있는가. 다르면 상대가 `text`를
평가하는 방식이 우리가 아는 것과 다르다는 뜻이다.

---

## 테스트

```
tests/config/test_schema_mail.py              반쯤 켬, 구분자가 든 수신자, 헤더에 못 싣는 키
tests/infrastructure/test_mail_agent.py       무엇이 나가는가, **진짜 HTTP로 끊기·멈춤·오류**, 본문 자르기
tests/test_cli_mail.py                        --to, 읽을 수 있는 미리보기, 실패 사유의 stderr
tests/live/test_live_mail.py                  사내에서만 (live_mail 마커)
```

가짜 Agent(`tests/infrastructure/conftest.py`)는 SSE를 청크로 보낸다. 그래야 보내다 끊은 것과 다 보내고 닫은 것이 받는 쪽에서 갈린다.
쉼표로 이은 수신자에게는 실제처럼 완료라고 답하고 아무에게도 안 보낸다.

`live_mail`은 다른 live 마커와 **따로** 뒀다. 여기는 사람의 받은편지함에 흔적이
남는다 — 실수로 도는 테스트가 운영 배포 목록에 메일을 뿌리면 그 테스트는 곧
삭제된다.

→ 다음: [9a단계 — 리포트 기간과 시나리오](step-09a-window.md)
