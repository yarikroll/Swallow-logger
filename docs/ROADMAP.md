# Research roadmap notes

The stages below preserve the original project directions. They are proposals, not funded work, verified requirements, or claims that testing has happened. Any future human research would need appropriate ethics review and partners before it begins.

| Version | Hardware and sensing direction | Analysis direction | Objective |
|---|---|---|---|
| Mark 1 (current prototype) | ESP32-S3, INMP441 at a nominal 16 kHz, LIS2DW12 at a nominal 800 Hz, module-level enclosure concept | SWLG logging and offline candidate detection with motion context | Investigate signal acquisition, data integrity, and motion artifacts during natural sleep; no such hardware or human validation is documented yet |
| Mark 2 (idea) | Compact custom PCB and a flexible laryngeal strain sensor in addition to audio and acceleration | Explore multi-channel artifact suppression and classification against an independent reference such as sEMG or PSG | Investigate event discrimination and confounds such as snoring, coughing, and head turns |
| Mark 3 (idea) | Ergonomic, skin-safe semi-rigid wearable enclosure and possible wireless telemetry | Explore on-device TinyML, event logging, and prolonged candidate-free interval notifications | Possible future research instrument; no clinical alerts, deployment, diagnostic use, or performance is claimed |

The clinical motivation and the limits of related systems are summarized in [related-work.md](related-work.md).
