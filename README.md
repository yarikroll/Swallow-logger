# swallow-logger

A small neck-worn logger that records sound and vibration from the throat through a whole night, with timestamps on every sample, and a script that picks out candidate swallows afterwards.

It is a research prototype (Mark 1), built for my Bachelor's project in Biomedical Engineering at Beihang University, Hangzhou International Innovation Institute. It has not been tested on a person yet. It is not a medical device and it does not diagnose anything.

![Three stages of the project](docs/concept.png)

## Why

Before this I worked in a neurology setting where spontaneous swallowing in patients with disorders of consciousness was assessed by intermittent observation, not continuous recording. Someone looks at the patient for a while, writes down what they saw, and leaves. Swallowing at night, or whenever nobody happens to be watching, goes unrecorded.

Spontaneous swallowing is of interest in these patients because it happens without being asked for, so it may carry some information that command-following tests cannot. Whether it does is a question for clinical studies. What is missing underneath is a cheap, wearable way to get a continuous record at all, and some honest idea of how well a neck sensor can find swallows in natural sleep.

This repository is that first piece: the logger, the file format, and the analysis, all open.

## What it does

- Records a neck microphone (16 kHz) and a 3-axis accelerometer (800 Hz) at the same time, to a microSD card, from one clock.
- Writes a simple binary file with timestamps, sample indices and counters for dropped data, so gaps in a recording are visible instead of hidden.
- Has a MARK button that puts a time stamp in the file, for example when a volunteer swallows on purpose.
- Runs on a Li-Po battery. Battery runtime has not been measured yet.
- `tools/read_log.py` reads a recording and lists candidate swallow events with a plot.

## What it does not do

- It does not measure breathing or sleep stage. A microphone and an accelerometer on the neck cannot give either in a way that has been validated, and I do not want the project to suggest otherwise. For that you need a reference such as polysomnography.
- A candidate event is not a confirmed swallow. Coughs, throat clearing, speech and head movement all produce similar signals.
- It says nothing about aspiration or dysphagia.

## Plan

1. **Feasibility.** Healthy volunteers, natural sleep. Can the hardware record usable signals all night, and how well can candidate swallows be separated from breathing, coughing and head movement? This repository.
2. **Comparison.** Compare candidate events against an independent reference: submental EMG or polysomnography, with a respiratory sensor and a sleep state reference.
3. **Application.** Patients with disorders of consciousness. This needs ethics approval and a clinical partner, and nothing in this repository should be read as a claim about that stage.

## Hardware

![Block diagram](docs/block-diagram.png)

| Part | Role |
|---|---|
| ESP32-S3-DevKitC-1 | Controller |
| INMP441 | I2S MEMS microphone, 24 bit, 16 kHz |
| LIS2DW12 | Accelerometer, 800 Hz, +/-2 g, FIFO read every 10 ms |
| microSD module (SPI) | Storage, FAT32 |
| TP4056 with protection, Li-Po 1S, MT3608 | Charging and a 5 V supply for the board |

Full list with prices and notes: [BOM.csv](BOM.csv). Roughly 35 to 60 USD, depending on what you already own.

The schematic for the Methods section is in [kicad/](kicad/). It is drawn at module level, with the breakout boards as blocks and the connections as net labels, not as a board layout. It has not been through KiCad's ERC yet.

Two things that are easy to get wrong:

- The Li-Po cannot feed the board's 5V pin directly. Go through the boost converter and set it to 5.0 V with a multimeter before connecting the ESP32.
- Flash the firmware with the battery switch off.

The microphone should sit against the skin in a small closed chamber, not open to the air. The first prototype is a breadboard on a neoprene band; the battery goes in a pocket of the band, away from the neck.

## Firmware

Arduino sketch in [firmware/swallow_logger/](firmware/swallow_logger/). Needs the esp32 core 3.0.0 or newer.

It has not been compiled against the real core yet. I could only syntax-check it, so expect to fix small things on the first build.

| Button | Action |
|---|---|
| REC | Start or stop a recording |
| MARK | Write a mark into the file (only while recording) |

The microphone and accelerometer are read in separate tasks and handed to a writer task through a ring buffer. If the card is too slow, the number of dropped blocks is counted and written at the end of the file. A 4 GB FAT32 file limit caps one recording at roughly 16 hours. At about 250 MB per hour, an 8 hour night needs about 2 GB.

## File format

Little-endian. A 20 byte header (`SWLG`, version, audio rate, accelerometer rate, range) followed by packets, each with a 15 byte header (type, length, timestamp in microseconds, sample index).

| Type | Content |
|---|---|
| 1 | Audio, int32 samples |
| 2 | Accelerometer, int16 x, y, z |
| 3 | Mark |
| 4 | Battery voltage, mV |
| 5 | Start |
| 6 | Summary: dropped audio blocks, dropped accelerometer blocks, FIFO overflows |

## Analysis

```
pip install -r tools/requirements.txt
python tools/read_log.py rec_0001.bin
```

Options: `--threshold 8.0` (sensitivity, lower finds more), `--raw` (also export the audio as WAV and the accelerometer as CSV).

How it works, in short:

1. The recording is read in chunks, so a full night fits in memory.
2. Accelerometer signal is band-passed at 20 to 300 Hz, audio at 100 to 2000 Hz, and both are reduced to RMS in 0.1 s bins.
3. The threshold is the median plus k times the median absolute deviation of the night, so it adapts to each recording.
4. Nearby crossings are merged and very short ones are dropped.
5. Each candidate is flagged if the audio also rose (`audio_support`) and if the neck tilt changed by more than 20 degrees within 2 s (`during_movement`), since a head turn looks like a burst of vibration.

Output files, next to the recording:

| File | Content |
|---|---|
| `<name>_candidates.csv` | start, end, peak vibration in g, ratio to threshold, audio support, during movement |
| `<name>_events.csv` | MARK button times |
| `<name>_overview.png` | audio, vibration and tilt over time |

Example on a synthetic recording (`tools/make_fake_log.py`, 4 swallows, 1 cough, 1 head turn):

![Example output](docs/example-synthetic.png)

Green is a candidate, orange is a candidate during head movement, dashed lines are MARK presses. Synthetic data only shows that the code runs and behaves sensibly. It says nothing about real performance.

```
python tools/make_fake_log.py fake_0001.bin
python tools/read_log.py fake_0001.bin
```

## Status

| | |
|---|---|
| Schematic | drawn, not run through ERC |
| Firmware | syntax-checked, not compiled on the real core |
| Hardware | not built or tested |
| Analysis | tested on synthetic data only |
| Battery life | not measured |
| Human data | none |

## Related work

See [docs/related-work.md](docs/related-work.md).

## License

Code: MIT. Hardware files: CERN-OHL-P-2.0. See [LICENSE](LICENSE) and [LICENSE-HARDWARE](LICENSE-HARDWARE).

If you use this, cite it with [CITATION.cff](CITATION.cff).

Author: Iaroslav Tuktarev. Supervisor: Longteng Yu. Issues and suggestions are welcome, especially from people who have worked with neck sensors or with patients on the neurology side.
