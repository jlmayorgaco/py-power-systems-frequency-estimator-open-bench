"""Boundaries for storage and offline re-evaluation."""

from collections.abc import Iterable, Iterator
from typing import Any, Protocol

from openfreqbench.application.paired import PairedTrial
from openfreqbench.application.spec import ExperimentSpec


class TraceStore(Protocol):
    def save(
        self,
        plan: ExperimentSpec,
        trials: Iterable[PairedTrial],
        provenance: dict[str, Any],
    ) -> None: ...

    def metadata(self) -> dict[str, Any]: ...

    def read(self) -> Iterator[PairedTrial]: ...

    def verify(self) -> int: ...
