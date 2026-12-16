# Contributing to OpenFreqBench

Read the [code of conduct](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/CODE_OF_CONDUCT.md) and [execution plan](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/docs/next/PLAN.md). Pick one issue and state the public behaviour you intend to change. Use synthetic examples for regression tests. Keep third-party recordings and personal identifiers out of the repository.

## Set up a checkout

Use Python 3.10 or newer in a fresh virtual environment. Activate it before running these commands from the repository root.

```sh
python -m pip install -e ".[dev]"
python -m pip install pre-commit
pre-commit install
python -m pytest tests/smoke
```

## Pull requests

1. Branch from the current integration branch. For the relaunch use `codex/openfreqbench-relaunch` and name your branch `feature/<issue>-<topic>` or `fix/<issue>-<topic>`.
2. Make one focused change. Add a positive control and a failure case. Record the input, seed, units and tolerance behind a changed result.
3. Run the checks below. Run `pre-commit run` on staged changes, review automated edits and stage the reviewed files again.
4. Push your branch to your fork. Open a draft pull request against the integration branch. Link the issue, describe the change in behaviour, list verification commands and attach a small reproducible example.
5. Check the CI results. Python matrix jobs check lint, types and tests. The Docker job builds the native engine, runs tests offline and checks study verification and rescoring. Address failures and request review before merge.

```sh
python -m ruff check src tests
python -m mypy src
python -m pytest tests
python scripts/next_tickets.py --check
```

## Python conventions

| Topic | Convention |
| --- | --- |
| Formatting | Black and Ruff with the repository configuration |
| Interfaces | Annotate parameters and return types. Include units in field names. |
| Docstrings | Use NumPy style for public numerical functions. Explain invalid results and array alignment. |
| Experiments | Keep truth and future events outside estimators. Use the same input and seed for every paired method. |

```python
def frequency_delta(estimate_hz: float, reference_hz: float) -> float:
    """Return the signed difference in hertz.

    Parameters
    ----------
    estimate_hz, reference_hz : float
        Values referring to the same instant.

    Returns
    -------
    float
        Estimated frequency minus reference frequency in hertz.
    """
    return estimate_hz - reference_hz
```

Implement `reset` and `update` using [BaseEstimator](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/src/openfreqbench/estimators/common/base.py). Describe structural delay and invalid warm-up samples. Check prefix causality and repeated resets. For a new scenario, implement `ScenarioBase.build` and verify the frequency reference against the phase derivative away from jumps. Follow [the ticket board](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/docs/next/README.md) for integration and evidence.
