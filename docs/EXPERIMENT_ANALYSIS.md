# Interpreting the measured UDP results

These calculations use the existing [CEP report, sections 25–29](REPORT.md) and its rounded measurements. The experiments ran on one computer. The numbers describe that setup and should not be used as Wi-Fi performance guarantees.

## How much does loss cost?

The four-peer experiment transferred 2 MiB with simulated loss on data and acknowledgements. Each row summarizes three trials. The slowdown column divides mean transfer time by the 0% baseline of 0.265 seconds.

| Loss | Mean time | Slowdown | Mean goodput | Data retransmissions |
| ---: | ---: | ---: | ---: | ---: |
| 0% | 0.265 s | 1.00× | 63.3 Mbps | 0 |
| 5% | 0.735 s | 2.77× | 25.2 Mbps | 119 |
| 10% | 2.50 s | 9.43× | 7.4 Mbps | 237 |
| 20% | 7.87 s | 29.70× | 2.16 Mbps | 518 |

All downloads passed the final SHA-256 check. At 20% loss the receiver still obtained the correct bytes, but goodput fell by about 96.6%. Retransmissions consume capacity and waiting for missing packets adds delay. The table does not isolate how much time each mechanism consumed.

To check the units, 2 MiB contains 16,777,216 bits. Dividing by 0.265 seconds gives about 63.3 Mbps. For variable trial times, averaging individual goodputs can produce a different result from dividing the file size by the mean time.

## When does a larger window help?

Increasing the window from 8 to 32 packets raised mean goodput from 7.14 to 28.2 Mbps with 10 ms added delay per packet, a 3.95× gain. On raw localhost the same change moved goodput from 64.8 to 66.8 Mbps, a 1.03× gain. A larger window lets the sender keep more packets in flight while acknowledgements return.

## What would a chat user notice?

During two downloads, median one-way chat latency rose from 1.28 to 1.99 ms. The 95th percentile rose from 2.28 to 40.8 ms, about 17.9×. A median-only comparison would miss the occasional longer waits. For a multi-laptop follow-up, record both percentiles alongside file goodput and keep the window and loss settings fixed.
