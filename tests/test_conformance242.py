from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.conformance242 import fixtures, validate_input


def leb(n):
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def section(k, data):
    return bytes([k]) + leb(len(data)) + data


def module(loop=False):
    types = bytes([3, 0x60, 0, 1, 0x7F, 0x60, 0, 0, 0x60, 2, 0x7C, 0x7C, 1, 0x7C])
    exports = bytearray([3])
    for i, name in enumerate((b"version", b"reset", b"step")):
        exports += leb(len(name)) + name + bytes([0, i])
    bodies = [bytes([0, 0x41, 1, 0x0B]), bytes([0, 0x0B])]
    body = bytes([0, 0x03, 0x40, 0x0C, 0, 0x0B, 0x44]) + bytes(8) + bytes([0x0B])
    if not loop:
        body = bytes([0, 0x44]) + bytes(8) + bytes([0x0B])
    bodies.append(body)
    code = bytes([3]) + b"".join(leb(len(b)) + b for b in bodies)
    return (
        b"\0asm\x01\0\0\0"
        + section(1, types)
        + section(3, bytes([3, 0, 1, 2]))
        + section(7, exports)
        + section(10, code)
    )


def node_run(tmp_path, data, expression, timeout=5):
    if not shutil.which("node"):
        pytest.skip("Node required")
    wasm = tmp_path / "test.wasm"
    wasm.write_bytes(data)
    script = Path(__file__).resolve().parents[1] / "web/lab/candidate.js"
    js = """
    require(process.argv[1]);
    createCandidate(require('fs').readFileSync(process.argv[2]))
      .then(c => { EXPRESSION })
      .catch(e => { console.error(e.message); process.exit(2); });
    """.replace(
        "EXPRESSION",
        expression,
    )
    return subprocess.run(
        ["node", "-e", js, str(script), str(wasm)],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_dimensions_and_fixture_causality():
    for record in fixtures().values():
        validate_input(record)
    with pytest.raises(ValueError):
        validate_input({"time": [0], "voltage": [1, 2]})


def test_wasm_reset_and_import_rejection(tmp_path):
    result = node_run(
        tmp_path,
        module(),
        "c.reset(); console.log(c.step(1,0), Number.isNaN(c.step(1,0)));",
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "0 true"
    imported = b"\0asm\x01\0\0\0" + section(2, bytes([1, 0, 0, 0, 0]))
    rejected = node_run(tmp_path, imported, "")
    assert rejected.returncode != 0
    assert "Unsupported candidate Wasm" in rejected.stderr


def test_unbounded_memory_rejected(tmp_path):
    data = b"\0asm\x01\0\0\0" + section(5, bytes([1, 0, 1]))
    assert node_run(tmp_path, data, "").returncode != 0


def test_infinite_candidate_is_terminated_by_host(tmp_path):
    # This is a valid candidate whose exported step function loops forever;
    # the timeout applies to actual untrusted Wasm execution in a child process.
    with pytest.raises(subprocess.TimeoutExpired) as expired:
        node_run(tmp_path, module(loop=True), "c.step(1,0)", timeout=1)
    assert expired.value.timeout == 1
