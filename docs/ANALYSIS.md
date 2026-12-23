# Offline analysis

`tools/read_log.py` reads one or more parts of a session, streams packet data through filters and writes result files next to the first input file. The synthetic generator is useful for checking the pipeline:

```bash
python -m pip install -r tools/requirements.txt
python tools/make_fake_log.py fake_0001.bin
python tools/read_log.py fake_0001.bin --threshold 8.0
```

The generator adds four swallow-like bursts, a cough-like burst, and a simulated head turn. The generated signals are artificial; they do not measure detector accuracy or represent sleep recordings.

## Processing outline

1. The reader maps the input file(s), checks packet structure/CRC where available, and processes sample blocks in bounded chunks.
2. It applies a fourth-order Butterworth band-pass filter to acceleration (20–300 Hz) and audio (100–2000 Hz), then forms RMS envelopes over 0.1-second bins.
3. Acceleration candidates use a robust local baseline: median + `k × 1.4826 × MAD`, with a rolling baseline window by default. `--threshold` changes `k` (default 8.0); `--baseline-min` sets the rolling window in minutes (default 10; `0` uses one whole-recording baseline).
4. Adjacent crossings within 1 second are merged; events shorter than 0.2 seconds are discarded.
5. Audio support is flagged when the audio envelope exceeds its own threshold within a 0.5-second margin. `during_movement` flags a change in the measured acceleration direction over the candidate and a 2-second context window that exceeds 20 degrees.

These are heuristic candidate features, not a validated classifier. A candidate is not a confirmed swallow; cough, speech, snoring, handling, and head movement may produce similar signals. A neck accelerometer alone does not establish sleep stage or breathing.

## Command options

```text
python tools/read_log.py recording.bin [additional_part.bin ...]
    --threshold K       robust-limit multiplier (default: 8.0)
    --baseline-min MIN  rolling baseline duration in minutes (default: 10.0; 0 = full recording)
    --raw               also export WAV audio and acceleration CSV
```

Pass all parts of one recording in order. The reader checks that their sample rates and available session start times agree.

## Outputs

| Output | Contents |
|---|---|
| `<stem>_candidates.csv` | Candidate start/end seconds, peak acceleration in g, ratio to threshold, audio-support and movement flags, and UTC start when available |
| `<stem>_events.csv` | MARK events and battery-voltage telemetry; UTC fields are blank without an absolute start time |
| `<stem>_overview.png` | Audio and acceleration envelopes, acceleration threshold, relative tilt, candidate shading, and MARK lines |
| `<stem>_audio.wav` (`--raw`) | Exported audio samples, with gaps of up to 600 seconds represented by zero samples |
| `<stem>_accel.csv` (`--raw`) | Relative seconds and x/y/z acceleration in g; gaps of up to 600 seconds are zero-filled |

The reader also reports dropped-packet summaries, sample gaps, damaged/truncated packet data, and effective sample-rate estimates when enough timestamp coverage is available. Packet timestamps are processing-time stamps; the display and analysis do not upgrade their resolution into per-sample timing accuracy.
