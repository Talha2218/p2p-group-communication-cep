"""Group chat (stream 1) and private chat (stream 2).

Group chat = application-level multicast: the message is sent as a separate
reliable unicast to every ALIVE peer. The reliable channel (Selective Repeat)
guarantees per-sender order and exactly-once delivery; this module only
formats, records and displays messages.
"""

import threading
import time

from chat.history import ChatHistory
from network.packet import PacketError, decode_json, encode_json
from network.protocol import MsgType, Stream

MAX_TEXT_BYTES = 1000


class ChatService:
    def __init__(self, node) -> None:
        self.node = node
        self.history = ChatHistory(node.cfg.chat_history)
        self._lock = threading.Lock()
        self._group_no = 0
        self._private_no = 0

    def _payload(self, text: str, number: int) -> bytes:
        data = text.encode("utf-8")[:MAX_TEXT_BYTES].decode("utf-8", "ignore")
        return encode_json({"m": data, "no": number, "ts": time.time()})

    def send_group(self, text: str) -> int:
        with self._lock:
            self._group_no += 1
            number = self._group_no
        payload = self._payload(text, number)
        recipients = self.node.membership.alive_peers()
        for peer in recipients:
            self.node.channels.send_message(peer.peer_id, Stream.GROUP_CHAT, MsgType.CHAT, payload)
        self.node.stats.inc("chat_sent")
        self.history.add({"kind": "group", "from": self.node.cfg.name, "text": text, "no": number,
                          "time": time.strftime("%H:%M:%S"), "self": True})
        return len(recipients)

    def send_private(self, peer, text: str) -> None:
        with self._lock:
            self._private_no += 1
            number = self._private_no
        self.node.channels.send_message(peer.peer_id, Stream.PRIVATE_CHAT, MsgType.PRIVATE_CHAT,
                                        self._payload(text, number))
        self.node.stats.inc("private_sent")
        self.history.add({"kind": "private", "from": self.node.cfg.name, "to": peer.nick, "text": text,
                          "no": number, "time": time.strftime("%H:%M:%S"), "self": True})

    def on_message(self, peer_id: str, msg_type: int, payload: bytes) -> None:
        from network.packet import Packet  # local import keeps module graph simple
        try:
            data = Packet(msg_type, b"\0" * 8, 0, payload=payload).json()
            text = str(data["m"])
            number = int(data.get("no", 0))
            sent_ts = float(data.get("ts", 0.0))
        except (PacketError, KeyError, TypeError, ValueError):
            self.node.stats.inc("malformed")
            return
        nick = self.node.membership.nick_of(peer_id)
        latency_ms = max(0.0, (time.time() - sent_ts) * 1000) if sent_ts else None
        kind = "private" if msg_type == MsgType.PRIVATE_CHAT else "group"
        self.node.stats.inc("chat_delivered" if kind == "group" else "private_delivered")
        self.history.add({"kind": kind, "from": nick, "text": text, "no": number,
                          "time": time.strftime("%H:%M:%S"), "self": False})
        self.node.emit("chat" if kind == "group" else "private_chat", sender=nick, pid=peer_id,
                       text=text, no=number, latency_ms=round(latency_ms, 3) if latency_ms is not None else None)
