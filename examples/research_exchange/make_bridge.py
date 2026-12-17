"""Create a private, pinned bridge; never overwrite an existing file."""

import argparse
from pathlib import Path

from bridge import digest

parser = argparse.ArgumentParser()
parser.add_argument("--kind", choices=["python", "julia", "native"], required=True)
parser.add_argument("--executable", type=Path, required=True)
parser.add_argument("--algorithm", type=Path)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--timeout", type=float, default=30)
args = parser.parse_args()
if not 0 < args.timeout < float("inf"):
    parser.error("timeout must be positive and finite")
if (args.kind == "native") != (args.algorithm is None):
    parser.error("provide an algorithm file for Python or Julia only")
exe = args.executable.resolve(strict=True)
if not exe.is_file():
    parser.error("executable must be a file")
config = dict(
    kind=args.kind,
    executable=str(exe),
    executable_sha256=digest(exe),
    timeout_s=args.timeout,
)
if args.algorithm:
    algorithm = args.algorithm.resolve(strict=True)
    if not algorithm.is_file():
        parser.error("algorithm must be a file")
    config.update(algorithm=str(algorithm), algorithm_sha256=digest(algorithm))
source = Path(__file__).with_name("bridge.py").read_text(encoding="utf-8-sig")
marker = "CONFIG = None  # Replaced by make_bridge.py in the private generated copy."
if source.count(marker) != 1:
    raise ValueError("Bridge template marker missing")
with args.output.open("x", encoding="utf-8", newline="\n") as stream:
    stream.write(source.replace(marker, "CONFIG = " + repr(config)))
