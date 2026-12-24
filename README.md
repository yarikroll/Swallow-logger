<p align="center">
  <img src="docs/photos/banner.png" alt="swallow-logger — an open wearable logger for swallowing-related signals" width="100%">
</p>

<h1 align="center">swallow-logger</h1>

<p align="center">An open, research-stage neck logger for overnight cervical audio and vibration recording.</p>

<p align="center">
  <a href="LICENSE"><img alt="Software: MIT" src="https://img.shields.io/badge/software-MIT-green.svg"></a>
  <a href="LICENSE-HARDWARE"><img alt="Hardware: CERN-OHL-P-2.0" src="https://img.shields.io/badge/hardware-CERN--OHL--P--2.0-blue.svg"></a>
  <img alt="ESP32-S3" src="https://img.shields.io/badge/MCU-ESP32--S3-orange.svg">
  <img alt="Arduino-ESP32 3.x" src="https://img.shields.io/badge/Arduino--ESP32-3.x-00979D.svg?logo=arduino">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.x-3776AB.svg?logo=python&logoColor=white">
  <a href="https://github.com/yarikroll/Swallow-logger/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/yarikroll/Swallow-logger/actions/workflows/ci.yml/badge.svg?branch=main"></a>
</p>

<p align="center">
  <a href="#try-it-without-hardware">Quick start</a> ·
  <a href="docs/BUILD.md">Build</a> ·
  <a href="docs/FORMAT.md">Data format</a> ·
  <a href="#roadmap-and-verification">Roadmap</a> ·
  <a href="#citation-and-licenses">Cite</a> ·
  <a href="README.ru.md">Русский</a>
</p>

> [!IMPORTANT]
> This is a research prototype, not a medical device, and it can't diagnose swallowing problems. I haven't built the hardware yet, and nothing has been tested on people. What the script finds are *candidates*, not confirmed swallows.

The Mark 1 design was developed as a Bachelor's research project in Biomedical Engineering at Beihang University (Hangzhou International Innovation Institute).

![Project concept: a neck-worn acoustic and motion logger with an offline analysis pipeline](docs/concept.png)

## At a glance

| Item | Mark 1 |
|---|---|
| MCU | ESP32-S3 development board |
| Sensors | INMP441 I2S microphone; LIS2DW12 3-axis accelerometer |
| Nominal sample rates | Audio 16 kHz; accelerometer 800 Hz (configured range ±2 g) |
| Storage | FAT32 microSD, SPI |
| Estimated data rate | About 250 MB/hour, based on the stored sample widths |
| Estimated parts cost | USD 35-60; rough BOM estimate, prices vary |
| Power | Protected 1-cell Li-Po; BOM suggests 2000 mAh or more; runtime is not measured |
| Licenses | Software/firmware: MIT; hardware/design files: CERN-OHL-P-2.0 |
| Status | Research prototype; hardware is not assembled or verified; no human study is documented |

## Try it without hardware

No hardware? Generate a fake recording with a few swallow-like bursts, a cough and a head turn, then run the analysis on it. The data is made up, so this only shows that the pipeline runs.

```bash
python -m pip install -r tools/requirements.txt
python tools/make_fake_log.py fake_0001.bin
python tools/read_log.py fake_0001.bin
```

The reader writes candidate and event CSVs plus an overview plot beside the input file. Example output:

![Example analysis plot from synthetic data; not a real recording](docs/example-synthetic.png)

## Why this project exists

I'm building swallow-logger to help people in a coma and other disorders of consciousness.

Many of them can't swallow safely, and they can't tell anyone when something is wrong. Saliva can slip into the lungs without a single cough and cause pneumonia. These problems are often missed, and swallowing is usually checked only during short bedside visits.
My goal is a small, open and affordable device that listens at the neck around the clock, so carers can see how often a patient swallows and notice long pauses.

We're not there yet. This is an early prototype that hasn't been built or used on any patient.

## How it works

- Captures mono I2S microphone words at a nominal 16 kHz and triaxial accelerometer samples at a nominal 800 Hz.
- FreeRTOS acquisition tasks pass timestamped packets through a ring buffer to an SD writer; packet/sample indices and drop/overflow counters make some data loss visible.
- REC starts a session and a 1.5-second REC hold stops it. MARK records a button event while recording. Its timestamp is expressed in microseconds, but the button is polled and debounced, so that resolution is not an accuracy guarantee.
- `tools/read_log.py` analyzes the binary log offline, exports candidate/event CSVs and a plot, and can optionally export raw WAV/CSV traces.

```mermaid
flowchart TB
    S["INMP441 audio<br/>LIS2DW12 acceleration"] --> T["FreeRTOS acquisition tasks"]
    T --> R["Ring buffer<br/>drop counters"]
    R --> D["microSD<br/>SWLG packets"]
    D --> P["read_log.py"]
    P --> O["Candidate/event CSVs<br/>overview plot<br/>optional WAV/accel CSV"]
```

![Mark 1 system block diagram](docs/block-diagram.png)

The file includes a monotonic relative packet timestamp and sample index. A DS3231 RTC can provide an absolute UTC start time, but the optional clock module is not listed in the BOM or shown in the schematic. See the [format guide](docs/FORMAT.md) and [analysis notes](docs/ANALYSIS.md) for details.

## Build your own

The design uses ready-made modules, not a custom PCB. The sensor head is intended for the neck; the heavier battery and electronics sit on the chest. Review the [BOM](BOM.csv), [module-level KiCad schematic](kicad/swallow_logger.kicad_sch), and [OpenSCAD enclosure source](cad/swallow_logger.scad) before assembly.

![Module-level KiCad schematic](docs/schematic.png)

![OpenSCAD enclosure rendering](docs/cad-enclosure.png)

1. Check each breakout's pin labels and confirm its voltage and logic-level requirements.
2. Wire the modules using the [step-by-step build guide](docs/BUILD.md).
3. Set the boost converter to 5.0 V with a multimeter before connecting the board's 5 V rail.
4. Flash the firmware with the battery disconnected and make a short test recording before any wearable use.

## Safety

> [!WARNING]
> This is an unvalidated research prototype. Do not use it to make health or care decisions. Do not connect a Li-Po cell directly to the ESP32-S3 5 V pin: use the boost converter set to 5.0 V and verify it with a multimeter first. Switch off and disconnect the battery before USB flashing. **Never wear the device while it is charging or connected to USB, including a computer.** Use a neck strap that releases easily. Keep the battery and heavier electronics away from the neck; stop use if the strap, enclosure, skin contact, or wiring causes discomfort. The enclosure is unprinted/unvalidated in this repository; use a soft skin-facing liner and follow the [CAD notes](cad/README.md).

## Data format and analysis

Recordings use little-endian `SWLG` format version 2: a 20-byte file header followed by packets with a 17-byte header and a 2-byte CRC. The reader also supports legacy version 1. Full byte offsets and packet payloads are documented in [docs/FORMAT.md](docs/FORMAT.md).

The offline analysis filters audio (100-2000 Hz) and acceleration (20–300 Hz), forms 0.1-second RMS envelopes, then uses a robust, rolling baseline to flag candidate vibration events. Candidates may carry audio-support and head-movement context flags. They are **not classified or confirmed swallows**. The options, assumptions, and generated files are described in [docs/ANALYSIS.md](docs/ANALYSIS.md).
<!--
## Gallery

<table>
  <tr>
    <td><img src="docs/photos/prototype.png" alt="Assembled prototype — photo coming soon"></td>
    <td><img src="docs/photos/wearing.png" alt="Device worn on the neck — photo coming soon"></td>
  </tr>
  <tr>
    <td><img src="docs/photos/assembly.png" alt="Wiring and enclosure interior — photo coming soon"></td>
    <td><img src="docs/photos/real-recording.png" alt="Plot from a real recording — photo coming soon"></td>
  </tr>
</table>

These are placeholders, not photographs or recordings. See [docs/photos/README.md](docs/photos/README.md) for replacement guidance.
 -->
## Roadmap and verification

Mark 1 is the logger itself: ESP32-S3, a microphone, an accelerometer and offline analysis. The hardware still has to be built and tested.
### Mark 2: how close can a cheap wearable get?
I want to compare swallow-logger with the reference equipment used in sleep studies. I'll wear it myself during an overnight study, then line up the two recordings in time and see how many swallows my device catches, how many false ones it reports and how far off its timing is.
The question is whether something this small and cheap can stand in for that equipment, at least for rough monitoring.
Hardware: a compact PCB and a flexible strain sensor on the larynx.
### Mark 3: swallowing and stroke recovery
This one is still an idea: follow people after a stroke and see whether their swallowing recovers along with the rest of their condition.
Hardware: a skin-safe enclosure, telemetry and alerts for long pauses between swallows.
Both studies are only planned. They will start after ethics committee approval, with informed consent.

| Stage | Direction | Status |
|---|---|---|
| Mark 1 | ESP32-S3, microphone, accelerometer, SWLG logger and offline pipeline; investigate signal capture during sleep | Prototype/software stage; hardware and overnight verification are not documented |
| Mark 2 | Explore a compact PCB, a flexible laryngeal strain sensor, and reference-based evaluation | Future research direction |
| Mark 3 | Explore a skin-safe enclosure, telemetry, and on-device analysis, including prolonged candidate-free interval notifications | Future research direction |

The longer stage descriptions are in the [roadmap notes](docs/ROADMAP.md).

| Area | Verification status |
|---|---|
| Firmware | **CI compile passed** with Arduino CLI 1.3.1, Arduino-ESP32 3.0.7, target `esp32:esp32:esp32s3`; hardware operation is not verified. |
| Analysis | End-to-end synthetic-log workflow; synthetic data only |
| Schematic and BOM | Module-level design; no ERC or hardware validation is claimed |
| Enclosure | CAD source only; not printed or fit-validated |
| Battery runtime and human recordings | Not measured / none documented |

## Citation and licenses

Please cite the project using [CITATION.cff](CITATION.cff). No DOI is assigned. Software and firmware are under the [MIT License](LICENSE); hardware design files are under [CERN-OHL-P-2.0](LICENSE-HARDWARE). Background reading is listed in [docs/related-work.md](docs/related-work.md).

**Author:** Iaroslav Tuktarev  
**Supervisor:** Longteng Yu, Beihang University, Hangzhou International Innovation Institute

Issues and careful, evidence-based contributions are welcome, especially from people with experience in neck sensors or neurology.
