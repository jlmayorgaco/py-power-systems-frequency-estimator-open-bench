"""Check public HTTPS links in the guide, with retries for transient failures."""

from __future__ import annotations

from pathlib import Path
import re
import time
from urllib.request import Request, urlopen


def verify(url: str) -> None:
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "OpenFreqBench-guide-check"})
            with urlopen(request, timeout=15) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                response.read(1)
            return
        except OSError as exc:
            if attempt == 2:
                raise RuntimeError(f"Broken documentation link {url}: {exc}") from exc
            time.sleep(2**attempt)


if __name__ == "__main__":
    urls = {
        url
        for path in Path("docs/guide").rglob("*.md")
        for url in re.findall(
            r"\]\((https://[^)\s]+)\)",
            path.read_text(encoding="utf-8"),
        )
    }
    for url in sorted(urls):
        print(url, flush=True)
        verify(url)
