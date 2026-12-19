import pytest
from scripts.cycle260 import METHODS, CrossingStream, score, signal


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("fs", [10000, 12000])
def test_chunk_reset(method, fs):
    v, _, _, _ = signal("jump91", fs, 60)
    stream = CrossingStream(method, fs)
    full = stream.block(v)
    events = stream.events.copy()
    stream.reset()
    parts = stream.block(v[:13]) + stream.block(v[13:2021]) + stream.block(v[2021:])
    assert parts == full
    assert stream.events == events
    stream.reset()
    assert stream.events == []
    assert stream.update(1) == (None, False, False)


@pytest.mark.parametrize("fs", [10000, 12000])
def test_limit_equality_and_overlimit(fs):
    for target in (79.9, 80, 80.1):
        v, ref, roots, onset = signal(f"step:{target}", fs, 60)
        model = CrossingStream("alternating260", fs)
        trace = model.block(v)
        tail = [e for e in model.events if e["index"] > onset + fs * 0.05]
        if target <= 80:
            assert trace[-1][1]
            assert any(e["decision"] == "fresh" for e in tail)
        else:
            assert not trace[-1][1]
            assert all(e["decision"] != "fresh" for e in tail)
        _, stats = score(model.events, trace, roots, ref, fs, "alternating260", onset)
        assert stats["misses"] >= 0


def test_spacing_alias_and_independent_roots():
    v, _, roots, onset = signal("step:80.1", 10000, 60)
    model = CrossingStream("spacing", 10000)
    trace = model.block(v)
    assert trace[-1][0] == pytest.approx(40.05, abs=0.001)
    assert any(r > onset for r, _ in roots)
