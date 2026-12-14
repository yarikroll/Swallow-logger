import argparse
import binascii
import contextlib
import datetime as dt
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
PKT_HDR_V1 = struct.Struct("<BHQI")
PKT_HDR_V2 = struct.Struct("<2sBHQI")
SYNC = b"\xa5\x5a"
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
BASELINE_STEP_S = 30.0
BASELINE_MIN_BINS = 100
CLOCK_FIT_MIN_S = 600.0
CLOCK_WARN_PPM = 2000.0
MAX_FILL_S = 600.0
CHUNK = 1 << 18


def walk_v1(buf, info):
    pos = FILE_HDR.size
    while pos + PKT_HDR_V1.size <= len(buf):
        kind, length, t_us, idx = PKT_HDR_V1.unpack_from(buf, pos)
        pos += PKT_HDR_V1.size
        if pos + length > len(buf):
            info["truncated"] = True
            return
        yield kind, t_us, idx, buf[pos:pos + length]
        pos += length


def walk_v2(buf, info):
    n = len(buf)
    head = PKT_HDR_V2.size
    pos = FILE_HDR.size
    cut = False
    while pos + head + 2 <= n:
        if buf[pos:pos + 2] != SYNC:
            nxt = buf.find(SYNC, pos + 1)
            if nxt < 0:
                info["skipped_bytes"] += n - pos
                pos = n
                break
            info["skipped_bytes"] += nxt - pos
            pos = nxt
            continue
        _, kind, length, t_us, idx = PKT_HDR_V2.unpack_from(buf, pos)
        end = pos + head + length
        if end + 2 > n:
            cut = True
        else:
            stored = struct.unpack_from("<H", buf, end)[0]
            if 1 <= kind <= 6 and binascii.crc_hqx(buf[pos + 2:end], 0xFFFF) == stored:
                yield kind, t_us, idx, buf[pos + head:end]
                pos = end + 2
                cut = False
                continue
            info["bad_packets"] += 1
        nxt = buf.find(SYNC, pos + 1)
        if nxt < 0:
            info["skipped_bytes"] += n - pos
            pos = n
            break
        info["skipped_bytes"] += nxt - pos
        pos = nxt
    if pos < n:
        cut = True
    info["truncated"] = cut


def packets(buf):
    magic, version, audio_fs, accel_odr, accel_range, part, epoch_us = FILE_HDR.unpack_from(buf, 0)
    if magic != b"SWLG":
        raise SystemExit("not a swallow_logger recording")
    if version not in (1, 2):
        raise SystemExit(f"unsupported format version {version}")
    info = dict(audio_fs=audio_fs, accel_odr=accel_odr, accel_range_g=accel_range, version=version,
                part=part, epoch_us=epoch_us, truncated=False, bad_packets=0, skipped_bytes=0)
    return info, (walk_v1 if version == 1 else walk_v2)(buf, info)


class Binner:

    def __init__(self, fs, width, sos):
        self.fs = fs
        self.width = width
        self.sos = sos
        self.win = int(round(ENVELOPE_S * fs))
        self.power = np.zeros(1024)
        self.count = np.zeros(1024)
        self.raw = np.zeros((1024, width))
        self.pending = []
        self.pending_n = 0
        self.start = 0
        self.base = None
        self.expected = None
        self.zi = None
        self.stamp_idx = []
        self.stamp_t = []
        self.seen = 0
        self.gaps = 0
        self.fs_eff = fs
        self.fitted = False

    def _ensure(self, bins):
        size = len(self.power)
        if bins <= size:
            return
        new = max(bins, 2 * size)
        self.power = np.concatenate([self.power, np.zeros(new - size)])
        self.count = np.concatenate([self.count, np.zeros(new - size)])
        self.raw = np.concatenate([self.raw, np.zeros((new - size, self.width))])

    def feed(self, idx, t_us, samples):
        n = len(samples)
        if self.base is None:
            self.base = (idx // self.win) * self.win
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
            self.stamp_idx.append(idx + n - 1)
            self.stamp_t.append(t_us / 1e6)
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
        local = (self.start - self.base + np.arange(len(x))) // self.win
        first = local[0]
        local = local - first
        size = local[-1] + 1
        end = first + size
        self._ensure(end)
        self.power[first:end] += np.bincount(local, weights=(y * y).sum(axis=1), minlength=size)
        self.count[first:end] += np.bincount(local, minlength=size)
        for c in range(self.width):
            self.raw[first:end, c] += np.bincount(local, weights=x[:, c], minlength=size)

    def clock(self):
        i = np.asarray(self.stamp_idx, dtype=np.float64)
        t = np.asarray(self.stamp_t, dtype=np.float64)
        if len(i) == 0:
            return 1.0 / self.fs, 0.0
        nominal = (1.0 / self.fs, float(np.median(t - i / self.fs)))
        if len(i) < 20 or i[-1] - i[0] < CLOCK_FIT_MIN_S * self.fs:
            return nominal
        i0, t0 = i[0], t[0]
        slope, c = np.polyfit(i - i0, t - t0, 1)
        res = t - t0 - (slope * (i - i0) + c)
        scatter = 1.4826 * np.median(np.abs(res - np.median(res))) + 1e-9
        keep = np.abs(res) < 5 * scatter
        if keep.sum() >= 10:
            slope, c = np.polyfit(i[keep] - i0, t[keep] - t0, 1)
        self.fitted = True
        self.fs_eff = 1.0 / slope
        return slope, t0 - slope * i0 + c

    def result(self):
        self.flush()
        used = np.flatnonzero(self.count)
        last = used[-1] + 1 if len(used) else 0
        count = self.count[:last]
        valid = count >= 0.5 * self.win
        env = np.sqrt(self.power[:last] / np.maximum(count, 1))
        mean = self.raw[:last] / np.maximum(count, 1)[:, None]
        slope, offset = self.clock()
        base = self.base or 0
        t = offset + slope * (base + (np.arange(last) + 0.5) * self.win)
        return t, env, mean, valid


def robust_limit(values, k):
    med = np.median(values)
    mad = np.median(np.abs(values - med))
    return med + k * 1.4826 * mad


def local_limit(env, valid, k, window_bins):
    n = len(env)
    whole = robust_limit(env[valid], k) if valid.any() else np.inf
    if window_bins <= 0 or n <= window_bins:
        return np.full(n, whole)
    step = max(1, int(round(BASELINE_STEP_S / ENVELOPE_S)))
    centres = np.unique(np.append(np.arange(0, n, step), n - 1))
    half = window_bins // 2
    limits = np.empty(len(centres))
    for j, c in enumerate(centres):
        lo, hi = max(0, c - half), min(n, c + half + 1)
        vals = env[lo:hi][valid[lo:hi]]
        limits[j] = robust_limit(vals, k) if len(vals) >= BASELINE_MIN_BINS else whole
    return np.interp(np.arange(n), centres, limits)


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


def find_candidates(t, env, mean, valid, audio_env, audio_t, audio_valid, k, window_bins):
    limit = local_limit(env, valid, k, window_bins)
    spans = runs(valid & (env > limit))
    gap = int(round(MERGE_GAP_S / ENVELOPE_S))
    min_len = int(round(MIN_LENGTH_S / ENVELOPE_S))
    spans = [s for s in merge(spans, gap) if s[1] - s[0] >= min_len]

    if audio_valid.any():
        audio_on_t = np.interp(t, audio_t[audio_valid], audio_env[audio_valid])
        audio_limit_t = np.interp(t, audio_t, local_limit(audio_env, audio_valid, AUDIO_K, window_bins))
    else:
        audio_on_t = np.zeros_like(t)
        audio_limit_t = np.full_like(t, np.inf)
    unit, ok = tilt_series(mean, valid)
    margin = int(round(AUDIO_MARGIN_S / ENVELOPE_S))
    window = int(round(TILT_WINDOW_S / ENVELOPE_S))

    rows = []
    for a, b in spans:
        peak_at = a + int(np.argmax(env[a:b]))
        peak = env[peak_at]
        lo, hi = max(0, a - margin), min(len(t), b + margin)
        audio = bool((audio_on_t[lo:hi] > audio_limit_t[lo:hi]).any())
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
        rows.append((t[a] - ENVELOPE_S / 2, t[b - 1] + ENVELOPE_S / 2, peak, peak / limit[peak_at], audio, moved))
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
    ax[1].plot(t_x / scale, limit, color="#555", lw=0.8, ls=":")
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


def export_raw(bufs, stem, scale):
    audio, accel = [], []
    exp_a = exp_x = None
    first = None
    for buf in bufs:
        info, walk = packets(buf)
        first = first or info
        for kind, _, idx, body in walk:
            if kind == AUDIO:
                x = np.frombuffer(body, "<i4")
                if exp_a is not None and 0 < idx - exp_a <= MAX_FILL_S * info["audio_fs"]:
                    audio.append(np.zeros(idx - exp_a, dtype="<i4"))
                audio.append(x)
                exp_a = idx + len(x)
            elif kind == ACCEL:
                x = np.frombuffer(body, "<i2").reshape(-1, 3)
                if exp_x is not None and 0 < idx - exp_x <= MAX_FILL_S * info["accel_odr"]:
                    accel.append(np.zeros((idx - exp_x, 3), dtype="<i2"))
                accel.append(x)
                exp_x = idx + len(x)
    if audio:
        a = np.concatenate(audio).astype(np.float64)
        a = a / max(1.0, np.abs(a).max()) * 0.9
        wavfile.write(f"{stem}_audio.wav", first["audio_fs"], (a * 2**31).astype(np.int32))
    if accel:
        x = np.concatenate(accel) * scale
        t = np.arange(len(x)) / first["accel_odr"]
        np.savetxt(f"{stem}_accel.csv", np.column_stack([t, x]), delimiter=",",
                   header="t_s,x_g,y_g,z_g", comments="", fmt="%.6f")


def utc(epoch_us, t_s):
    if not epoch_us:
        return ""
    stamp = dt.datetime.fromtimestamp(epoch_us / 1e6 + t_s, dt.timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def main():
    ap = argparse.ArgumentParser(prog="read_log.py")
    ap.add_argument("recordings", nargs="+", help="one session; give all its parts in order (rec_0001.bin rec_0002.bin)")
    ap.add_argument("--threshold", type=float, default=8.0, help="k in median + k * 1.4826 * MAD")
    ap.add_argument("--baseline-min", type=float, default=10.0,
                    help="rolling baseline window in minutes; 0 = one threshold for the whole night")
    ap.add_argument("--raw", action="store_true")
    args = ap.parse_args()

    paths = [Path(p) for p in args.recordings]
    stem = str(paths[0].with_suffix(""))
    window_bins = int(round(args.baseline_min * 60 / ENVELOPE_S))

    with contextlib.ExitStack() as stack:
        bufs = []
        for p in paths:
            fh = stack.enter_context(open(p, "rb"))
            bufs.append(stack.enter_context(mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)))
        parts = [packets(b) for b in bufs]
        head = parts[0][0]
        for info, _ in parts[1:]:
            if (info["audio_fs"], info["accel_odr"]) != (head["audio_fs"], head["accel_odr"]):
                raise SystemExit("the files have different sample rates, they are not parts of one session")
            if head["epoch_us"] and info["epoch_us"] and info["epoch_us"] != head["epoch_us"]:
                raise SystemExit("the files have different start times, they are not parts of one session")

        scale = G_PER_COUNT * head["accel_range_g"] / 2
        audio = Binner(head["audio_fs"], 1,
                       butter(4, AUDIO_BAND, btype="band", fs=head["audio_fs"], output="sos"))
        accel = Binner(head["accel_odr"], 3,
                       butter(4, ACCEL_BAND, btype="band", fs=head["accel_odr"], output="sos"))
        marks, battery, summary = [], [], None
        for _, walk in parts:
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
            export_raw(bufs, stem, scale)

    t_a, env_a, _, valid_a = audio.result()
    t_x, env_x, mean_x, valid_x = accel.result()
    env_x = env_x * scale
    mean_x = mean_x * scale
    if not valid_x.any():
        raise SystemExit("no usable accelerometer data in this file")

    rows, limit = find_candidates(t_x, env_x, mean_x, valid_x, env_a, t_a, valid_a, args.threshold, window_bins)
    tilt = tilt_degrees(mean_x, valid_x)
    epoch = head["epoch_us"]

    with open(f"{stem}_candidates.csv", "w") as f:
        f.write("start_s,end_s,peak_g,ratio_to_threshold,audio_support,during_movement,start_utc\n")
        for s, e, p, r, a, m in rows:
            f.write(f"{s:.2f},{e:.2f},{p:.5f},{r:.1f},{int(a)},{int(m)},{utc(epoch, s)}\n")
    with open(f"{stem}_events.csv", "w") as f:
        f.write("t_s,event,value,utc\n")
        for m in marks:
            f.write(f"{m:.3f},mark,,{utc(epoch, m)}\n")
        for t, mv in battery:
            f.write(f"{t:.3f},battery_mV,{mv},{utc(epoch, t)}\n")
    plot(f"{stem}_overview.png", t_a, env_a, valid_a, t_x, env_x, valid_x, tilt, limit, rows, marks)

    hours = (t_x[-1] - t_x[0]) / 3600
    moved = sum(1 for r in rows if r[5])
    print(f"{hours * 60:.1f} min of accelerometer data, {len(marks)} markers, {len(paths)} file(s)")
    if epoch:
        print(f"start (t = 0): {utc(epoch, 0)}")
    else:
        print("no absolute time in the file (the logger clock was not set)")
    if summary:
        print(f"dropped packets: audio {summary[0]}, accel {summary[1]}; FIFO overflows {summary[2]}")
    else:
        print("no summary packet, the recording was not stopped with the button")
    for name, b in (("audio", audio), ("accel", accel)):
        if b.fitted:
            ppm = (b.fs_eff / b.fs - 1) * 1e6
            note = "  <-- check the sensor clock" if abs(ppm) > CLOCK_WARN_PPM else ""
            print(f"effective {name} rate {b.fs_eff:.3f} Hz ({ppm:+.0f} ppm from nominal){note}")
    bad = sum(i["bad_packets"] for i, _ in parts)
    skipped = sum(i["skipped_bytes"] for i, _ in parts)
    if bad or skipped:
        print(f"damaged data: {bad} packets failed the CRC, {skipped} bytes skipped while re-synchronising")
    if any(i["truncated"] for i, _ in parts):
        print("the end of a file was cut off and ignored")
    if audio.gaps or accel.gaps:
        print(f"sample gaps: audio {audio.gaps}, accel {accel.gaps}")
    rate = f", {len(rows) / hours:.1f} per hour" if hours > 0.25 else ""
    print(f"{len(rows)} candidate events ({moved} during head movement){rate}")


if __name__ == "__main__":
    main()
