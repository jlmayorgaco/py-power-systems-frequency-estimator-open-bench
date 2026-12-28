"""WASI and container entry point for trusted local Python methods. No reference data."""

import contextlib
import io
import math
import struct
import sys


class _DiscardOutput(io.TextIOBase):
    """Ignore method print calls without retaining a growing debug buffer."""

    def writable(self):
        return True

    def write(self, text):
        return len(text)


def main():
    raw = sys.stdin.buffer
    size = int.from_bytes(raw.read(4), "little")
    source = raw.read(size).decode("utf-8")
    compiled = compile(source, "method.py", "exec")
    namespace = {"__name__": "method"}
    with contextlib.redirect_stdout(_DiscardOutput()):
        exec(compiled, namespace)
        if not all(callable(namespace.get(name)) for name in ("reset", "step")):
            raise ValueError("Define reset() and step(voltage, seconds)")
        if sys.argv[1] == "check":
            return
        namespace["reset"]()
        step = namespace["step"]
        outputs = bytearray()
        for i in range(8001):
            (v,) = struct.unpack("<d", raw.read(8))
            value = step(v, i / 10000.0)
            if type(value) not in (int, float) or abs(value) > 1e6 or math.isinf(value):
                raise ValueError("Return a frequency in Hz or math.nan")
            outputs.extend(struct.pack("<d", value))
    sys.stdout.buffer.write(outputs)


if __name__ == "__main__":
    main()
