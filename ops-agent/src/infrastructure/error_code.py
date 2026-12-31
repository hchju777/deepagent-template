"""예외 → 오류 코드. **여기 한 곳이다.**

문장(`TimeoutError: Timeout reading from …`)만 있으면 부르는 쪽이 "못 붙음"과 "시간 초과"를 글자로 가려야 하고, 글자는 라이브러리 버전마다 바뀐다.

이름으로 보는 까닭: 클래스를 대려면 redis·pymongo·aiokafka·httpx를 전부 import해야 한다 — 어댑터가 지연 import로 피하는 그것이다. 부모 이름까지 올라가며 보니
라이브러리가 하위 예외를 새로 나눠도 부모의 코드가 된다. 가까운 이름이 이기므로 부모와 다른 것(`AuthenticationError`는 redis에서 `ConnectionError`의 하위다)만
따로 적으면 된다. 모르는 것은 지어내지 않고 `failed`다.
"""
from src.domain.envelope import ErrorCode
from src.infrastructure.fallback import ProxyAlsoFailed

_TABLE: dict[ErrorCode, tuple[str, ...]] = {
    # 못 붙었거나 답을 받기 전에 끊겼다
    "site_unreachable": ("ConnectionError", "OSError",                                          # redis·파이썬(이름 해석·TLS 실패도 OSError의 하위다)
                         "ConnectionFailure",                                                   # pymongo — 서버 못 고름·연결 닫힘
                         "KafkaConnectionError", "KafkaUnavailableError", "NoBrokersAvailable", "NodeNotReadyError", "OriginUnreachable",
                         "ConnectTimeout", "NetworkError", "RemoteProtocolError", "ProxyError"),  # httpx
    "site_timeout": ("TimeoutError", "NetworkTimeout", "ExecutionTimeout", "KafkaTimeoutError", "RequestTimedOutError", "TimeoutException"),
    # 대상이 답했다 — 안 된다고
    "site_refused": ("AuthenticationError", "AuthorizationError", "BusyLoadingError", "ResponseError",   # redis
                     "OperationFailure", "NotPrimaryError",                                     # pymongo
                     "BrokerResponseError", "AuthenticationFailedError", "AuthenticationMethodNotSupported"),
    "decode_failed": ("UnicodeDecodeError", "JSONDecodeError", "InvalidBSON", "DecodingError", "InvalidResponse", "CorruptRecordException",
                      "UnsupportedCodecError"),
    # 같은 요청을 다시 보내도 같다
    "bad_request": ("ValueError", "TypeError", "OverflowError", "DataError", "BSONError", "InvalidName", "InvalidURL", "IllegalArgumentError"),
    # 우리 쪽 연결 풀이 찬 것 — 부모를 따라가면 대상이 못 붙거나 늦은 것이 된다
    "failed": ("WaitQueueTimeoutError", "MaxConnectionsError", "PoolTimeout"),
}
_CODE = {name: code for code, names in _TABLE.items() for name in names}


def error_code(exc: BaseException) -> ErrorCode:
    if isinstance(exc, ProxyAlsoFailed):
        return error_code(exc.proxy)                   # 마지막에 부른 쪽 — 원은 못 붙어서 넘어온 것이다
    code = next((_CODE[cls.__name__] for cls in type(exc).__mro__ if cls.__name__ in _CODE), "failed")
    # redis-py는 접속의 시간 초과도 읽기와 같은 클래스로 낸다. 글로만 갈린다(`redis_reader.connect_failure`와 같은 글자).
    return "site_unreachable" if code == "site_timeout" and "connecting to" in str(exc) else code
