"""The single UDP socket of a peer.

* One receiver thread reads datagrams, validates them (packet.decode) and
  passes valid packets to the node's dispatcher.
* send() encodes a packet, applies optional impairment, and calls sendto().
  sendto() on a UDP socket is thread-safe, so any thread may send.
* Delayed packets (impairment delay / reorder) are released by a small
  timer thread that sleeps on a condition variable (no busy waiting).
"""

import heapq
import itertools
import socket
import sys
import threading
import time

from network.impairment import Impairment
from network.packet import Packet, PacketError, decode, encode
from network.protocol import MsgType, category_of


class UDPTransport:
    def __init__(self, bind_ip: str, port: int, stats, logger, seed=None) -> None:
        self.stats = stats
        self.log = logger
        self.impairment = Impairment(stats, seed)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for option in (socket.SO_RCVBUF, socket.SO_SNDBUF):
            try:
                self.sock.setsockopt(socket.SOL_SOCKET, option, 4 * 1024 * 1024)
            except OSError:
                pass
        if sys.platform == "win32":
            # Windows reports ICMP "port unreachable" from an earlier sendto()
            # as an error on the next recvfrom(). Turn that behaviour off,
            # otherwise one crashed peer would break our receive loop.
            try:
                self.sock.ioctl(socket.SIO_UDP_CONNRESET, False)
            except (AttributeError, OSError):
                pass
        self.sock.bind((bind_ip, port))
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]
        self._handler = None
        self._running = False
        self._threads: list[threading.Thread] = []
        self._delayed: list = []
        self._delay_cv = threading.Condition()
        self._counter = itertools.count()

    # ---- lifecycle ---------------------------------------------------------
    def start(self, handler) -> None:
        self._handler = handler
        self._running = True
        for target, name in ((self._receive_loop, "udp-recv"), (self._delay_loop, "udp-delay")):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._running = False
        with self._delay_cv:
            self._delay_cv.notify_all()
        for thread in self._threads:
            thread.join(timeout=1.5)
        try:
            self.sock.close()
        except OSError:
            pass

    # ---- sending -----------------------------------------------------------
    def send(self, pkt: Packet, addr: tuple[str, int]) -> None:
        try:
            data = encode(pkt)
        except PacketError as exc:
            self.log.error("encode failed: %s", exc)
            return
        self.stats.inc("packets_sent")
        self.stats.inc("bytes_sent", len(data))
        if pkt.msg_type == MsgType.CHUNK_DATA:
            self.stats.inc("data_packets_sent")
        elif pkt.msg_type in (MsgType.ACK, MsgType.CHUNK_ACK):
            self.stats.inc("acks_sent")
        for delay, datagram in self.impairment.process(data, category_of(pkt.msg_type)):
            if delay <= 0:
                self._raw_send(datagram, addr)
            else:
                with self._delay_cv:
                    heapq.heappush(self._delayed, (time.perf_counter() + delay, next(self._counter), datagram, addr))
                    self._delay_cv.notify()

    def _raw_send(self, datagram: bytes, addr) -> None:
        try:
            self.sock.sendto(datagram, addr)
        except OSError as exc:
            # e.g. network unreachable, buffer full: treat like a lost packet
            self.stats.inc("send_errors")
            self.log.debug("sendto %s failed: %s", addr, exc)

    def _delay_loop(self) -> None:
        while self._running:
            with self._delay_cv:
                while self._running and not self._delayed:
                    self._delay_cv.wait()
                if not self._running:
                    return
                due, _, datagram, addr = self._delayed[0]
                wait = due - time.perf_counter()
                if wait > 0:
                    self._delay_cv.wait(timeout=wait)
                    continue
                heapq.heappop(self._delayed)
            self._raw_send(datagram, addr)

    # ---- receiving ---------------------------------------------------------
    def _receive_loop(self) -> None:
        while self._running:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError as exc:
                if not self._running:
                    return
                self.log.debug("recvfrom error: %s", exc)
                continue
            self.stats.inc("packets_received")
            self.stats.inc("bytes_received", len(data))
            try:
                pkt = decode(data)
            except PacketError as exc:
                self.stats.inc("malformed")
                self.log.debug("dropped malformed datagram from %s: %s", addr, exc)
                continue
            try:
                self._handler(pkt, addr)
            except Exception:  # a bug in one handler must never kill the receiver
                self.log.exception("handler error for type %s from %s", pkt.msg_type, addr)
