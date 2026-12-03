"""Клиент Centrifugo: realtime-канал сервиса чатов.

Реализована та часть JSON-протокола, которой пользуется фронт: вход по
токену, подписка на канал с довосстановлением пропущенного, ответы на
ping сервера и продление токена. Отдельный пакет ради этого не тянем —
протокол укладывается в `websockets`.

Тестовая интеграция: проверено на локальном сервере с тем же протоколом,
с боевым Centrifugo площадки не сверено.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json as jsonlib
import logging
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from ..common.endpoints import CHAT_WS_URL, WEB_ORIGIN
from ..exceptions import ForbiddenError, UnauthorizedError, WebSocketError
from .http import HttpTransport

__all__ = ["CentrifugoError", "CentrifugoTransport", "Publication", "Resubscribed"]

logger = logging.getLogger("PlayerokAPI.centrifugo")

_REPLY_TIMEOUT = 15.0
#: Запас к интервалу ping сервера, после которого соединение считается мёртвым.
_PING_SLACK = 10.0
_DEFAULT_PING = 25.0
_TOKEN_EXPIRED = 109
#: Коды `unsubscribe` от сервера, после которых подписку надо оформить заново.
_RESUBSCRIBE_FROM = 2500

TokenGetter = Callable[[], Awaitable[str]]
ReplyHandler = Callable[[dict[str, Any]], None]


class CentrifugoError(WebSocketError):
    """Centrifugo ответил ошибкой на команду."""

    def __init__(self, code: int, message: str, *, temporary: bool = False) -> None:
        self.code = code
        self.message = message
        self.temporary = temporary
        super().__init__(f"Centrifugo {code}: {message}")

    @property
    def retryable(self) -> bool:
        """Можно ли повторить: временный сбой либо протухший токен."""
        return self.temporary or self.code < 100 or self.code == _TOKEN_EXPIRED


@dataclass(frozen=True)
class Publication:
    """Одна публикация в канале."""

    channel: str
    data: Any
    offset: int | None = None


@dataclass(frozen=True)
class Resubscribed:
    """Подписка переоформлена после обрыва.

    `recovered=False` значит, что сервер не смог досыпать пропущенное:
    часть событий потеряна, и состояние нужно перечитать по REST.
    """

    channel: str
    recovered: bool


class _Subscription:
    __slots__ = ("channel", "epoch", "offset", "queue", "recoverable")

    def __init__(self, channel: str) -> None:
        self.channel = channel
        self.queue: asyncio.Queue[Any] = asyncio.Queue()
        self.recoverable = False
        self.epoch: str | None = None
        self.offset: int | None = None


class CentrifugoTransport:
    """Подписки Centrifugo на одном соединении с автопереподключением.

    `get_token` вызывается перед каждым подключением и при продлении —
    токен короткоживущий, хранить его незачем.
    """

    def __init__(
        self,
        http: HttpTransport,
        get_token: TokenGetter,
        url: str = CHAT_WS_URL,
        *,
        reconnect: bool = True,
        reconnect_delay: float = 1.0,
        max_reconnect_delay: float = 30.0,
        client_name: str = "js",
    ) -> None:
        self._http = http
        self._get_token = get_token
        self._url = url
        self._reconnect = reconnect
        self._reconnect_delay = reconnect_delay
        self._max_reconnect_delay = max_reconnect_delay
        self._client_name = client_name

        self._conn: ClientConnection | None = None
        #: Соединение, прошедшее вход: только его обрыв запускает переподключение.
        self._established: ClientConnection | None = None
        self._reconnecting = False
        self._reader: asyncio.Task[None] | None = None
        self._subs: dict[str, _Subscription] = {}
        self._pending: dict[int, tuple[asyncio.Future[dict[str, Any]], ReplyHandler | None]] = {}
        self._ids = itertools.count(1)
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()
        self._ping_timeout: float | None = _DEFAULT_PING + _PING_SLACK
        self._send_pong = False
        self._closed = False

    @property
    def url(self) -> str:
        return self._url

    @url.setter
    def url(self, value: str) -> None:
        self._url = value

    @property
    def connected(self) -> bool:
        return self._conn is not None

    # --- публичный интерфейс --------------------------------------------

    async def subscribe(self, channel: str) -> AsyncIterator[Publication | Resubscribed]:
        """Подписаться на канал и отдавать его публикации.

        После обрыва подписка переоформляется сама; об этом сообщает
        элемент `Resubscribed`. Прерывание итерации отписывает от канала.
        """
        if channel in self._subs:
            raise WebSocketError(f"Подписка на {channel} уже открыта")
        sub = _Subscription(channel)
        self._subs[channel] = sub
        try:
            await self._ensure_connected()
            await self._subscribe(sub, resubscribe=False)
            while True:
                item = await sub.queue.get()
                if item is None:
                    return
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            self._subs.pop(channel, None)
            if self._conn is not None:
                with contextlib.suppress(Exception):
                    await self._send({"id": next(self._ids), "unsubscribe": {"channel": channel}})

    async def close(self) -> None:
        self._closed = True
        for sub in list(self._subs.values()):
            sub.queue.put_nowait(None)
        self._subs.clear()
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        await self._drop_connection()

    async def __aenter__(self) -> CentrifugoTransport:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    # --- соединение ------------------------------------------------------

    async def _ensure_connected(self) -> None:
        if self._closed:
            raise WebSocketError("Транспорт Centrifugo уже закрыт")
        async with self._lock:
            if self._conn is None:
                await self._connect()

    async def _connect(self) -> None:
        token = await self._get_token()
        headers = {
            "Origin": WEB_ORIGIN,
            "User-Agent": self._http.client.headers.get("User-Agent", ""),
        }
        try:
            conn = await connect(
                self._url,
                additional_headers=headers,
                # Живость проверяется ping-ами самого Centrifugo.
                ping_interval=None,
                max_size=8 * 1024 * 1024,
            )
        except Exception as exc:
            raise WebSocketError(f"Не удалось подключиться к {self._url}: {exc}") from exc

        self._conn = conn
        self._ping_timeout = _DEFAULT_PING + _PING_SLACK
        self._send_pong = False
        self._reader = asyncio.create_task(self._read_loop(conn), name="playerok-centrifugo-reader")
        try:
            reply = await self._request({"connect": {"token": token, "name": self._client_name}})
        except BaseException:
            await self._drop_connection()
            raise

        self._established = conn
        result = reply.get("connect") or {}
        ping = result.get("ping")
        self._ping_timeout = float(ping) + _PING_SLACK if ping else None
        self._send_pong = bool(result.get("pong"))
        if result.get("expires") and result.get("ttl"):
            self._spawn(
                self._refresh_loop(conn, float(result["ttl"])), "playerok-centrifugo-refresh"
            )
        logger.debug("Centrifugo подключён к %s", self._url)

    async def _refresh_loop(self, conn: ClientConnection, ttl: float) -> None:
        """Продлевать токен, пока живо это соединение."""
        while self._conn is conn:
            await asyncio.sleep(ttl)
            if self._conn is not conn:
                return
            try:
                token = await self._get_token()
                reply = await self._request({"refresh": {"token": token}})
            except Exception as exc:
                # Сервер сам закроет соединение по истечении токена,
                # и переподключение возьмёт свежий.
                logger.debug("Не удалось продлить токен Centrifugo: %s", exc)
                return
            result = reply.get("refresh") or {}
            if not result.get("expires") or not result.get("ttl"):
                return
            ttl = float(result["ttl"])

    async def _subscribe(self, sub: _Subscription, *, resubscribe: bool) -> None:
        body: dict[str, Any] = {"channel": sub.channel}
        if resubscribe and sub.recoverable and sub.epoch is not None:
            body.update(recover=True, epoch=sub.epoch, offset=sub.offset or 0)

        def apply(reply: dict[str, Any]) -> None:
            # Выполняется в читающей задаче: досыпанные публикации должны
            # попасть в очередь раньше тех, что придут следом.
            result = reply.get("subscribe")
            if not isinstance(result, dict):
                return
            sub.recoverable = bool(result.get("recoverable"))
            sub.epoch = result.get("epoch") or None
            for pub in result.get("publications") or []:
                if isinstance(pub, dict):
                    self._publish(sub, pub)
            if isinstance(result.get("offset"), int):
                sub.offset = result["offset"]
            if resubscribe:
                sub.queue.put_nowait(Resubscribed(sub.channel, bool(result.get("recovered"))))

        await self._request({"subscribe": body}, apply)

    def _publish(self, sub: _Subscription, pub: dict[str, Any]) -> None:
        offset = pub.get("offset") if isinstance(pub.get("offset"), int) else None
        if offset is not None:
            sub.offset = offset
        sub.queue.put_nowait(Publication(sub.channel, pub.get("data"), offset))

    async def _request(
        self, command: dict[str, Any], handler: ReplyHandler | None = None
    ) -> dict[str, Any]:
        """Отправить команду и дождаться ответа с тем же `id`."""
        command_id = next(self._ids)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[command_id] = (future, handler)
        try:
            await self._send({"id": command_id, **command})
            return await asyncio.wait_for(future, timeout=_REPLY_TIMEOUT)
        except (TimeoutError, asyncio.TimeoutError) as exc:
            raise WebSocketError("Centrifugo не ответил на команду") from exc
        finally:
            self._pending.pop(command_id, None)

    def _spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> None:
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _send(self, message: dict[str, Any]) -> None:
        conn = self._conn
        if conn is None:
            raise WebSocketError("Нет соединения с Centrifugo")
        try:
            await conn.send(jsonlib.dumps(message))
        except ConnectionClosed as exc:
            raise WebSocketError("Соединение с Centrifugo разорвано") from exc

    async def _drop_connection(self) -> None:
        reader, self._reader = self._reader, None
        conn, self._conn = self._conn, None
        self._established = None
        self._fail_pending(WebSocketError("Соединение с Centrifugo закрыто"))
        if reader is not None and reader is not asyncio.current_task():
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reader
        if conn is not None:
            with contextlib.suppress(Exception):
                await conn.close()

    # --- чтение ----------------------------------------------------------

    async def _read_loop(self, conn: ClientConnection) -> None:
        code: int | None = None
        try:
            while True:
                raw = await asyncio.wait_for(conn.recv(), timeout=self._ping_timeout)
                for message in _loads(raw):
                    self._dispatch(message)
        except asyncio.CancelledError:
            raise
        except (TimeoutError, asyncio.TimeoutError):
            logger.debug("Centrifugo молчит дольше интервала ping")
        except ConnectionClosed as exc:
            code = exc.rcvd.code if exc.rcvd is not None else None
            logger.debug("Соединение Centrifugo закрыто: %s", exc)
        except Exception as exc:
            logger.warning("Сбой чтения Centrifugo: %s", exc)

        if self._closed or self._conn is not conn:
            return
        self._conn = None
        self._reader = None
        self._fail_pending(WebSocketError("Соединение с Centrifugo разорвано"))
        with contextlib.suppress(Exception):
            await conn.close()
        if self._established is not conn:
            # Оборвалось во время входа: об ошибке узнает тот, кто подключался.
            return
        self._established = None
        if self._reconnect and self._subs and _may_reconnect(code):
            if not self._reconnecting:
                self._spawn(self._reconnect_loop(), "playerok-centrifugo-reconnect")
        else:
            self._fail_all(WebSocketError(f"Соединение с Centrifugo разорвано (код {code})"))

    def _dispatch(self, message: dict[str, Any]) -> None:
        if not message:
            # Пустой объект — ping сервера.
            if self._send_pong and self._conn is not None:
                self._spawn(self._pong(), "playerok-centrifugo-pong")
            return

        command_id = message.get("id")
        if isinstance(command_id, int) and command_id:
            pending = self._pending.pop(command_id, None)
            if pending is None:
                return
            future, handler = pending
            if future.done():
                return
            error = message.get("error")
            if isinstance(error, dict):
                future.set_exception(
                    CentrifugoError(
                        int(error.get("code") or 0),
                        str(error.get("message") or "ошибка"),
                        temporary=bool(error.get("temporary")),
                    )
                )
                return
            if handler is not None:
                handler(message)
            future.set_result(message)
            return

        push = message.get("push")
        if not isinstance(push, dict):
            return
        sub = self._subs.get(str(push.get("channel")))
        if sub is None:
            return
        if isinstance(push.get("pub"), dict):
            self._publish(sub, push["pub"])
        elif isinstance(push.get("unsubscribe"), dict):
            code = int(push["unsubscribe"].get("code") or 0)
            if code >= _RESUBSCRIBE_FROM:
                self._spawn(self._resubscribe(sub), "playerok-centrifugo-resubscribe")
            else:
                sub.queue.put_nowait(WebSocketError(f"Сервер отписал от {sub.channel} ({code})"))

    async def _pong(self) -> None:
        with contextlib.suppress(WebSocketError):
            await self._send({})

    async def _resubscribe(self, sub: _Subscription) -> None:
        try:
            await self._subscribe(sub, resubscribe=True)
        except Exception as exc:
            if self._subs.get(sub.channel) is sub and self._conn is not None:
                sub.queue.put_nowait(exc)

    def _fail_pending(self, error: Exception) -> None:
        pending, self._pending = self._pending, {}
        for future, _ in pending.values():
            if not future.done():
                future.set_exception(error)

    def _fail_all(self, error: Exception) -> None:
        for sub in self._subs.values():
            sub.queue.put_nowait(error)

    async def _reconnect_loop(self) -> None:
        self._reconnecting = True
        try:
            delay = self._reconnect_delay
            while not self._closed and self._subs:
                await asyncio.sleep(delay + random.uniform(0, delay / 2))
                try:
                    await self._restore()
                except (UnauthorizedError, ForbiddenError) as exc:
                    # Токен подключения больше не выдают — повторять бесполезно.
                    self._fail_all(exc)
                    return
                except CentrifugoError as exc:
                    if not exc.retryable:
                        self._fail_all(exc)
                        return
                    logger.debug("Переподключение Centrifugo не удалось: %s", exc)
                except Exception as exc:
                    logger.debug("Переподключение Centrifugo не удалось: %s", exc)
                else:
                    logger.info("Подписки Centrifugo восстановлены (%s шт.)", len(self._subs))
                    return
                delay = min(self._max_reconnect_delay, delay * 2)
        finally:
            self._reconnecting = False

    async def _restore(self) -> None:
        async with self._lock:
            # Соединение, на котором переоформление оборвалось, не переиспользуем.
            await self._drop_connection()
            await self._connect()
        for sub in list(self._subs.values()):
            await self._subscribe(sub, resubscribe=True)


def _may_reconnect(code: int | None) -> bool:
    """Коды закрытия 3500-3999 и 4500-4999 означают «не возвращайся»."""
    if code is None:
        return True
    return code < 3500 or code >= 5000 or 4000 <= code < 4500


def _loads(raw: str | bytes) -> list[dict[str, Any]]:
    """Разобрать кадр: сервер может склеить несколько сообщений через перевод строки."""
    text = raw.decode() if isinstance(raw, bytes) else raw
    messages: list[dict[str, Any]] = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            message = jsonlib.loads(line)
        except ValueError as exc:
            raise WebSocketError(f"Некорректный кадр Centrifugo: {line!r}") from exc
        if isinstance(message, dict):
            messages.append(message)
    return messages
