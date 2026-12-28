"""Offline Studio boundaries and review of untrusted, data-only receipts."""

import json
from types import SimpleNamespace

import pytest
from scripts import review_studio as review, studio


def headers():
    return {
        "Host": "127.0.0.1:8920",
        "Origin": "http://127.0.0.1:8920",
        "Sec-Fetch-Site": "same-origin",
        "Content-Type": "application/octet-stream",
        "Content-Length": "65536",
        "X-OFB-Studio": studio.RUNTIME,
    }


@pytest.mark.parametrize(
    "key,value",
    [
        ("Origin", "https://example.org"),
        ("Host", "other.example:8920"),
        ("Sec-Fetch-Site", "same-site"),
        ("X-OFB-Studio", "stale"),
        ("Content-Type", "text/plain"),
        ("Content-Length", "65537"),
        ("Content-Length", "0"),
        ("Transfer-Encoding", "chunked"),
    ],
)
def test_local_requests_are_bounded_and_same_origin(key, value):
    h = headers()
    assert studio.request_size("/prepare/rust", h, 8920) == 65536
    h[key] = value
    with pytest.raises(ValueError):
        studio.request_size("/prepare/rust", h, 8920)


def test_worker_receives_no_mount_or_shell_input(monkeypatch):
    code = b"def reset(): pass"

    def run(cmd, *, input, capture_output, timeout):
        assert input[4:] == code
        assert code.decode() not in " ".join(cmd)
        assert "--read-only" in cmd and "--pull=never" in cmd
        assert "-v" not in cmd and "--mount" not in cmd
        assert cmd[cmd.index("--network") + 1] == "none"
        assert cmd[cmd.index("--user") + 1] == "65534:65534"
        assert timeout <= 30 and capture_output
        return SimpleNamespace(stdout=b"", returncode=0)

    monkeypatch.setattr(studio.subprocess, "run", run)
    assert studio.tool("/prepare/python", code) == b""
    with pytest.raises(ValueError):
        studio.tool("/evaluate/python", code)
    with pytest.raises(ValueError):
        studio.request_size("/prepare/unknown", headers(), 8920)


def test_handle_bad_tool_output_and_unavailable_compiler(monkeypatch):
    def fail(*args, **kwargs):
        return SimpleNamespace(stdout=b"invalid", returncode=0)

    monkeypatch.setattr(studio.subprocess, "run", fail)
    with pytest.raises(ValueError, match="Wasm"):
        studio.tool("/prepare/cpp", b"x")
    with pytest.raises(ValueError, match="8001"):
        studio.tool("/evaluate/python", b"x" + bytes(8001 * 8))
    monkeypatch.setattr(studio.shutil, "which", lambda _: None)
    monkeypatch.setattr("sys.argv", ["studio"])
    with pytest.raises(SystemExit):
        studio.main()


@pytest.fixture
def example():
    label = "research-worker.1234567890abcdef.js"
    manifest = {
        "assets": [label],
        "studies": {"panel-web-v1": "a" * 64},
        "studio_runtime": "b" * 64,
        "studio_sha256": "c" * 64,
    }
    plan = {
        "protocol": "panel-web-v1",
        "engine": "a" * 64,
        "pyodide": "0.29.3",
        "worker": label,
        "conditions": ["F34"],
        "blocks": 1,
        "methods": [*review.CONTROLS, "Python-v1"],
        "candidate": "d" * 64,
        "studio": {
            "language": "python",
            "review": "unverified",
            "source_sha256": "d" * 64,
            "runtime_sha256": "b" * 64,
            "studio_sha256": "c" * 64,
        },
    }
    row = {"case": "F34", "block": 0, "input_sha256": "e" * 64, "failures": []}
    for key, n in review.WINDOWS.items():
        row[key] = {"shared_samples": n, "rmse_mhz": [0.1] * 17}
    return {"schema": "ofb-studio-review-v1", "plan": plan, "records": [row]}, manifest


def test_complete_but_untrusted(example, tmp_path):
    obj, known = example
    path = tmp_path / "review.json"
    path.write_text(json.dumps(obj), encoding="utf8")
    _, report = review.read(path, known)
    assert report["status"] == "unverified"
    assert report["eligible_post"] == 1
    obj["records"][0]["post"]["shared_samples"] = 4750
    assert review.inspect(obj, known)["eligible_post"] == 1
    obj["records"][0]["post"] = {"shared_samples": 4749, "rmse_mhz": [None] * 17}
    assert review.inspect(obj, known)["eligible_post"] == 0
    path.write_text('{"a":1,"a":2}', encoding="utf8")
    with pytest.raises(ValueError, match="Duplicate"):
        review.read(path, known)


@pytest.mark.parametrize(
    "change",
    [
        lambda obj: obj["records"].clear(),
        lambda obj: obj["plan"].update(engine="f" * 64),
        lambda obj: obj["plan"].update(candidate="f" * 64),
        lambda obj: obj["plan"]["studio"].update(review="verified"),
        lambda obj: obj["plan"].update(source="private"),
        lambda obj: obj["records"][0].update(block=False),
        lambda obj: obj["records"][0].update(case="F99"),
        lambda obj: obj["records"][0].update(plot={}),
        lambda obj: obj["records"][0].update(failures=["Python-v1"]),
        lambda obj: obj["records"][0]["post"].update(shared_samples=4749),
        lambda obj: obj["records"][0]["late"].update(shared_samples=1950),
        lambda obj: obj["records"][0]["post"].update(rmse_mhz=[float("nan")] * 17),
    ],
)
def test_reject_changed_receipts(change, example):
    obj, known = example
    change(obj)
    with pytest.raises(ValueError):
        review.inspect(obj, known)


@pytest.mark.parametrize("lang", ["rust", "cpp", "python"])
def test_static_review_uses_its_own_protocol(lang, example):
    obj, known = example
    plan = obj["plan"]
    plan["studio"]["language"] = lang
    if lang != "python":
        plan["methods"][-1] = "Wasm-v1"
        plan["candidate"] = "f" * 64
    known["browser_runtime"] = {
        "example": {"sha256": "f" * 64, "source_sha256": "d" * 64},
    }
    with pytest.raises(ValueError, match="simulator"):
        review.inspect(obj, known)
    plan["simulator"] = known["studio_runtime"]
    with pytest.raises(ValueError, match="protocol"):
        review.inspect(obj, known)
    plan["protocol"] = "studio-web-v1"
    assert review.inspect(obj, known)["status"] == "unverified"
    if lang == "rust":
        plan["candidate"] = "a" * 64
        with pytest.raises(ValueError, match="Rust example"):
            review.inspect(obj, known)
    plan["simulator"] = "e" * 64
    with pytest.raises(ValueError, match="simulator"):
        review.inspect(obj, known)


def test_browser_interpreter_rejects_unknown_build():
    from scripts.browser_studio import interpreter

    with pytest.raises(ValueError, match="Unexpected Python"):
        interpreter(bytes(15_000))


@pytest.mark.parametrize(
    "source",
    ["pass", "def step(v,t): return 60", "step=1; reset=1"],
)
def test_python_preparation_rejects_missing_entry_points(source, monkeypatch):
    import io
    import sys

    from scripts import studio_guest

    code = source.encode()
    monkeypatch.setattr(
        sys,
        "stdin",
        SimpleNamespace(buffer=io.BytesIO(len(code).to_bytes(4, "little") + code)),
    )
    monkeypatch.setattr(sys, "argv", ["guest", "check"])
    with pytest.raises(ValueError, match="Define reset"):
        studio_guest.main()


def test_python_guest_keeps_prints_out_of_binary_trace(monkeypatch):
    import io
    import struct
    import sys

    from scripts import studio_guest

    code = b"def reset(): print('reset')\ndef step(v,t): print(t); return v + 50.0"
    raw = len(code).to_bytes(4, "little") + code + struct.pack("<d", 1.0) * 8001
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=out))
    monkeypatch.setattr(sys, "argv", ["guest", "run"])
    studio_guest.main()
    assert out.getvalue() == struct.pack("<d", 51.0) * 8001
