import argparse
import binascii
import datetime as dt
import struct

import numpy as np

AUDIO_FS = 16000
ACCEL_ODR = 800
DURATION = 120.0
COUNTS_PER_G = 1 / 0.061e-3

SWALLOWS = [10.0, 35.0, 60.0, 95.0]
COUGH = 50.0
TURN_START, TURN_END = 76.0, 83.0

SYNC = b"\xa5\x5a"
FILE_HDR = struct.Struct("<4sHHHBBQ")
PKT_BODY = struct.Struct("<BHQI")
EPOCH_US = int(dt.datetime(2026, 12, 14, 21, 30, tzinfo=dt.timezone.utc).timestamp() * 1e6)


def pack(kind, payload, t_us, idx, v1):
    """v1: header + payload.  v2: sync + header + payload + CRC16 (CCITT-FALSE) of header + payload."""
    body = PKT_BODY.pack(kind, len(payload), t_us, idx) + payload
    if v1:
        return body
    return SYNC + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


def burst(t, centre, width):
    return np.exp(-(((t - centre) / width) ** 2))


def ramp(t, a, b):
    return np.clip((t - a) / (b - a), 0, 1)


def build_signals():
    rng = np.random.default_rng(7)
    t_a = np.arange(int(DURATION * AUDIO_FS)) / AUDIO_FS
    t_x = np.arange(int(DURATION * ACCEL_ODR)) / ACCEL_ODR

    audio = rng.normal(0, 1, t_a.size) * 20000 * (1 + 0.5 * np.sin(2 * np.pi * t_a / 4.5))
    for s in SWALLOWS:
        audio += rng.normal(0, 1, t_a.size) * burst(t_a, s, 0.15) * 90000
    audio += rng.normal(0, 1, t_a.size) * burst(t_a, COUGH, 0.12) * 400000

    base = np.array([0.08, 0.12, 0.99])
    base /= np.linalg.norm(base)
    theta = np.radians(35) * (0.5 - 0.5 * np.cos(np.pi * ramp(t_x, TURN_START, TURN_START + 1.5)))
    theta *= 1 - 0.5 * (1 - np.cos(np.pi * ramp(t_x, TURN_END - 1.5, TURN_END)))
    vec = np.stack([base[0] * np.cos(theta) + base[2] * np.sin(theta),
                    np.full_like(theta, base[1]),
                    -base[0] * np.sin(theta) + base[2] * np.cos(theta)], axis=1)
    accel = vec * COUNTS_PER_G + rng.normal(0, 25, (t_x.size, 3))
    for s in SWALLOWS:
        accel += np.outer(burst(t_x, s, 0.2) * np.sin(2 * np.pi * 90 * t_x), [700, 500, 300])
    accel += np.outer(burst(t_x, COUGH, 0.08) * np.sin(2 * np.pi * 140 * t_x), [1200, 900, 500])
    for c in (TURN_START + 0.8, TURN_END - 0.8):
        accel += rng.normal(0, 1, (t_x.size, 3)) * burst(t_x, c, 0.4)[:, None] * 1500

    audio = np.clip(audio, -8e6, 8e6).astype(np.int32)
    accel = np.clip(accel, -32000, 32000).astype(np.int16)
    return audio, accel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output")
    ap.add_argument("--v1", action="store_true", help="old format, no sync bytes and no CRC")
    ap.add_argument("--drop", action="store_true", help="lose some audio and accelerometer packets")
    ap.add_argument("--corrupt", action="store_true", help="flip bytes and cut off the end of the file")
    args = ap.parse_args()

    audio, accel = build_signals()
    items = []
    n_audio = n_accel = 0
    dropped_audio = dropped_accel = 0
    for i in range(0, len(audio), 512):
        block = audio[i:i + 512]
        if args.drop and 100 <= n_audio < 105:
            dropped_audio += 1
        else:
            last = (i + len(block) - 1) / AUDIO_FS
            items.append((last, pack(1, block.tobytes(), int(last * 1e6), i, args.v1)))
        n_audio += 1
    for i in range(0, len(accel), 8):
        block = accel[i:i + 8]
        if args.drop and 2000 <= n_accel < 2010:
            dropped_accel += 1
        else:
            last = (i + len(block) - 1) / ACCEL_ODR
            items.append((last, pack(2, block.tobytes(), int(last * 1e6), i, args.v1)))
        n_accel += 1
    for s in SWALLOWS:
        items.append((s, pack(3, b"", int(s * 1e6), 0, args.v1)))
    items.sort(key=lambda item: item[0])

    version = 1 if args.v1 else 2
    epoch = 0 if args.v1 else EPOCH_US
    data = bytearray(FILE_HDR.pack(b"SWLG", version, AUDIO_FS, ACCEL_ODR, 2, 0, epoch))
    data += pack(5, b"", 0, 0, args.v1)
    for _, blob in items:
        data += blob
    data += pack(6, struct.pack("<III", dropped_audio, dropped_accel, 0), int(DURATION * 1e6), 0, args.v1)

    if args.corrupt:
        rng = np.random.default_rng(11)
        for pos in rng.integers(FILE_HDR.size + 100, len(data) - 200, 5):
            data[pos] ^= 0xFF
        del data[-5:]

    with open(args.output, "wb") as f:
        f.write(data)
    print(f"wrote {args.output}: format v{version}, {len(data) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
