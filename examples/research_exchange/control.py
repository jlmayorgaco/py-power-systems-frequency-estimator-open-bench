"""Rising-crossing control. Input and output filenames are positional."""

import csv
import hashlib
from pathlib import Path
import sys

with open(sys.argv[1], newline="", encoding="utf-8") as stream:
    reader = csv.reader(stream)
    if next(reader) != ["time_s", "voltage_pu"]:
        raise ValueError("header")
    samples = [(float(t), float(v)) for t, v in reader]
previous = None
crossing = None
frequency = None
with open(sys.argv[2], "w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(
        ["ofb-exchange-v1", hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()],
    )
    writer.writerow(["time_s", "frequency_hz", "valid"])
    for i, (t, v) in enumerate(samples):
        if previous is not None:
            pt, pv = previous
            if pv <= 0 < v:
                current = pt + (-pv / (v - pv)) * (t - pt)
                if crossing is not None:
                    frequency = 1 / (current - crossing)
                crossing = current
        previous = t, v
        valid = frequency is not None and i % 97 != 0
        writer.writerow([repr(t), repr(frequency) if valid else "", int(valid)])
