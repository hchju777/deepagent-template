"""예외 → 코드. **진짜 라이브러리의 예외**로 본다 — 이름을 우리가 지어 적으면 표가 맞는지 모른다."""
import asyncio
import json
import socket
import ssl

import aiokafka.errors as ke
import bson.errors as be
import httpx
import pymongo.errors as pe
import pytest
import redis.exceptions as rx

from src.infrastructure.error_code import error_code
from src.infrastructure.fallback import ProxyAlsoFailed
from src.infrastructure.kafka_inspector import OriginUnreachable

BAD_BYTES = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")


@pytest.mark.parametrize("exc,code", [
    # 못 붙었다
    (rx.ConnectionError("Error 111 connecting to h:6379. Connection refused."), "site_unreachable"),
    (rx.TimeoutError("Timeout connecting to server"), "site_unreachable"),
    (pe.ServerSelectionTimeoutError("no servers"), "site_unreachable"),
    (pe.AutoReconnect("connection closed"), "site_unreachable"),
    (ke.KafkaConnectionError("Unable to bootstrap"), "site_unreachable"),
    (OriginUnreachable("부트스트랩"), "site_unreachable"),
    (httpx.ConnectError("refused"), "site_unreachable"),
    (httpx.ConnectTimeout("timed out"), "site_unreachable"),
    (httpx.RemoteProtocolError("Server disconnected without sending a response."), "site_unreachable"),
    (ConnectionRefusedError(111, "Connection refused"), "site_unreachable"),
    (socket.gaierror(-2, "Name or service not known"), "site_unreachable"),
    (ssl.SSLCertVerificationError("bad cert"), "site_unreachable"),
    # 붙었는데 늦다
    (rx.TimeoutError("Timeout reading from h:6379"), "site_timeout"),
    (pe.NetworkTimeout("timed out"), "site_timeout"),
    (pe.ExecutionTimeout("operation exceeded time limit", 50), "site_timeout"),
    (ke.KafkaTimeoutError("late"), "site_timeout"),
    (ke.RequestTimedOutError("late"), "site_timeout"),
    (httpx.ReadTimeout("late"), "site_timeout"),
    (TimeoutError(), "site_timeout"),
    (asyncio.TimeoutError(), "site_timeout"),
    # 대상이 거절했다 — 인증·권한은 redis에서 `ConnectionError`의 하위다
    (rx.AuthenticationError("invalid username-password pair"), "site_refused"),
    (rx.AuthorizationError("no"), "site_refused"),
    (rx.NoPermissionError("NOPERM"), "site_refused"),
    (rx.BusyLoadingError("LOADING"), "site_refused"),
    (rx.ResponseError("WRONGTYPE Operation against a key"), "site_refused"),
    (pe.OperationFailure("Authentication failed.", 18), "site_refused"),
    (pe.NotPrimaryError("not primary"), "site_refused"),
    (ke.TopicAuthorizationFailedError("no"), "site_refused"),
    (ke.AuthenticationFailedError("no"), "site_refused"),
    # 받은 것을 못 풀었다
    (BAD_BYTES, "decode_failed"),
    (json.JSONDecodeError("Expecting value", "x", 0), "decode_failed"),
    (be.InvalidBSON("bad"), "decode_failed"),
    (ke.CorruptRecordException("crc"), "decode_failed"),
    (httpx.DecodingError("bad"), "decode_failed"),
    # 요청이 틀렸다
    (rx.DataError("Invalid input of type"), "bad_request"),
    (be.InvalidDocument("cannot encode"), "bad_request"),
    (pe.InvalidName("collection names cannot be empty"), "bad_request"),
    (ValueError("invalid literal for int()"), "bad_request"),
    (TypeError("filter must be an instance of dict"), "bad_request"),
    (OverflowError("MongoDB can only handle up to 8-byte ints"), "bad_request"),
    # 모른다 — 우리 쪽 연결 풀이 찬 것은 대상의 일이 아니다
    (pe.WaitQueueTimeoutError("pool"), "failed"),
    (rx.MaxConnectionsError("Too many connections"), "failed"),
    (httpx.PoolTimeout("pool"), "failed"),
    (KeyError("x"), "failed"),
    (RuntimeError("x"), "failed"),
], ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else "")
def test_예외_이름과_부모_이름으로_코드가_정해진다(exc, code):
    assert error_code(exc) == code


def test_모르는_하위_예외는_부모의_코드다():
    class Newer(pe.OperationFailure):
        """라이브러리가 다음 버전에서 나눠 낼 하위 예외."""
    assert error_code(Newer("x")) == "site_refused"


def test_둘_다_실패하면_마지막에_부른_프록시의_코드다():
    refused = rx.ConnectionError("Error 111 connecting to h:6379.")
    assert error_code(ProxyAlsoFailed(refused, rx.AuthenticationError("no"))) == "site_refused"
    assert error_code(ProxyAlsoFailed(rx.TimeoutError("Timeout reading from h"), refused)) == "site_unreachable"
