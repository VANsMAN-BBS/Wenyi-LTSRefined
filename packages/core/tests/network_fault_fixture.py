"""Local TCP fault proxy for deterministic provider network fault injection."""

from __future__ import annotations

import socket
import struct
import threading
import time


class LocalTcpFaultProxy:
    """Forward TCP bytes to a local provider with optional latency, drops or reset."""

    def __init__(
        self,
        target_host: str,
        target_port: int,
        *,
        delay_seconds: float = 0.0,
        drop_response: bool = False,
        drop_one_every: int = 0,
        reset_after_response_bytes: int | None = None,
    ) -> None:
        self.target = (target_host, target_port)
        self.delay_seconds = delay_seconds
        self.drop_response = drop_response
        self.drop_one_every = max(0, drop_one_every)
        self.reset_after_response_bytes = reset_after_response_bytes
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(32)
        self.listener.settimeout(0.2)
        self.thread = threading.Thread(target=self._accept_loop, daemon=True)
        self.thread.start()

    @property
    def port(self) -> int:
        return int(self.listener.getsockname()[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def _remember(self, *sockets_: socket.socket) -> None:
        with self._lock:
            self._sockets.extend(sockets_)

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                upstream = socket.create_connection(self.target, timeout=2)
            except OSError:
                client.close()
                continue
            self._remember(client, upstream)
            worker = threading.Thread(target=self._relay, args=(client, upstream), daemon=True)
            with self._lock:
                self._threads.append(worker)
            worker.start()

    def _relay(self, client: socket.socket, upstream: socket.socket) -> None:
        sent_to_client = 0
        seen_from_upstream = 0

        def close_both(*, reset: bool = False) -> None:
            if reset:
                for sock in (client, upstream):
                    try:
                        sock.setsockopt(
                            socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0)
                        )
                    except OSError:
                        pass
            for sock in (client, upstream):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass

        def client_to_upstream() -> None:
            while not self._stop.is_set():
                try:
                    chunk = client.recv(65536)
                except (socket.timeout, OSError):
                    if self._stop.is_set():
                        return
                    continue
                if not chunk:
                    return
                try:
                    upstream.sendall(chunk)
                except OSError:
                    return

        def upstream_to_client() -> None:
            nonlocal sent_to_client, seen_from_upstream
            while not self._stop.is_set():
                try:
                    chunk = upstream.recv(65536)
                except (socket.timeout, OSError):
                    if self._stop.is_set():
                        return
                    continue
                if not chunk:
                    if self.drop_response:
                        # Keep the client socket open without forwarding response bytes;
                        # the client must hit its own read/head timeout, not a synthetic EOF.
                        while not self._stop.is_set():
                            time.sleep(0.02)
                        return
                    close_both()
                    return
                if self.drop_response:
                    continue
                if self.drop_one_every:
                    kept = bytearray()
                    for byte in chunk:
                        seen_from_upstream += 1
                        if seen_from_upstream % self.drop_one_every != 0:
                            kept.append(byte)
                    chunk = bytes(kept)
                    if not chunk:
                        continue
                if self.delay_seconds:
                    time.sleep(self.delay_seconds)
                limit = self.reset_after_response_bytes
                if limit is not None and sent_to_client + len(chunk) >= limit:
                    remaining = max(0, limit - sent_to_client)
                    if remaining:
                        try:
                            client.sendall(chunk[:remaining])
                        except OSError:
                            pass
                    time.sleep(0.02)
                    close_both(reset=True)
                    return
                try:
                    client.sendall(chunk)
                except OSError:
                    return
                sent_to_client += len(chunk)

        first = threading.Thread(target=client_to_upstream, daemon=True)
        first.start()
        upstream_to_client()
        close_both()

    def close(self) -> None:
        self._stop.set()
        try:
            self.listener.close()
        except OSError:
            pass
        with self._lock:
            sockets = list(self._sockets)
            threads = list(self._threads)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self.thread.join(timeout=1)
        for thread in threads:
            thread.join(timeout=0.2)

    def __enter__(self) -> LocalTcpFaultProxy:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
