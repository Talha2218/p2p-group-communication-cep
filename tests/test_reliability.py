"""Selective Repeat unit tests: a simulated lossy link between an SRSender
and an SRReceiver (pure logic, deterministic, no sockets)."""

import random

from reliability.retransmission import RTOEstimator
from reliability.selective_repeat import SRReceiver, SRSender


def run_link(n_messages=200, loss=0.0, ack_loss=0.0, dup=0.0, reorder=False, seed=1, window=8):
    rng = random.Random(seed)
    rto = RTOEstimator(initial=0.05, minimum=0.05, maximum=0.5)
    sender = SRSender(rto, window=window, max_retries=100, max_backoff=0.5)
    receiver = SRReceiver(window=window)
    for i in range(n_messages):
        sender.enqueue(1, 0, f"msg{i}".encode())
    delivered, now, retx, dups = [], 0.0, 0, 0
    while not sender.done() and now < 600:
        now += 0.01
        batch = sender.poll(now)
        if reorder:
            rng.shuffle(batch)
        for seq, slot, is_retx in batch:
            retx += is_retx
            copies = 0 if rng.random() < loss else (2 if rng.random() < dup else 1)
            for _ in range(copies):
                got, status = receiver.on_data(seq, slot.msg_type, slot.flags, slot.payload)
                dups += status == "duplicate"
                delivered.extend(p for _s, _t, _f, p in got)
                if rng.random() >= ack_loss:
                    cum, rwnd, sacks = receiver.ack_info()
                    sender.on_ack(cum, sacks, rwnd, now + 0.001)
    return delivered, retx, dups


def expected(n):
    return [f"msg{i}".encode() for i in range(n)]


def test_no_loss_in_order_no_retransmissions():
    delivered, retx, _ = run_link()
    assert delivered == expected(200)
    assert retx == 0


def test_data_loss_recovered_in_order_exactly_once():
    for loss in (0.05, 0.1, 0.2, 0.4):
        delivered, retx, _ = run_link(loss=loss, seed=int(loss * 100))
        assert delivered == expected(200), f"loss={loss}"
        assert retx > 0


def test_ack_loss_creates_no_duplicate_delivery():
    # cumulative ACKs hide light ACK loss, so drop most ACKs to force retransmissions
    delivered, retx, dups = run_link(ack_loss=0.8)
    assert delivered == expected(200)
    assert retx > 0 and dups > 0          # duplicates arrived but were suppressed


def test_duplication_and_reordering():
    delivered, _, dups = run_link(loss=0.1, dup=0.3, reorder=True, seed=7)
    assert delivered == expected(200)
    assert dups > 0


def test_example_from_assignment_3_1_2_2():
    """Network delivers 3,1,2,2 -> application sees 1,2,3 exactly once."""
    receiver = SRReceiver(window=8)
    out = []
    for seq in (2, 0, 1, 1):
        got, _ = receiver.on_data(seq, 0x10, 0, f"m{seq}".encode())
        out.extend(p for *_x, p in got)
    assert out == [b"m0", b"m1", b"m2"]


def test_window_limits_inflight_and_rwnd():
    sender = SRSender(RTOEstimator(), window=4)
    for i in range(10):
        sender.enqueue(1, 0, b"x")
    assert len(sender.poll(0.0)) == 4
    sender.on_ack(0, [], 1, 0.001)               # receiver says only 1 slot free
    assert sender.poll(0.002) == []              # 4 in flight already >= base+1
    sender.on_ack(4, [], 32, 0.003)
    assert len(sender.poll(0.004)) == 4


def test_selective_retransmission_only_missing_packet():
    sender = SRSender(RTOEstimator(initial=0.1, minimum=0.1), window=8, fast_threshold=3)
    for i in range(5):
        sender.enqueue(1, 0, b"x")
    sender.poll(0.0)
    sender.on_ack(1, [2, 3, 4], 8, 0.01)          # packet 1 missing, 3 later SACKed
    resend = sender.poll(0.011)                  # fast retransmit before the timer
    assert [seq for seq, _s, retx in resend] == [1]


def test_retry_exhaustion_marks_failed():
    sender = SRSender(RTOEstimator(initial=0.1, minimum=0.1, maximum=0.1), window=4, max_retries=3,
                      max_backoff=0.1)
    sender.enqueue(1, 0, b"x")
    now = 0.0
    for _ in range(10):
        sender.poll(now)
        now += 1.0
    assert sender.failed


def test_rto_estimator_karn_and_bounds():
    rto = RTOEstimator(initial=0.3, minimum=0.1, maximum=3.0)
    for _ in range(20):
        rto.sample(0.02)
    assert 0.1 <= rto.current() < 0.3
    rto.sample(10.0)
    assert rto.current() <= 3.0
