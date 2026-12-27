# Contributing to OpenFreqBench

Read the [code of conduct](CODE_OF_CONDUCT.md) and [execution plan](docs/next/PLAN.md). Pick one issue and state the public behaviour you intend to change. Use synthetic examples for regression tests. Keep third-party recordings and personal identifiers out of the repository.

## Set up a checkout

Use Python 3.10 or newer in a fresh virtual environment. Activate it before running these commands from the repository root.

```sh
python -m pip install -e ".[dev]"
python -m pip install "pre-commit>=3.2"
pre-commit install
python -m pytest tests/smoke
```

## Branches and commit messages

Start from an up-to-date `main` in a fork. Use one short-lived branch per
change and describe the work in lowercase, hyphen-separated words. The
issue number is optional. Use the same type vocabulary for branches, commit
messages and pull request titles.

| Branch | Example subject |
| --- | --- |
| `feat/92-hybrid-estimator` | `feat(estimators): add an SNR-weighted blend` |
| `fix/cli-window-units` | `fix(cli): interpret the report window in milliseconds` |
| `perf/clock-overhead` | `perf(clock): reuse deterministic processing costs` |
| `test/phase-reset` | `test(pll): check the acquisition interval after reset` |
| `docs/quickstart` | `docs(guide): explain how to verify a study` |
| `ci/wheel-checks` | `ci(release): verify the installed wheel` |

We use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).
The accepted types are `feat`, `fix`, `perf`, `refactor`, `docs`, `test`,
`build`, `ci`, `chore`, `style` and `revert`. Use `fix` for a bug. Write
a concise English subject of up to 100 characters and a single space after
the colon. Include a lowercase scope for PR titles. A scope is encouraged
on individual commits. Use the component name, such as `metrics` or `cli`.
Keep personal and tool names out of branch prefixes. Use your own Git
identity and credit actual co-authors with their consent.

Separate the subject and body with a blank line. For an incompatible change,
add `!` before the colon or a `BREAKING CHANGE` footer. Explain migration
steps. The changelog reads the complete message.

```text
feat(api)!: express observation windows in milliseconds

Use the same unit as the reporting CLI.

BREAKING CHANGE: replace window_s with window_ms and multiply the value by 1000.
Refs: #123
```

The example above illustrates a hypothetical change. Check your branch and title locally.

```sh
python scripts/contribution.py --branch fix/cli-window-units
python scripts/contribution.py --title "fix(cli): preserve window units"
```

## Pull requests

1. Pick an issue or describe the problem with a minimal reproducible example.
   Keep unrelated work separate. Open a draft against `main` and link the issue.
2. Include a positive control and a failure case. For numerical work, record
   inputs, units, seeds, masks, time alignment, tolerances and known limits.
3. Run the checks below. Review any formatting edits before staging them.
   The hooks check staged files and commit messages. CI also checks the branch,
   PR title and new non-merge commits. Keep the branch history focused.
4. Request review once the checks pass. Use `Refs: #123` for related work
   and `Closes #123` only when every acceptance criterion has evidence.
5. After integration, confirm your changes on `main` and delete the merged
   topic branch. Coordinate any history changes with collaborators.

```sh
pre-commit run
python -m ruff check src tests
python -m mypy src
python -m pytest tests
python scripts/next_tickets.py --check
```

## Scientific review

Use a shared voltage realization per pair. Estimators receive samples and
timing information. Keep reference values, future events, seeds and scoring
rules outside the estimator. Separate calibration from evaluation, preserve
failures and report coverage. Register a new protocol before testing an
updated method on fresh data. Version changes to the physical reference
and keep historical measurements intact.

### Push the protocol before measuring

A study protocol must reach GitHub on its own before the confirmation run.

1. Commit only the protocol, under `docs/next/protocols/`, and push that commit.
2. Check the push, then run the study. Commit the evidence and push it later.
3. In the study note, record the protocol commit, the time GitHub received it
   and the pull request number. A squash merge leaves no order on `main`, but
   `refs/pull/<number>/head` keeps the branch commits.

Verify the order with the pull request head and the branch it was pushed from.

```sh
git fetch origin refs/pull/319/head
python scripts/protocol_order.py docs/next/protocols/freshness278.json \
    docs/next/evidencia/freshness278 --ref FETCH_HEAD \
    --branch feat/278-update-retention-age
```

The script reads two records. `git merge-base --is-ancestor` shows that the
protocol commit precedes every commit that added a file at the evidence path,
and compares the protocol text at those commits with the text first committed.
The [repository activity API](https://docs.github.com/en/rest/repos/repos#list-repository-activities)
gives the time of each push (`gh api "repos/{owner}/{repo}/activity?ref=refs/heads/<branch>"`),
and the script requires the protocol in an earlier one. It exits 0 when every
check that ran is established, 1 when one is violated and 2 when one cannot be
established, for example from the squashed commit on `main`. Name the files of
the confirmation run if the folder also holds earlier exploratory evidence.

Without `--branch`, exit 0 covers the local history only and says nothing about
GitHub. With `--branch`, it means that on that branch, at the paths given, GitHub
had the protocol before the evidence. It does not see evidence pushed on another
branch or kept at another path, when a program ran, or what was tried before the
protocol. It can also miss a file moved and heavily rewritten in one commit, and
it only lists later edits of evidence files. A push record that no longer reaches
back to the branch's creation can show two pushes as one.

A named opt-in policy counts as a distinct identity only if its name enters the
artifact identity and the reports. That is not met everywhere today. `ofb run`
hashes the recipe text, so a misspelt key changes the hash too; `ofb smoke` has
no identity; and resume and duplicated estimators ignore the policy. Add each new
policy to `tests/unit/test_policy_identity.py` and to
`runners/policy_defaults.py`.

For a tracked research task, choose a ready item with
`python scripts/next_tickets.py --ready`. The review areas are `science`,
`engine`, `analysis` and `quality`. Record verification commands, results
and limitations in the ticket, then regenerate the index with
`python scripts/next_tickets.py --write`. Review the generated diff.
The local research board and GitHub issues have separate acceptance criteria.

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

Implement `reset` and `update` using [BaseEstimator](src/openfreqbench/estimators/common/base.py). Describe structural delay and invalid warm-up samples. Check prefix causality and repeated resets. For a new scenario, implement `ScenarioBase.build` and verify the frequency reference against the phase derivative away from jumps. Follow [the ticket board](docs/next/README.md) for integration and evidence.
