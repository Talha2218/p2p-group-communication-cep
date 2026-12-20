"""Packet serialization tests with known expected byte sequences (PROTOCOL.md 2.1)."""

import struct
import zlib

import pytest

from network.packet import (HEADER_STRUCT, Packet, PacketError, decode, decode_ack_payload, encode,
                            encode_ack_payload)
from network.protocol import HEADER_LEN, MAX_PAYLOAD, MsgType

SENDER = bytes.fromhex("0102030405060708")


def test_header_is_40_bytes():
    assert HEADER_STRUCT.size == HEADER_LEN == 40
    assert MAX_PAYLOAD == 1160


def test_known_answer_heartbeat():
    pkt = Packet(MsgType.HEARTBEAT, SENDER, 0x101, payload=b"{}")
    data = encode(pkt)
    expected_header_without_crc = bytes.fromhex(
        "5047" "10" "06" "00" "28" "0102030405060708" "00000101" "00000000"
        "00000000" "00000000" "00000000" "0002")
    assert data[:36] == expected_header_without_crc
    crc = zlib.crc32(expected_header_without_crc + b"\x00\x00\x00\x00" + b"{}") & 0xFFFFFFFF
    assert data[36:40] == struct.pack("!I", crc)
    assert data[40:] == b"{}"
    assert len(data) == 42


def test_round_trip_all_fields():
    pkt = Packet(MsgType.CHUNK_DATA, SENDER, 0xDEADBEEF, dest_session=77, stream_id=4242, seq=255,
                 ack=9, flags=0x09, payload=bytes(range(256)) * 4)
    back = decode(encode(pkt))
    assert back == pkt


@pytest.mark.parametrize("mutate", [
    lambda d: b"XX" + d[2:],                         # bad magic
    lambda d: d[:2] + b"\x20" + d[3:],               # version 2.0
    lambda d: d[:-1],                                # truncated payload
    lambda d: d[:45] + bytes([d[45] ^ 1]) + d[46:],  # flipped payload bit -> checksum
    lambda d: d[:10],                                # shorter than header
])
def test_malformed_packets_rejected(mutate):
    data = encode(Packet(MsgType.CHAT, SENDER, 1, payload=b'{"m":"hello world"}'))
    with pytest.raises(PacketError):
        decode(mutate(data))


def test_payload_limit_enforced():
    with pytest.raises(PacketError):
        encode(Packet(MsgType.CHAT, SENDER, 1, payload=b"x" * (MAX_PAYLOAD + 1)))
    assert len(encode(Packet(MsgType.CHAT, SENDER, 1, payload=b"x" * MAX_PAYLOAD))) == 1200


def test_ack_payload_round_trip_and_bytes():
    raw = encode_ack_payload(29, [5, 7])
    assert raw == bytes.fromhex("001d" "0002" "00000005" "00000007")
    assert decode_ack_payload(raw) == (29, [5, 7])
    with pytest.raises(PacketError):
        decode_ack_payload(b"\x00")


def test_json_payload_validation():
    with pytest.raises(PacketError):
        Packet(MsgType.CHAT, SENDER, 1, payload=b"[1,2]").json()
    with pytest.raises(PacketError):
        Packet(MsgType.CHAT, SENDER, 1, payload=b"\xff\xfe").json()
    assert Packet(MsgType.CHAT, SENDER, 1, payload='{"m":"é"}'.encode()).json() == {"m": "é"}


def test_message_type_codes_are_unique():
    values = [m.value for m in MsgType]
    assert len(values) == len(set(values))
    assert MsgType.CHUNK_DATA == 0x32 and MsgType.ERROR == 0x7F
