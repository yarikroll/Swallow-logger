import argparse
import mmap
import struct
from pathlib import Path

import matplotlib
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, sosfilt_zi

matplotlib.use("Agg")
import matplotlib.pyplot as plt

FILE_HDR = struct.Struct("<4sHHHBBQ")
PKT_HDR = struct.Struct("<BHQI")
AUDIO, ACCEL, MARK, BATTERY, START, SUMMARY = range(1, 7)
G_PER_COUNT = 0.061e-3

ENVELOPE_S = 0.1
ACCEL_BAND = (20.0, 300.0)
AUDIO_BAND = (100.0, 2000.0)
AUDIO_K = 5.0
MERGE_GAP_S = 1.0
MIN_LENGTH_S = 0.2
AUDIO_MARGIN_S = 0.5
TILT_WINDOW_S = 2.0
TILT_LIMIT_DEG = 20.0
CHUNK = 1 << 18


def packets(buf):
    magic, _, audio_fs, accel_odr, accel_range, _, _ = FILE_HDR.unpack_from(buf, 0)
    if magic != b"SWLG":
        raise SystemExit("not a swallow_logger recording")
    info = dict(audio_fs=audio_fs, accel_odr=accel_odr, accel_range_g=accel_range, truncated=False)

    def walk():
        pos = FILE_HDR.size
        while pos + PKT_HDR.size <= len(buf):
            kind, length, t_us, idx = PKT_HDR.unpack_from(buf, pos)
            pos += PKT_HDR.size
            if pos + length > len(buf):
                info["truncated"] = True
                return
            yield kind, t_us, idx, buf[pos:pos + length]
            pos += length

    return info, walk()


class Binner:
    def __init__(self, fs, width, sos, capacity):
        self.fs = fs
        self.width = width
        self.sos = sos
        self.win = int(round(ENVELOPE_S * fs))
        bins = capacity // self.win + 2
        self.power = np.zeros(bins)
        self.count = np.zeros(bins)
        self.raw = np.zeros((bins, width))
        self.pending = []
        self.pending_n = 0
        self.start = 0
        self.expected = None
        self.zi = None
        self.stamps = []
        self.seen = 0
        self.gaps = 0

    def feed(self, idx, t_us, samples):
        n = len(samples)
        if self.expected is not None and idx != self.expected:
            self.flush()
            self.zi = None
            self.gaps += 1
        if not self.pending:
            self.start = idx
        self.pending.append(samples)
        self.pending_n += n
        self.expected = idx + n
        if self.seen % 50 == 0:
            self.stamps.append(t_us / 1e6 - (idx + n - 1) / self.fs)
        self.seen += 1
        if self.pending_n >= CHUNK:
            self.flush()

    def flush(self):
        if not self.pending:
            return
        x = np.concatenate(self.pending).astype(np.float64)
        self.pending = []
        self.pending_n = 0
        if self.zi is None:
            self.zi = sosfilt_zi(self.sos)[:, :, None] * x[0][None, None, :]
        y, self.zi = sosfilt(self.sos, x, axis=0, zi=self.zi)
        local = (self.start + np.arange(len(x))) // self.win
        first = local[0]
        local = local - first
        size = local[-1] + 1
        end = first + size
        self.power[first:end] += np.bincount(local, weights=(y * y).sum(axis=1), minlength=size)
        self.count[first:end] += np.bincount(local, minlength=size)
        for c in range(self.width):
            self.raw[first:end, c] += np.bincount(local, weights=x[:, c], minlength=size)
        self.start += len(x)

    def result(self):
        self.flush()
        used = np.flatnonzero(self.count)
        last = used[-1] + 1 if len(used) else 0
        count = self.count[:last]
        valid = count >= 0.5 * self.win
        env = np.sqrt(self.power[:last] / np.maximum(count, 1))
        mean = self.raw[:last] / np.maximum(count, 1)[:, None]
        offset = float(np.median(self.stamps)) if self.stamps else 0.0
        t = offset + (np.arange(last) + 0.5) * self.win / self.fs
        return t, env, mean, valid


def robust_limit(values, k):
    med = np.median(values)
    mad = np.median(np.abs(values - med))
    return med + k * 1.4826 * mad


def runs(mask):
    padded = np.concatenate(([False], mask, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    return list(zip(edges[0::2], edges[1::2]))


def merge(spans, gap):
    merged = []
    for a, b in spans:
        if merged and a - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def tilt_series(mean, valid):
    norm = np.linalg.norm(mean, axis=1)
    ok = valid & (norm > 0)
    unit = np.zeros_like(mean)
    unit[ok] = mean[ok] / norm[ok, None]
    return unit, ok


def find_candidates(t, env, mean, valid, audio_env, audio_t, audio_valid, k):
    limit = robust_limit(env[valid], k)
    spans = runs(valid & (env > limit))
    gap = int(round(MERGE_GAP_S / ENVELOPE_S))
    min_len = int(round(MIN_LENGTH_S / ENVELOPE_S))
    spans = [s for s in merge(spans, gap) if s[1] - s[0] >= min_len]

    audio_on_t = np.interp(t, audio_t[audio_valid], audio_env[audio_valid]) if audio_valid.any() else np.zeros_like(t)
    audio_limit = robust_limit(audio_env[audio_valid], AUDIO_K) if audio_valid.any() else np.inf
    unit, ok = tilt_series(mean, valid)
    margin = int(round(AUDIO_MARGIN_S / ENVELOPE_S))
    window = int(round(TILT_WINDOW_S / ENVELOPE_S))

    rows = []
    for a, b in spans:
        peak = env[a:b].max()
        lo, hi = max(0, a - margin), min(len(t), b + margin)
        audio = bool((audio_on_t[lo:hi] > audio_limit).any())
        before = unit[max(0, a - window):max(0, a - 2)][ok[max(0, a - window):max(0, a - 2)]]
        moved = False
        if len(before):
            ref = before.mean(axis=0)
            ref /= np.linalg.norm(ref)
            seg = slice(max(0, a - 2), min(len(t), b + window))
            good = ok[seg]
            if good.any():
                cos = np.clip(unit[seg][good] @ ref, -1.0, 1.0)
                moved = bool(np.degrees(np.arccos(cos)).max() > TILT_LIMIT_DEG)
        rows.append((t[a] - ENVELOPE_S / 2, t[b - 1] + ENVELOPE_S / 2, peak, peak / limit, audio, moved))
    return rows, limit


def tilt_degrees(mean, valid):
    unit, ok = tilt_series(mean, valid)
    if not ok.any():
        return np.zeros(len(mean))
    ref = np.median(unit[ok], axis=0)
    ref /= np.linalg.norm(ref)
    out = np.full(len(mean), np.nan)
    out[ok] = np.degrees(np.arccos(np.clip(unit[ok] @ ref, -1.0, 1.0)))
    return out


def plot(path, t_a, env_a, valid_a, t_x, env_x, valid_x, tilt, limit, rows, marks):
    span = max(t_a.max() if len(t_a) else 0, t_x.max() if len(t_x) else 0)
    unit, scale = ("s", 1.0) if span < 600 else (("min", 60.0) if span < 7200 else ("h", 3600.0))
    fig, ax = plt.subplots(3, 1, figsize=(14, 7.5), sharex=True)
    ax[0].plot(t_a[valid_a] / scale, env_a[valid_a], lw=0.8, color="#1f6f8b")
    ax[0].set_ylabel("audio 100-2000 Hz\nRMS, counts")
    ax[1].plot(t_x[valid_x] / scale, env_x[valid_x], lw=0.8, color="#c1602b")
    ax[1].axhline(limit, color="#555", lw=0.8, ls=":")
    ax[1].set_ylabel("vibration 20-300 Hz\nRMS, g")
    ax[2].plot(t_x / scale, tilt, lw=0.8, color="#4a4a8a")
    ax[2].axhline(TILT_LIMIT_DEG, color="#555", lw=0.8, ls=":")
    ax[2].set_ylabel("neck tilt, deg")
    ax[2].set_xlabel(f"time since start, {unit}")
    for start, end, _, _, _, moved in rows:
        for a in ax[:2]:
            a.axvspan(start / scale, end / scale, color="#d9822b" if moved else "#3a9d5d", alpha=0.3, lw=0)
    for m in marks:
        for a in ax:
            a.axvline(m / scale, color="#b3261e", lw=0.8, ls="--")
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=140)


def export_raw(buf, stem, scale):
    info, walk = packets(buf)
    audio, accel = [], []
    for kind, _, _, body in walk:
        if kind == AUDIO:
            audio.append(np.frombuffer(body, "<i4"))
        elif kind == ACCEL:
            accel.append(np.frombuffer(body, "<i2").reshape(-1, 3))
    if audio:
        a = np.concatenate(audio).astype(np.float64)
        a = a / max(1.0, np.abs(a).max()) * 0.9
        wavfile.write(f"{stem}_audio.wav", info["audio_fs"], (a * 2**31).astype(np.int32))
    if accel:
        x = np.concatenate(accel) * scale
        t = np.arange(len(x)) / info["accel_odr"]
        np.savetxt(f"{stem}_accel.csv", np.column_stack([t, x]), delimiter=",",
                   header="t_s,x_g,y_g,z_g", comments="", fmt="%.6f")


def main():
    ap = argparse.ArgumentParser(prog="read_log.py")
    ap.add_argument("recording")
    ap.add_argument("--threshold", type=float, default=8.0)
    ap.add_argument("--raw", action="store_true")
    args = ap.parse_args()

    path = Path(args.recording)
    stem = str(path.with_suffix(""))
    with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        info, walk = packets(buf)
        scale = G_PER_COUNT * info["accel_range_g"] / 2
        audio = Binner(info["audio_fs"], 1,
                       butter(4, AUDIO_BAND, btype="band", fs=info["audio_fs"], output="sos"), len(buf) // 4)
        accel = Binner(info["accel_odr"], 3,
                       butter(4, ACCEL_BAND, btype="band", fs=info["accel_odr"], output="sos"), len(buf) // 6)
        marks, battery, summary = [], [], None
        for kind, t_us, idx, body in walk:
            if kind == AUDIO:
                audio.feed(idx, t_us, np.frombuffer(body, "<i4").reshape(-1, 1))
            elif kind == ACCEL:
                accel.feed(idx, t_us, np.frombuffer(body, "<i2").reshape(-1, 3))
            elif kind == MARK:
                marks.append(t_us / 1e6)
            elif kind == BATTERY:
                battery.append((t_us / 1e6, struct.unpack("<H", body)[0]))
            elif kind == SUMMARY:
                summary = struct.unpack("<III", body)
        if args.raw:
            export_raw(buf, stem, scale)

    t_a, env_a, _, valid_a = audio.result()
    t_x, env_x, mean_x, valid_x = accel.result()
    env_x = env_x * scale
    mean_x = mean_x * scale
    if not valid_x.any():
        raise SystemExit("no usable accelerometer data in this file")

    rows, limit = find_candidates(t_x, env_x, mean_x, valid_x, env_a, t_a, valid_a, args.threshold)
    tilt = tilt_degrees(mean_x, valid_x)

    with open(f"{stem}_candidates.csv", "w") as f:
        f.write("start_s,end_s,peak_g,ratio_to_threshold,audio_support,during_movement\n")
        for s, e, p, r, a, m in rows:
            f.write(f"{s:.2f},{e:.2f},{p:.5f},{r:.1f},{int(a)},{int(m)}\n")
    with open(f"{stem}_events.csv", "w") as f:
        f.write("t_s,event,value\n")
        for m in marks:
            f.write(f"{m:.3f},mark,\n")
        for t, mv in battery:
            f.write(f"{t:.3f},battery_mV,{mv}\n")
    plot(f"{stem}_overview.png", t_a, env_a, valid_a, t_x, env_x, valid_x, tilt, limit, rows, marks)

    hours = (t_x[-1] - t_x[0]) / 3600
    moved = sum(1 for r in rows if r[5])
    print(f"{hours * 60:.1f} min of accelerometer data, {len(marks)} markers")
    if summary:
        print(f"dropped packets: audio {summary[0]}, accel {summary[1]}; FIFO overflows {summary[2]}")
    else:
        print("no summary packet, the recording was not stopped with the button")
    if info["truncated"]:
        print("last packet was cut off and ignored")
    if audio.gaps or accel.gaps:
        print(f"sample gaps: audio {audio.gaps}, accel {accel.gaps}")
    rate = f", {len(rows) / hours:.1f} per hour" if hours > 0.25 else ""
    print(f"{len(rows)} candidate events ({moved} during head movement){rate}")


if __name__ == "__main__":
    main()
