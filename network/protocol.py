"""P2PGCP v1.0 constants: message types, flags and stream identifiers.
These numbers are defined in PROTOCOL.md section 3 and must never change
without bumping the protocol version."""

from enum import IntEnum

MAGIC = 0x5047                 # "PG"
VERSION = 0x10                 # major 1, minor 0
HEADER_LEN = 40
MAX_DATAGRAM = 1200
MAX_PAYLOAD = MAX_DATAGRAM - HEADER_LEN   # 1160
DATA_PER_PACKET = 1024
CHUNK_SIZE = 262144


class MsgType(IntEnum):
    DISCOVER = 0x01
    DISCOVER_REPLY = 0x02
    JOIN = 0x03
    JOIN_ACK = 0x04
    PEER_LIST = 0x05
    HEARTBEAT = 0x06
    LEAVE = 0x07
    PING = 0x08
    PONG = 0x09
    CHAT = 0x10
    PRIVATE_CHAT = 0x11
    ACK = 0x12
    NACK = 0x13
    FILE_ANNOUNCE = 0x20
    FILE_LIST_REQUEST = 0x21
    FILE_LIST_RESPONSE = 0x22
    METADATA_REQUEST = 0x23
    METADATA_RESPONSE = 0x24
    CHUNK_OFFER = 0x30
    CHUNK_REQUEST = 0x31
    CHUNK_DATA = 0x32
    CHUNK_ACK = 0x33
    CHUNK_COMPLETE = 0x34
    CHUNK_AVAILABLE = 0x35
    INVENTORY_REQUEST = 0x36
    REPLICATE_REQUEST = 0x40
    REPLICATE_COMPLETE = 0x41
    ERROR = 0x7F


class Flags:
    RELIABLE = 0x01
    MORE_FRAGMENTS = 0x02
    RETRANSMISSION = 0x04
    LAST_PACKET = 0x08
    VALID_MASK = 0x0F


class Stream:
    UNSEQUENCED = 0
    GROUP_CHAT = 1
    PRIVATE_CHAT = 2
    CONTROL = 3
    FIRST_TRANSFER = 1024


# Which impairment category each message type belongs to (used by /loss).
def category_of(msg_type: int) -> str:
    if msg_type == MsgType.CHUNK_DATA:
        return "data"
    if msg_type in (MsgType.ACK, MsgType.CHUNK_ACK):
        return "ack"
    if msg_type in (MsgType.CHAT, MsgType.PRIVATE_CHAT):
        return "chat"
    return "control"
