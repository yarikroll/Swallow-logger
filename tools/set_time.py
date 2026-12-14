import sys
import time
from datetime import datetime, timezone

import serial

port = sys.argv[1] if len(sys.argv) > 1 else "COM3"

with serial.Serial(port, 115200, timeout=1) as s:
    time.sleep(2.5)
    s.reset_input_buffer()
    now = datetime.now(timezone.utc)
    line = f"T {now.year} {now.month} {now.day} {now.hour} {now.minute} {now.second}\n"
    s.write(line.encode())
    t_end = time.time() + 3
    while time.time() < t_end:
        reply = s.readline().decode(errors="replace").strip()
        if reply:
            print(reply)
            if reply.startswith(("Clock set", "Format", "Failed", "No DS3231", "Cannot")):
                break
