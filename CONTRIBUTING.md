# Contributing

Thank you for helping improve swallow-logger. It is an early research prototype, so accuracy, hardware reliability, safety, and clinical use must not be presented as established unless supported by evidence.

## Before opening an issue or pull request

- Search existing issues and discussions for the same question.
- For a hardware report, include the exact board/module, Arduino-ESP32 core version, microSD card make/capacity/format, and relevant serial output.
- For analysis reports, include the command used and a small synthetic or de-identified example where possible. Do not upload identifiable or private sleep audio.
- Keep firmware behavior changes separate from documentation/presentation work when practical, and describe how each change was checked.
- Do not claim human testing, diagnostic performance, battery life, or validation without supporting evidence and appropriate approvals.

## Local checks

Install the requirements and run the synthetic pipeline:

```bash
python -m pip install -r tools/requirements.txt
python tools/make_fake_log.py /tmp/swallow-logger-test.bin
python tools/read_log.py /tmp/swallow-logger-test.bin
```

Compile the firmware for ESP32-S3 with Arduino-ESP32 3.x:

```bash
arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core install esp32:esp32@3.0.7
arduino-cli compile --fqbn esp32:esp32:esp32s3 firmware/swallow_logger.ino
```

The GitHub Actions workflow runs the synthetic pipeline and firmware compile. A successful compile is not a hardware test.

## Pull requests

Use the pull request template. Keep changes focused, update directly related documentation, and state what was and was not tested. Do not include real recordings, exported analysis data, secrets, or personal data.
