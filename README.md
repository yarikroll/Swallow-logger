# swallow-logger

An open-hardware, neck-worn bimodal logger for continuous overnight recording of cervical acoustics and mechanical vibrations, paired with an offline Python pipeline to isolate candidate spontaneous swallowing events during natural sleep.

Developed as a Bachelor’s research project in Biomedical Engineering at **Beihang University (Hangzhou International Innovation Institute)**.  
*Note: This is a research prototype built for signal acquisition and feasibility testing; it is not a certified medical device and does not diagnose dysphagia or aspiration.*

![Project Concept](docs/concept.png)

---

## Clinical Motivation

In neurology and neurorehabilitation settings, spontaneous swallowing in non-communicative patients—such as individuals with disorders of consciousness (DOC) or acute stroke—is typically assessed through brief, intermittent bedside observation. Nocturnal swallowing, when muscle tone drops and airway-protective reflexes are reduced, goes largely unrecorded.

While several wearable sensors exist for daytime or instructed swallowing tasks, few have been validated for continuous, multi-hour recording during natural sleep. **swallow-logger** addresses this measurement gap by providing an open, reproducible hardware and signal-processing baseline designed to operate unobtrusively overnight.

---

## Development Roadmap

The project follows a three-stage translational roadmap from a modular feasibility prototype to a clinical research instrument:

| Version | Hardware & Sensing | Signal Processing & AI | Primary Objective |
| :--- | :--- | :--- | :--- |
| **Mark 1** *(Current)* | Modular prototype (**ESP32-S3**, **INMP441** I2S mic @ 16 kHz, **LIS2DW12** IMU @ 800 Hz) in a closed acoustic chamber on a neck band | Offline Python pipeline (`SWLG` binary format, adaptive MAD thresholding, IMU tilt artifact rejection) | Verify 8+ hour signal stability, data integrity, and motion artifact filtering during natural sleep in healthy volunteers |
| **Mark 2** *(Planned)* | Custom compact PCB integrating **three synchronized modalities**: cervical acoustics, IMU, and a **flexible laryngeal strain sensor** | Multi-channel artifact suppression and machine learning classification validated against sEMG / PSG | Improve event discrimination and reduce false positives from snoring, coughing, and nocturnal head turns |
| **Mark 3** *(Future)* | Ergonomic, skin-safe semi-rigid wearable enclosure with wireless **IoT telemetry** | **On-device TinyML** neural network inference for real-time event logging and prolonged swallow-free alerts | Deploy as a clinical research tool for continuous overnight monitoring in neurology and ICU wards |

---

## Key Capabilities (Mark 1)

- **Synchronized Bimodal Acquisition:** Captures high-rate cervical audio (24-bit I2S @ 16 kHz) and triaxial tissue acceleration (±2 g @ 800 Hz via hardware FIFO) under a single microsecond clock.
- **Fault-Tolerant Binary Logging (`SWLG`):** Writes structured packets with microsecond timestamps, sample indices, and explicit counters for dropped blocks or FIFO overflows—ensuring recording gaps are visible rather than silent.
- **Ground-Truth Event Tagging:** Hardware `MARK` button injects microsecond-accurate timestamps into the binary stream during controlled swallows for algorithm calibration.
- **Artifact-Aware Offline Analysis:** `tools/read_log.py` processes full-night recordings in memory-efficient chunks, cross-referencing acoustic energy (`100–2000 Hz`) with mechanical vibration (`20–300 Hz`) and rejecting posture artifacts via IMU neck-tilt tracking (`> 20°` shift within `2 s`).

---

## Hardware Architecture

![Block Diagram](docs/block-diagram.png)

| Component | Specification & Role |
| :--- | :--- |
| **ESP32-S3-DevKitC-1** | Dual-core MCU handling concurrent FreeRTOS acquisition and SD logging tasks |
| **INMP441** | Digital I2S MEMS microphone (24-bit, 16 kHz) mounted in a closed skin-contact acoustic chamber |
| **LIS2DW12** | Ultra-low-power triaxial accelerometer (800 Hz, ±2 g, 10 ms FIFO polling interval) |
| **microSD Module (SPI)** | FAT32 storage with `74LVC125` level shifting (~250 MB/h; ~2 GB per 8-hour night) |
| **Power Subsystem** | 1S Li-Po battery (2000+ mAh) with `TP4056` (`DW01` + `FS8205` protection) and `MT3608` 5 V boost converter |

- **Bill of Materials:** Full component list, specs, and notes are available in [BOM.csv](BOM.csv) (~35–60 USD total).
- **Schematics:** Module-level KiCad schematics are located in [kicad/](kicad/).

### Assembly & Safety Notes
- **Boost Converter Calibration:** Set the `MT3608` output to exactly **5.0 V** with a multimeter (and secure the trimmer potentiometer) before connecting the `ESP32-S3` 5V rail.
- **Flashing:** Always disconnect or switch off the Li-Po battery before flashing firmware via USB.
- **Acoustic Coupling:** The `INMP441` must sit inside a small sealed chamber against the skin (contact auscultation) rather than open to air, isolating laryngeal vibrations from ambient room noise.

---
### Schematic & Mechanical Enclosure

![KiCad Schematic](docs/schematic.png)

*Module-level KiCad 8 schematic (`kicad/swallow_logger.kicad_sch`) detailing power management, battery voltage sensing, and synchronized sensor buses.*

![CAD Enclosure](docs/cad-enclosure.png)

*Parametric OpenSCAD enclosure (`cad/swallow_logger.scad`) separating the lightweight skin-contact acoustic/IMU head from the chest-worn battery and MCU unit.*


---

## Firmware & Binary Data Format (`SWLG`)

The firmware in [firmware/swallow_logger/](firmware/swallow_logger/) (targeting `arduino-esp32 >= 3.0.0`) decouples sensor acquisition from SD card writes using FreeRTOS tasks and a ring buffer.

- **`REC` Button:** Starts or stops a logging session cleanly, flushing buffers and writing final telemetry.
- **`MARK` Button:** Inserts a timestamped ground-truth marker while recording is active.

### Binary File Specification
All multi-byte fields are **little-endian**. Each file begins with a **20-byte header** (`SWLG` magic bytes, format version, audio sample rate, accelerometer rate, and dynamic range), followed by variable-length packets prefixed by a **15-byte packet header** (`type`, `payload_length`, `timestamp_us`, `sample_index`):

| Packet Type | Payload Content |
| :--- | :--- |
| `1` | Audio frame (`int32` PCM samples) |
| `2` | Accelerometer frame (`int16` x, y, z samples) |
| `3` | `MARK` button event |
| `4` | Battery voltage telemetry (`mV`) |
| `5` | Recording session start metadata |
| `6` | Session summary (`dropped_audio_blocks`, `dropped_accel_blocks`, `fifo_overflows`) |

---

## Signal Processing & Analysis Pipeline

Install dependencies and run the analysis script on a binary log:

```bash
pip install -r tools/requirements.txt
python tools/read_log.py rec_0001.bin --threshold 8.0
```

*Optional flags:* `--threshold <k>` adjusts detection sensitivity (MAD multiplier); `--raw` exports synchronized `.wav` audio and `.csv` accelerometer traces.

### Detection Workflow
1. **Chunked Streaming:** Reads multi-hour binary logs in blocks to maintain a low memory footprint.
2. **Band-Pass Filtering & RMS Envelopes:** Filters accelerometer data (`20–300 Hz`) and audio (`100–2000 Hz`), computing RMS energy in `0.1 s` windows.
3. **Adaptive Thresholding:** Computes a night-specific threshold using $\text{Median} + k \times \text{MAD}$ (Median Absolute Deviation) to accommodate inter-individual anatomy and sensor coupling differences.
4. **Cross-Modal & Postural Filtering:** Merges adjacent threshold crossings and evaluates two context flags:
   - `audio_support`: Concurrent acoustic energy rise confirming mechanical vibration.
   - `during_movement`: Neck tilt change `> 20°` within a `2 s` window, flagging gross head turns on a pillow.

### Generated Outputs
- `<name>_candidates.csv` — Start/end timestamps, peak vibration ($g$), threshold ratio, `audio_support`, and `during_movement` flags.
- `<name>_events.csv` — Timestamps of manual `MARK` button presses.
- `<name>_overview.png` — Multi-panel timeline showing acoustic energy, laryngeal vibration, neck tilt angle, and detected candidates.

### Synthetic Pipeline Verification
You can generate a synthetic overnight test log (containing simulated swallows, a cough event, and a head turn) to verify the end-to-end analysis pipeline:

```bash
python tools/make_fake_log.py fake_0001.bin
python tools/read_log.py fake_0001.bin
```

![Synthetic Verification Output](docs/example-synthetic.png)  
*(Green: isolated candidate swallow; Orange: event flagged during head movement; Dashed lines: `MARK` ground-truth events.)*

---

## Current Verification Status

| Subsystem | Status | Notes |
| :--- | :--- | :--- |
| **System Architecture & BOM** | Completed | Module-level KiCad schematic and power/logic level design finalized |
| **Firmware (`SWLG` Logger)** | Syntactically verified | Dual-task FreeRTOS ring-buffer architecture ready for hardware bring-up |
| **Analysis Pipeline (`read_log.py`)** | Verified on synthetic data | Confirmed adaptive MAD thresholding and IMU tilt artifact rejection |
| **Bench & Overnight Validation** | Next milestone | Hardware assembly, battery runtime profiling, and healthy volunteer sleep recordings |

---

## Citation & Licensing

If you use this hardware architecture, binary format, or analysis code in your work, please cite it using [CITATION.cff](CITATION.cff).

- **Software & Firmware:** Licensed under the [MIT License](LICENSE).
- **Hardware & Schematics:** Licensed under [CERN-OHL-P-2.0](LICENSE-HARDWARE).
- **Background & Literature:** See [docs/related-work.md](docs/related-work.md).

**Author:** Iaroslav Tuktarev  
**Supervisor:** Prof. Longteng Yu (Beihang University, Hangzhou International Innovation Institute)

Author: Iaroslav Tuktarev. Supervisor: Longteng Yu. Issues and suggestions are welcome, especially from people who have worked with neck sensors or with patients on the neurology side.
