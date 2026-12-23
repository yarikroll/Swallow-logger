# Mark 1 build guide

This is a hand-wired, module-level research prototype. It is not a PCB fabrication package, and the CAD enclosure has not been printed or fit-validated. Read the [BOM](../BOM.csv), [schematic](../kicad/swallow_logger.kicad_sch), and [CAD notes](../cad/README.md) first.

> [!WARNING]
> This project is not a medical device. Do not wear it while charging or connected to USB, including a computer. Use a neck strap that releases easily. Disconnect the Li-Po before flashing over USB, and do not connect the battery directly to the ESP32-S3 5 V pin.

## 1. Gather and inspect parts

Use the modules in the BOM and check their silkscreen before wiring: breakout pin orders vary. The microSD board must tolerate the 5 V supply and provide appropriate logic-level conversion for the ESP32-S3's 3.3 V signals. Use a protected 1-cell Li-Po/TP4056 module as specified in the BOM. Keep the battery and heavier electronics off the neck.

The firmware uses a 2 MiB ring buffer in PSRAM when available. Without PSRAM it falls back to a 96 KiB internal-memory ring buffer and prints a warning that this is about 1.5 seconds of audio buffering. The BOM's ESP32-S3 board selection should therefore include PSRAM where possible; this is not a claim about recording reliability.

The design files disagree about the optional real-time clock and one capacitor: firmware probes for a DS3231 at I2C address `0x68`, and the CAD notes mention one, but neither the BOM nor the KiCad schematic includes it. The BOM lists a 100 nF `C3` across the lower battery-divider resistor, but the schematic does not show `C3`. Neither is needed to compile the firmware; resolve these design omissions before treating the schematic/BOM as a complete build list.

## 2. Wire the signal and control modules

GPIO assignments below come from the firmware constants and were checked against the net labels in the KiCad schematic. Connect all module grounds together.

| Module / signal | ESP32-S3 connection | Notes |
|---|---|---|
| REC button | GPIO 1 to GND | Firmware enables the internal pull-up; button press is active-low. Short press starts, hold 1.5 s stops. |
| MARK button | GPIO 2 to GND | Active-low; a press is recorded only during a session. |
| INMP441 `VDD`, `GND`, `L/R` | 3V3, GND, GND | `L/R` is grounded for the left I2S slot, matching firmware configuration. |
| INMP441 `SCK`, `WS`, `SD` | GPIO 4, GPIO 5, GPIO 6 | Firmware names these I2S BCLK, WS, and DIN respectively. |
| LIS2DW12 `VCC`, `GND` | 3V3, GND | Use a 3.3 V-compatible breakout. |
| LIS2DW12 `CS`, `SDO` | 3V3, GND | Selects I2C mode and address `0x18`; firmware also probes `0x19`. Confirm the breakout's required strap levels. |
| LIS2DW12 `SCL`, `SDA` | GPIO 9, GPIO 8 | Shared I2C bus; firmware initializes it at 400 kHz. |
| LIS2DW12 `INT1` | GPIO 7 net in schematic | The firmware defines this pin but does not configure or use it; FIFO is polled. The interrupt wire is not needed by the current code. |
| microSD `CS`, `MOSI`, `SCK`, `MISO` | GPIO 10, GPIO 11, GPIO 12, GPIO 13 | SPI; firmware uses 10 MHz. |
| microSD `VCC`, `GND` | +5 V, GND | Use the level-shifted 5 V module specified in the BOM. |
| Battery divider midpoint | GPIO 14 | Firmware doubles the ADC millivolt reading; see the divider in the schematic. |
| Status LED drive | GPIO 15 through 330 Ω resistor to LED, then GND | Follow the polarity shown in the schematic. |

The sensor modules use 3.3 V. The microSD module and ESP32-S3 board's 5 V input use the regulated boost output. Do not connect a 5 V signal to an ESP32-S3 GPIO.

## Acoustic chamber

The INMP441 is an air microphone. The design intent is to place it behind a small, sealed cavity pressed gently against the skin, rather than leave it open to room air. The current CAD defaults use a roughly 20 mm opening, 4 mm cone depth, and 3 mm port, with a soft ring at the skin-facing rim. These dimensions and the acoustic response are design intent only; the enclosure has not been printed or measured.

1. Fit the INMP441 breakout in its pocket with its acoustic port aligned to the chamber's short port.
2. Place the approximately 0.5 mm gasket between the microphone board and housing; keep its small opening clear and seal gaps around the board.
3. Fit the soft ring at the skin-facing rim so the cavity can seal gently against skin without blocking its opening.
4. Fix the LIS2DW12 to the solid contact area of the sensor head, about 20 mm below the microphone cavity in the current CAD layout.

See [cad/README.md](../cad/README.md) for the chamber drawing and fit notes.

## 3. Set up the power converter

With the battery and ESP32-S3 disconnected, connect the protected battery output to the MT3608 input through the power switch, as shown in the schematic. Connect the battery to the TP4056 module's `B+`/`B-` pads and use its protected `OUT+`/`OUT-` pads for the load.

1. Leave the ESP32-S3 and microSD module disconnected from the boost output.
2. Power the converter from its protected battery output.
3. Measure the boost output with a multimeter and adjust it to **5.0 V**.
4. Turn power off, secure the adjustment trimmer, and re-check the output.
5. Connect regulated +5 V to the ESP32-S3 5 V input and the microSD module's 5 V input; connect grounds.

Do not charge the battery while the device is being worn. Disconnect the device from USB during wear.

## 4. Prepare the card and flash firmware

Format a microSD card as FAT32. Before flashing, switch off and disconnect the battery. Install Arduino CLI and the Espressif Arduino core version 3.x, then compile for the ESP32-S3:

```bash
arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core install esp32:esp32@3.0.7
mkdir -p build/swallow_logger
cp firmware/swallow_logger.ino build/swallow_logger/swallow_logger.ino
arduino-cli compile --fqbn esp32:esp32:esp32s3 build/swallow_logger
arduino-cli upload --fqbn esp32:esp32:esp32s3 -p <PORT> build/swallow_logger
```

Replace `<PORT>` with the serial port for the board. Open a serial monitor at 115200 baud. With the card inserted and the battery disconnected, connect USB for flashing/serial setup; disconnect USB before any wear.

If a DS3231 is fitted separately on the shared I2C bus, the firmware can use it for an absolute UTC start time. It is optional and is not included in the documented BOM/schematic. Without a valid RTC, files still have relative times and report an absolute epoch of zero. The firmware's serial clock command is `T YYYY MM DD hh mm ss` in UTC.

## 5. Make a first recording

1. Turn the power switch off and insert the FAT32 card.
2. Power the device. Check the serial monitor for `Ready. Short press REC to start, hold REC 1.5 s to stop.` If an initialization error appears, use the troubleshooting table below.
3. Short-press REC. The firmware creates the next available `rec_####.bin` file. A MARK press during recording writes a marker.
4. Hold REC for at least 1.5 seconds to stop. Wait for the `Stopped.` serial message before switching off or removing the card.
5. Copy the file to a computer and analyze it:

   ```bash
   python -m pip install -r tools/requirements.txt
   python tools/read_log.py rec_0001.bin
   ```

   The reader writes `<stem>_candidates.csv`, `<stem>_events.csv`, and `<stem>_overview.png`. See [FORMAT.md](FORMAT.md) and [ANALYSIS.md](ANALYSIS.md).

Do not interpret candidate events as confirmed swallows. This first recording checks file creation and software flow only; it is not evidence of overnight reliability or clinical validity.

## Troubleshooting

| Serial message / symptom | Check |
|---|---|
| `ERROR: no microSD card found` | Card is inserted and FAT32; module has correct 5 V supply, SPI wiring (GPIO 10–13), and common ground. |
| `ERROR: LIS2DW12 not answering` | 3.3 V and GND; SDA GPIO 8, SCL GPIO 9; breakout in I2C mode; address is `0x18` or `0x19`. |
| `ERROR: I2S failed to start` | INMP441 supply/ground, left/right selection, and GPIO 4/5/6 wiring. |
| No `Ready.` line or repeated LED error blink | Read the preceding serial error; check power rails and module wiring before reconnecting the battery. |
| `WARNING: clock not set, absolute time = 0` | Expected without a valid DS3231. Relative recording timestamps still work. |
| `SD write failed` / `SD card not available` | Stop safely if possible, check the card/module and power supply, and preserve the log even if it is incomplete. |
| No file after pressing REC | Confirm `Ready.` appeared, the card is writable, and the press is a short press rather than a hold. |
