"""The IEEE 13-bus snapshots must always use the same reviewed DSS input bytes."""

from email.message import Message
from hashlib import sha256
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from scripts import ieee13_case as case

REPO = "dss-extensions/electricdss-tst"
REV = "d" * 40
NAME = f"{case.ROOT}/IEEE13Nodeckt.dss"
DATA = b"example\r\n"
DIGEST = sha256(DATA).hexdigest()


def _http(code: int) -> HTTPError:
    return HTTPError("https://raw.githubusercontent.com", code, "test", Message(), None)


@pytest.fixture()
def network(monkeypatch: pytest.MonkeyPatch) -> Mock:
    send = Mock()
    monkeypatch.setattr(case, "urlopen", send)
    monkeypatch.setattr(case.time, "sleep", Mock())
    return send


def test_primary_success(network: Mock) -> None:
    network.return_value = BytesIO(DATA)
    assert case.acquire(NAME, DIGEST, REV) == DATA
    network.assert_called_once()
    request = network.call_args.args[0]
    assert request.full_url == f"https://raw.githubusercontent.com/{REPO}/{REV}/{NAME}"


@pytest.mark.parametrize(
    "failure",
    [_http(503), _http(408), _http(429), TimeoutError()],
)
def test_transient_failure_uses_identical_ref_and_filename(
    network: Mock,
    failure: OSError,
) -> None:
    network.side_effect = [failure, BytesIO(DATA)]
    assert case.acquire(NAME, DIGEST, REV) == DATA
    assert network.call_count == 2
    fallback = network.call_args.args[0]
    assert fallback.full_url == (
        f"https://api.github.com/repos/{REPO}/contents/{NAME}?ref={REV}"
    )
    assert fallback.get_header("Accept") == "application/vnd.github.raw+json"
    for call in network.call_args_list:
        assert not call.args[0].has_header("Authorization")
        assert 0 < call.kwargs["timeout"] <= 15


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_permanent_failures_stop(network: Mock, status: int) -> None:
    network.side_effect = _http(status)
    with pytest.raises(HTTPError):
        case.acquire(NAME, DIGEST, REV)
    network.assert_called_once()


def test_retries_are_bounded(network: Mock) -> None:
    network.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        case.acquire(NAME, DIGEST, REV)
    assert network.call_count == 3
    assert (
        network.call_args_list[0].args[0].full_url == network.call_args.args[0].full_url
    )


@pytest.mark.parametrize("bad", [b"", DATA[:-1], b"bad", b"x" * (128 * 1024 + 1)])
@pytest.mark.parametrize("fallback", [True, False])
def test_bad_bytes_are_fatal(network: Mock, bad: bytes, fallback: bool) -> None:
    network.side_effect = ([_http(503)] if fallback else []) + [BytesIO(bad)]
    # Even a matching digest for the first 128 KiB must not accept an oversized file.
    expected = sha256(bad[:-1]).hexdigest() if len(bad) > 128 * 1024 else DIGEST
    with pytest.raises(ValueError):
        case.acquire(NAME, expected, REV)
    assert network.call_count == 1 + int(fallback)


@pytest.mark.parametrize(
    "name,revision,digest",
    [
        (NAME, "main", DIGEST),
        (NAME, REV, "not-a-digest"),
        ("../License.txt", REV, DIGEST),
        (case.ROOT + "/../other", REV, DIGEST),
        (NAME + "?ref=main", REV, DIGEST),
        (case.ROOT + "/%2e%2e/other", REV, DIGEST),
    ],
)
def test_untrusted_inputs_do_not_connect(
    network: Mock,
    name: str,
    revision: str,
    digest: str,
) -> None:
    with pytest.raises(ValueError):
        case.acquire(name, digest, revision)
    network.assert_not_called()
