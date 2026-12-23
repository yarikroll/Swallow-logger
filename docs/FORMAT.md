# SWLG binary format

This document describes the format written by `firmware/swallow_logger.ino` and read by `tools/read_log.py`. All multibyte integers are little-endian. Structures are packed: there is no alignment padding.

The current firmware writes version 2. The reader also supports legacy version 1.

## File header

Every file starts with a fixed 20-byte header (`<4sHHHBBQ` in `read_log.py`):

| Byte offsets | Size | Type | Field | Meaning |
|---:|---:|---|---|---|
| 0–3 | 4 | bytes | `magic` | ASCII `SWLG` |
| 4–5 | 2 | `uint16` | `version` | `2` for files written by the current firmware |
| 6–7 | 2 | `uint16` | `audioFs` | Nominal audio sample rate in samples/second; currently 16000 |
| 8–9 | 2 | `uint16` | `accOdr` | Nominal accelerometer output data rate in samples/second; currently 800 |
| 10 | 1 | `uint8` | `accRangeG` | Configured accelerometer range in g; currently 2 |
| 11 | 1 | `uint8` | `partNo` | File part number, starting at 0 |
| 12–19 | 8 | `uint64` | `epochUsAtT0` | UTC Unix epoch in microseconds at relative time zero; 0 means no absolute start time was available |

`epochUsAtT0` is supplied by the optional DS3231 clock. Packet timestamps remain relative to a monotonic start clock, whether or not an RTC is present. Files created after SD recovery or file rotation keep the same session start time and carry a part number. The firmware rotates a file after it exceeds 3500 × 1024 × 1024 bytes, below the common FAT32 single-file limit.

At the nominal rates and stored widths (4 bytes per audio sample and 6 bytes per 3-axis accelerometer sample), the raw sample payload is about 247.7 MB per hour before packet overhead: roughly 2 GB for eight hours. Actual file size depends on recording duration and packet overhead.

## Version 2 packet layout

Each packet is `17-byte header + payload + 2-byte CRC`. The header uses `<2sBHQI` in `read_log.py` and is 17 bytes:

| Byte offsets relative to packet | Size | Type | Field | Meaning |
|---:|---:|---|---|---|
| 0–1 | 2 | bytes | `sync` | `A5 5A` |
| 2 | 1 | `uint8` | `type` | Packet type, 1–6 |
| 3–4 | 2 | `uint16` | `len` | Payload length in bytes; does not include header or CRC |
| 5–12 | 8 | `uint64` | `tUs` | Monotonic microseconds since recording start |
| 13–16 | 4 | `uint32` | `idx` | First sample index for audio/accelerometer packets; 0 for other packet types |
| 17… | `len` | bytes | `payload` | Type-specific payload |
| 17 + `len`–18 + `len` | 2 | `uint16` | `crc` | CRC-16/CCITT-FALSE, stored little-endian |

The CRC uses initial value `0xFFFF` and polynomial `0x1021`. It covers bytes from packet offset 2 (the `type` byte) through the end of the payload; sync bytes and the CRC itself are excluded. The minimum packet size is 19 bytes.

## Packet types

| Type | Name | Payload size | Payload layout |
|---:|---|---:|---|
| 1 | Audio | Variable; multiple of 4 | Repeated signed little-endian `int32` sample words. The firmware shifts each 32-bit I2S input word right by 8 before storing it. `idx` is the first audio sample index in this packet. |
| 2 | Accelerometer | Variable; multiple of 6 | Repeated `int16` triples `(x, y, z)` in sensor counts, each component little-endian. The firmware polls the sensor FIFO every 10 ms. `idx` is the first accelerometer sample index in this packet. `read_log.py` scales counts to g using `0.061e-3 * accRangeG / 2`. |
| 3 | MARK | 0 bytes | Button marker. Its `tUs` is when the firmware poll/debounce logic registers the press, not a guarantee of physical press-time accuracy. |
| 4 | Battery | 2 bytes | One little-endian `uint16` battery-voltage value in millivolts. The firmware samples approximately every 10 seconds while recording. |
| 5 | START | 0 bytes | Recording-start marker; written with `tUs = 0`. |
| 6 | SUMMARY | 12 bytes | Three little-endian `uint32` counters in order: failed audio packet enqueues, failed accelerometer packet enqueues, and observed accelerometer FIFO overflows. Written when recording stops cleanly. |

Audio and accelerometer indices count samples, not packets. A failed enqueue advances the corresponding sample index, so later packets can reveal gaps. Packet timestamps are assigned at task/loop processing time, not individually to each sample. The file therefore does not promise per-sample timing accuracy or perfect sensor synchronization.

## Legacy version 1

Version 1 has the same 20-byte file header and type payloads, but no sync bytes or CRC. Its packet header is 15 bytes (`<BHQI`):

| Byte offsets relative to packet | Size | Type | Field |
|---:|---:|---|---|
| 0 | 1 | `uint8` | `type` |
| 1–2 | 2 | `uint16` | `len` |
| 3–10 | 8 | `uint64` | `tUs` |
| 11–14 | 4 | `uint32` | `idx` |
| 15… | `len` | bytes | Payload |

Version 1 packets cannot be re-synchronized or checked with a CRC. The current firmware does not write version 1.
