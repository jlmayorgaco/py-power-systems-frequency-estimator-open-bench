"""Optional estimator complexity metadata registry and documentation export."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, Literal

ExpectedComplexity = Literal["O(1)", "O(N)", "O(N log N)", "O(N^2)", "unknown"]


@dataclass(frozen=True)
class EstimatorComplexityMetadata:
    estimator: str
    expected_complexity: ExpectedComplexity | None = None

    def as_dict(self) -> dict[str, str | None]:
        return asdict(self)


def collect_complexity_metadata(
    estimators: Iterable[type[Any]],
) -> tuple[EstimatorComplexityMetadata, ...]:
    """Read optional class attributes without modifying estimator classes."""
    rows: list[EstimatorComplexityMetadata] = []
    seen: set[str] = set()
    for estimator in estimators:
        name = getattr(estimator, "name", None) or estimator.__name__
        if not isinstance(name, str) or not name:
            raise ValueError("estimator class must expose a nonempty name")
        if name in seen:
            raise ValueError(f"duplicate estimator metadata name: {name}")
        seen.add(name)
        value = getattr(estimator, "expected_complexity", None)
        if value is not None and value not in (
            "O(1)",
            "O(N)",
            "O(N log N)",
            "O(N^2)",
            "unknown",
        ):
            raise ValueError(f"unsupported expected_complexity on {name}: {value!r}")
        rows.append(EstimatorComplexityMetadata(name, value))
    return tuple(sorted(rows, key=lambda row: row.estimator))


def complexity_appendix(estimators: Iterable[type[Any]]) -> str:
    """Render a stable Markdown appendix suitable for a methods document."""
    rows = collect_complexity_metadata(estimators)
    lines = ["| Estimator | Expected complexity |", "| --- | --- |"]
    for row in rows:
        name = row.estimator.replace("|", "\\|")
        lines.append(
            f"| {name} | {row.expected_complexity or 'unspecified'} |",
        )
    return "\n".join(lines)
