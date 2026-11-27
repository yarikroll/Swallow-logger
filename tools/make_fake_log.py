import struct
import sys

import numpy as np

AUDIO_FS = 16000
ACCEL_ODR = 800
DURATION = 120.0
COUNTS_PER_G = 1 / 0.061e-3

SWALLOWS = [10.0, 35.0, 60.0, 95.0]
COUGH = 50.0
TURN_START, TURN_END = 76.0, 83.0

FILE_HDR = struct.Struct("<4sHHHBBQ")
PKT_HDR = struct.Struct("<BHQI")
rng = np.random.default_rng(7)


def burst(t, centre, width):
    return np.exp(-(((t - centre) / width) ** 2))


def ramp(t, a, b):
    return np.clip((t - a) / (b - a), 0, 1)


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

items = []
for i in range(0, len(audio), 512):
    block = audio[i:i + 512]
    last = (i + len(block) - 1) / AUDIO_FS
    items.append((last, PKT_HDR.pack(1, block.nbytes, int(last * 1e6), i) + block.tobytes()))
for i in range(0, len(accel), 8):
    block = accel[i:i + 8]
    last = (i + len(block) - 1) / ACCEL_ODR
    items.append((last, PKT_HDR.pack(2, block.nbytes, int(last * 1e6), i) + block.tobytes()))
for s in SWALLOWS:
    items.append((s, PKT_HDR.pack(3, 0, int(s * 1e6), 0)))
items.sort(key=lambda item: item[0])

with open(sys.argv[1], "wb") as f:
    f.write(FILE_HDR.pack(b"SWLG", 1, AUDIO_FS, ACCEL_ODR, 2, 0, 0))
    f.write(PKT_HDR.pack(5, 0, 0, 0))
    for _, blob in items:
        f.write(blob)
    f.write(PKT_HDR.pack(6, 12, int(DURATION * 1e6), 0) + struct.pack("<III", 0, 0, 0))
