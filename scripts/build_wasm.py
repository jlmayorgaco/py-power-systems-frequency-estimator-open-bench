"""Compile the auditable phase kernel and embed it in the offline guide."""

from __future__ import annotations

import argparse
import base64
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "native/phase.wat"
SCRIPT = ROOT / "docs/guide/assets/lab.js"
EMBED = re.compile(r'(?<=const KERNEL_B64 = ")[^"]+(?=")')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wabt-bin",
        type=Path,
        help="Path to the WABT Node.js wat2wasm script",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check the embedded bytes without writing",
    )
    args = parser.parse_args()
    if args.wabt_bin:
        command = ["node", str(args.wabt_bin)]
    else:
        executable = shutil.which("wat2wasm")
        if not executable:
            parser.error("Install WABT or provide --wabt-bin")
        command = [executable]
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "phase.wasm"
        subprocess.run([*command, str(SOURCE), "-o", str(output)], check=True)
        encoded = base64.b64encode(output.read_bytes()).decode("ascii")
    source = SCRIPT.read_text(encoding="utf-8")
    match = EMBED.search(source)
    if not match:
        parser.error("Embedded kernel marker not found")
    if args.check:
        if match[0] != encoded:
            parser.exit(1, "Embedded kernel differs from compiled source\n")
        print("Embedded kernel matches WAT")
    else:
        SCRIPT.write_text(EMBED.sub(encoded, source, count=1), encoding="utf-8")
        print(f"Embedded {len(base64.b64decode(encoded))} WebAssembly bytes")


if __name__ == "__main__":
    main()
