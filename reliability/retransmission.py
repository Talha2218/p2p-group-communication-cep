"""Adaptive retransmission timeout (Jacobson/Karels algorithm, as in RFC 6298).

    SRTT   <- 7/8 * SRTT + 1/8 * R
    RTTVAR <- 3/4 * RTTVAR + 1/4 * |SRTT - R|
    RTO    =  SRTT + 4 * RTTVAR       (clamped to [min_rto, max_rto])

Karn's rule (only sample packets that were never retransmitted) is applied
by the caller (SRSender) because only it knows whether a packet was resent.
"""

import threading


class RTOEstimator:
    def __init__(self, initial: float = 0.3, minimum: float = 0.1, maximum: float = 3.0) -> None:
        self.minimum = minimum
        self.maximum = maximum
        self.srtt: float | None = None
        self.rttvar: float = 0.0
        self.rto: float = initial
        self._lock = threading.Lock()

    def sample(self, rtt: float) -> None:
        with self._lock:
            if self.srtt is None:            # first measurement
                self.srtt = rtt
                self.rttvar = rtt / 2
            else:
                self.rttvar = 0.75 * self.rttvar + 0.25 * abs(self.srtt - rtt)
                self.srtt = 0.875 * self.srtt + 0.125 * rtt
            self.rto = min(self.maximum, max(self.minimum, self.srtt + 4 * self.rttvar))

    def current(self) -> float:
        return self.rto
