"""Binary packet encoding / decoding (PROTOCOL.md section 2).

Header layout (big-endian, 40 bytes):  !HBBBB8sIIIIIHI
  magic, version, type, flags, header_len, sender_id, sender_session,
  dest_session, stream_id, seq, ack, payload_len, checksum
"""

import json
import struct
import zlib
from dataclasses import dataclass

from network.protocol import HEADER_LEN, MAGIC, MAX_PAYLOAD, VERSION, Flags

HEADER_FORMAT = "!HBBBB8sIIIIIHI"
HEADER_STRUCT = struct.Struct(HEADER_FORMAT)
assert HEADER_STRUCT.size == HEADER_LEN == 40
CHECKSUM_OFFSET = 36


class PacketError(ValueError):
    """Raised for any malformed datagram. The receiver simply drops it."""


@dataclass
class Packet:
    msg_type: int
    sender_id: bytes            # 8 bytes
    sender_session: int
    dest_session: int = 0
    stream_id: int = 0
    seq: int = 0
    ack: int = 0
    flags: int = 0
    payload: bytes = b""

    # -- helpers -------------------------------------------------------------
    @property
    def sender_hex(self) -> str:
        return self.sender_id.hex()

    def json(self) -> dict:
        """Decode a JSON control payload (raises PacketError if invalid)."""
        return decode_json(self.payload)


def decode_json(payload: bytes) -> dict:
    """Decode a JSON object payload; raises PacketError when invalid."""
    try:
        value = json.loads(payload.decode("utf-8")) if payload else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PacketError(f"bad JSON payload: {exc}") from exc
    if not isinstance(value, dict):
        raise PacketError("JSON payload must be an object")
    return value


def encode_json(obj: dict) -> bytes:
    """Compact UTF-8 JSON as required by the protocol."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def encode(pkt: Packet) -> bytes:
    """Serialize a Packet to bytes, computing the CRC-32 checksum."""
    if len(pkt.sender_id) != 8:
        raise PacketError("sender_id must be 8 bytes")
    if len(pkt.payload) > MAX_PAYLOAD:
        raise PacketError(f"payload too large ({len(pkt.payload)} > {MAX_PAYLOAD})")
    header = HEADER_STRUCT.pack(
        MAGIC, VERSION, int(pkt.msg_type), pkt.flags & 0xFF, HEADER_LEN,
        pkt.sender_id, pkt.sender_session & 0xFFFFFFFF, pkt.dest_session & 0xFFFFFFFF,
        pkt.stream_id & 0xFFFFFFFF, pkt.seq & 0xFFFFFFFF, pkt.ack & 0xFFFFFFFF,
        len(pkt.payload), 0,
    )
    checksum = zlib.crc32(header + pkt.payload) & 0xFFFFFFFF
    header = header[:CHECKSUM_OFFSET] + struct.pack("!I", checksum)
    return header + pkt.payload


def decode(data: bytes) -> Packet:
    """Parse and validate a datagram. Raises PacketError if anything is wrong."""
    if len(data) < HEADER_LEN:
        raise PacketError("datagram shorter than header")
    (magic, version, msg_type, flags, header_len, sender_id, sender_session,
     dest_session, stream_id, seq, ack, payload_len, checksum) = HEADER_STRUCT.unpack_from(data)
    if magic != MAGIC:
        raise PacketError("bad magic")
    if version >> 4 != VERSION >> 4:
        raise PacketError(f"unsupported version 0x{version:02x}")
    if header_len < HEADER_LEN or header_len > len(data):
        raise PacketError("bad header length")
    if payload_len != len(data) - header_len:
        raise PacketError("payload length mismatch")
    if flags & ~Flags.VALID_MASK:
        raise PacketError("reserved flag bits set")
    zeroed = data[:CHECKSUM_OFFSET] + b"\x00\x00\x00\x00" + data[CHECKSUM_OFFSET + 4:]
    if zlib.crc32(zeroed) & 0xFFFFFFFF != checksum:
        raise PacketError("checksum mismatch")
    return Packet(
        msg_type=msg_type, sender_id=sender_id, sender_session=sender_session,
        dest_session=dest_session, stream_id=stream_id, seq=seq, ack=ack,
        flags=flags, payload=bytes(data[header_len:]),
    )


# ---- ACK payload (PROTOCOL.md 5.3) ------------------------------------------
MAX_SACK = 64


def encode_ack_payload(rwnd: int, sacks: list[int]) -> bytes:
    sacks = sacks[:MAX_SACK]
    return struct.pack(f"!HH{len(sacks)}I", max(0, min(rwnd, 0xFFFF)), len(sacks), *sacks)


def decode_ack_payload(payload: bytes) -> tuple[int, list[int]]:
    if len(payload) < 4:
        raise PacketError("ACK payload too short")
    rwnd, count = struct.unpack_from("!HH", payload)
    if count > MAX_SACK or len(payload) != 4 + 4 * count:
        raise PacketError("bad SACK count")
    sacks = list(struct.unpack_from(f"!{count}I", payload, 4)) if count else []
    return rwnd, sacks
