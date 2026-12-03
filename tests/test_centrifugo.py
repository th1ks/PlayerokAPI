"""Транспорт Centrifugo против локального сервера с тем же протоколом."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve

from PlayerokAPI.exceptions import UnauthorizedError, WebSocketError
from PlayerokAPI.transport import (
    CentrifugoError,
    CentrifugoTransport,
    HttpTransport,
    Publication,
    Resubscribed,
)

CHANNEL = "chats:user#u1"
Script = Callable[[ServerConnection, int], Awaitable[None]]


class FakeCentrifugo:
    """Сервер, который на каждое соединение запускает сценарий теста."""

    def __init__(self, script: Script) -> None:
        self._script = script
        self.connections = 0
        self.received: list[dict[str, Any]] = []
        self.url = ""

    async def _handle(self, ws: ServerConnection) -> None:
        self.connections += 1
        await self._script(ws, self.connections)

    async def recv(self, ws: ServerConnection) -> dict[str, Any]:
        message = json.loads(await ws.recv())
        self.received.append(message)
        return message

    async def handshake(
        self, ws: ServerConnection, *, connect: dict[str, Any] | None = None, **subscribe: Any
    ) -> dict[str, Any]:
        """Принять connect и subscribe, вернуть тело команды subscribe."""
        command = await self.recv(ws)
        await ws.send(json.dumps({"id": command["id"], "connect": connect or {"ping": 25}}))
        command = await self.recv(ws)
        await ws.send(json.dumps({"id": command["id"], "subscribe": subscribe}))
        return command["subscribe"]


@pytest.fixture
async def http() -> AsyncIterator[HttpTransport]:
    transport = HttpTransport("tok", retries=0)
    yield transport
    await transport.aclose()


async def _serve(script: Script) -> tuple[FakeCentrifugo, Any]:
    fake = FakeCentrifugo(script)
    server = await serve(fake._handle, "127.0.0.1", 0)
    port = next(iter(server.sockets)).getsockname()[1]
    fake.url = f"ws://127.0.0.1:{port}/connection/websocket"
    return fake, server


def _tokens() -> tuple[Callable[[], Awaitable[str]], list[str]]:
    issued: list[str] = []

    async def get_token() -> str:
        issued.append(f"jwt-{len(issued) + 1}")
        return issued[-1]

    return get_token, issued


def _push(data: dict[str, Any], offset: int) -> str:
    return json.dumps({"push": {"channel": CHANNEL, "pub": {"data": data, "offset": offset}}})


async def _take(stream: AsyncIterator[Any], count: int) -> list[Any]:
    items = []
    async for item in stream:
        items.append(item)
        if len(items) == count:
            break
    return items


async def test_connects_subscribes_and_answers_ping(http: HttpTransport) -> None:
    ponged = asyncio.Event()

    async def script(ws: ServerConnection, _: int) -> None:
        await fake.handshake(ws, connect={"ping": 25, "pong": True}, recoverable=True, epoch="e1")
        await ws.send("{}")
        assert await fake.recv(ws) == {}
        ponged.set()
        # Два сообщения в одном кадре, как их склеивает сервер.
        await ws.send(_push({"n": 1}, 1) + "\n" + _push({"n": 2}, 2))
        await ws.wait_closed()

    fake, server = await _serve(script)
    get_token, issued = _tokens()
    async with server, CentrifugoTransport(http, get_token, fake.url) as transport:
        items = await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 2), 5)
        await asyncio.wait_for(ponged.wait(), 5)

    assert items == [Publication(CHANNEL, {"n": 1}, 1), Publication(CHANNEL, {"n": 2}, 2)]
    assert fake.received[0]["connect"] == {"token": "jwt-1", "name": "js"}
    assert fake.received[1]["subscribe"] == {"channel": CHANNEL}
    assert issued == ["jwt-1"]


async def test_reconnect_recovers_missed_publications(http: HttpTransport) -> None:
    resubscribe: dict[str, Any] = {}

    async def script(ws: ServerConnection, attempt: int) -> None:
        if attempt == 1:
            await fake.handshake(ws, recoverable=True, epoch="e1", offset=4)
            await ws.send(_push({"n": 5}, 5))
            await ws.close(3000, "restart")
            return
        resubscribe.update(
            await fake.handshake(
                ws,
                recoverable=True,
                epoch="e1",
                offset=7,
                recovered=True,
                publications=[{"data": {"n": 6}, "offset": 6}, {"data": {"n": 7}, "offset": 7}],
            )
        )
        await ws.send(_push({"n": 8}, 8))
        await ws.wait_closed()

    fake, server = await _serve(script)
    get_token, issued = _tokens()
    transport = CentrifugoTransport(http, get_token, fake.url, reconnect_delay=0.01)
    async with server, transport:
        items = await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 5), 5)

    assert [item.data["n"] for item in items if isinstance(item, Publication)] == [5, 6, 7, 8]
    # Досыпанные публикации идут до отметки о переподписке, новые — после.
    assert items[3] == Resubscribed(CHANNEL, recovered=True)
    assert resubscribe == {"channel": CHANNEL, "recover": True, "epoch": "e1", "offset": 5}
    assert issued == ["jwt-1", "jwt-2"]


async def test_reports_lost_history_after_reconnect(http: HttpTransport) -> None:
    async def script(ws: ServerConnection, attempt: int) -> None:
        if attempt == 1:
            await fake.handshake(ws, recoverable=True, epoch="e1", offset=1)
            await ws.close(3001, "shutdown")
            return
        await fake.handshake(ws, recoverable=True, epoch="e2", offset=0, recovered=False)
        await ws.wait_closed()

    fake, server = await _serve(script)
    transport = CentrifugoTransport(http, _tokens()[0], fake.url, reconnect_delay=0.01)
    async with server, transport:
        items = await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 1), 5)

    assert items == [Resubscribed(CHANNEL, recovered=False)]


async def test_terminal_close_code_stops_subscription(http: HttpTransport) -> None:
    async def script(ws: ServerConnection, _: int) -> None:
        await fake.handshake(ws)
        await ws.close(3500, "invalid token")

    fake, server = await _serve(script)
    transport = CentrifugoTransport(http, _tokens()[0], fake.url, reconnect_delay=0.01)
    async with server, transport:
        with pytest.raises(WebSocketError, match="3500"):
            await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 1), 5)
    assert fake.connections == 1


async def test_connect_error_is_raised(http: HttpTransport) -> None:
    async def script(ws: ServerConnection, _: int) -> None:
        command = await fake.recv(ws)
        error = {"code": 103, "message": "permission denied"}
        await ws.send(json.dumps({"id": command["id"], "error": error}))
        await ws.wait_closed()

    fake, server = await _serve(script)
    async with server, CentrifugoTransport(http, _tokens()[0], fake.url) as transport:
        with pytest.raises(CentrifugoError) as caught:
            await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 1), 5)
        assert not transport.connected
    assert caught.value.code == 103 and not caught.value.retryable


async def test_expiring_token_is_refreshed(http: HttpTransport) -> None:
    refreshed: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()

    async def script(ws: ServerConnection, _: int) -> None:
        await fake.handshake(ws, connect={"expires": True, "ttl": 0.05})
        command = await fake.recv(ws)
        await ws.send(json.dumps({"id": command["id"], "refresh": {"expires": False}}))
        refreshed.set_result(command["refresh"])
        await ws.wait_closed()

    fake, server = await _serve(script)
    async with server, CentrifugoTransport(http, _tokens()[0], fake.url) as transport:
        stream = transport.subscribe(CHANNEL)
        pump = asyncio.ensure_future(_take(stream, 1))
        assert await asyncio.wait_for(refreshed, 5) == {"token": "jwt-2"}
        pump.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pump


async def test_denied_token_stops_reconnecting(http: HttpTransport) -> None:
    calls = 0

    async def get_token() -> str:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise UnauthorizedError(
                401, "https://api.playerok.com/chat/v1/realtime/connection-token"
            )
        return "jwt-1"

    async def script(ws: ServerConnection, _: int) -> None:
        await fake.handshake(ws)
        await ws.close(3000, "restart")

    fake, server = await _serve(script)
    transport = CentrifugoTransport(http, get_token, fake.url, reconnect_delay=0.01)
    async with server, transport:
        with pytest.raises(UnauthorizedError):
            await asyncio.wait_for(_take(transport.subscribe(CHANNEL), 1), 5)
    assert calls == 2
