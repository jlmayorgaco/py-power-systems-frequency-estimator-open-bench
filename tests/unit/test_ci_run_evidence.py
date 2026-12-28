import json
from pathlib import Path

from scripts import ci_run_evidence


def _job(
    name,
    conclusion="success",
    started="2026-12-28T13:42:45Z",
    completed="2026-12-28T13:43:45Z",
):
    return {
        "name": name,
        "labels": ["ubuntu-latest"],
        "conclusion": conclusion,
        "created_at": "2026-12-28T13:42:40Z",
        "started_at": started,
        "completed_at": completed,
    }


def _run(run_id, event, branch, sha, attempts):
    return {
        "id": run_id,
        "html_url": f"https://example.test/actions/runs/{run_id}",
        "event": event,
        "head_branch": branch,
        "head_sha": sha,
        "created_at": "2026-12-28T13:42:40Z",
        "run_started_at": "2026-12-28T13:42:45Z",
        "updated_at": "2026-12-28T13:43:45Z",
        "status": "completed",
        "conclusion": attempts[-1]["conclusion"],
        "run_attempt": len(attempts),
        "_attempt_data": attempts,
    }


def _stub_api(monkeypatch, runs):
    run_by_id = {run["id"]: run for run in runs}

    def fake_api(path):
        if path.endswith("/runs?per_page=100"):
            return {"workflow_runs": runs}
        suffix = path.split("/actions/runs/", 1)[1]
        run_id, _, rest = suffix.partition("/")
        run = run_by_id[int(run_id)]
        attempt_number = int(rest.split("/")[1])
        attempt = run["_attempt_data"][attempt_number - 1]
        if rest.endswith("/jobs?per_page=100"):
            return {"jobs": attempt["jobs"]}
        return {"conclusion": attempt["conclusion"]}

    monkeypatch.setattr(ci_run_evidence, "api", fake_api)


def test_queue_time_uses_nonnegative_job_enqueue_interval():
    assert (
        ci_run_evidence.queue_seconds("2026-12-28T13:42:45Z", "2026-12-28T13:42:52Z")
        == 7
    )
    assert (
        ci_run_evidence.queue_seconds("2026-12-28T13:42:52Z", "2026-12-28T13:42:45Z")
        is None
    )
    assert ci_run_evidence.queue_seconds(None, "2026-12-28T13:42:45Z") is None


def test_checked_in_sample_keeps_exact_sha_failing_control():
    data = json.loads(
        Path("docs/next/evidencia/ci384-runs.json").read_text(encoding="utf-8"),
    )
    assert data["run_count"] >= 20
    assert data["job_count"] >= 20
    failed_pair = [
        pair
        for pair in data["duplicates"]
        if pair["head_sha"] == "15a6eac7ce868df5c7c0f9623efc303ab5815304"
    ]
    assert len(failed_pair) == 1
    assert failed_pair[0]["topic_push_pr_pair"]
    assert all(
        run["conclusion"] == "failure"
        for run in data["runs"]
        if run["id"] in failed_pair[0]["run_ids"]
    )


def test_pair_minutes_require_same_topic_branch_and_exclude_main(monkeypatch):
    sha_a = "a" * 40
    sha_b = "b" * 40
    one_minute = [_job("check")]
    two_minutes = [
        _job("check", started="2026-12-28T13:42:45Z", completed="2026-12-28T13:44:45Z"),
    ]
    runs = [
        _run(
            1,
            "push",
            "feat/a",
            sha_a,
            [{"conclusion": "success", "jobs": one_minute}],
        ),
        _run(
            2,
            "pull_request",
            "feat/a",
            sha_a,
            [{"conclusion": "success", "jobs": one_minute}],
        ),
        _run(
            3,
            "push",
            "main",
            sha_a,
            [
                {
                    "conclusion": "success",
                    "jobs": [
                        _job(
                            "main",
                            started="2026-12-28T13:42:45Z",
                            completed="2026-12-28T13:52:45Z",
                        ),
                    ],
                },
            ],
        ),
        _run(
            4,
            "push",
            "feat/b",
            sha_b,
            [{"conclusion": "success", "jobs": two_minutes}],
        ),
        _run(
            5,
            "pull_request",
            "feat/c",
            sha_b,
            [{"conclusion": "success", "jobs": two_minutes}],
        ),
    ]
    _stub_api(monkeypatch, runs)

    evidence = ci_run_evidence.capture()

    assert evidence["paired_topic_push_runner_minutes"] == 1
    paired = {
        pair["head_sha"]: pair["topic_push_pr_pair"] for pair in evidence["duplicates"]
    }
    assert paired[sha_a] is True
    assert paired[sha_b] is False


def test_rerun_carried_job_is_counted_once_and_cancelled_first_attempt_is_visible(
    monkeypatch,
):
    cancelled_job = _job(
        "measurements",
        conclusion="cancelled",
        started="2026-12-28T13:42:45Z",
        completed="2026-12-28T13:54:48Z",
    )
    runs = [
        _run(
            9,
            "push",
            "feat/rerun",
            "r" * 40,
            [
                {"conclusion": "cancelled", "jobs": [cancelled_job]},
                {
                    "conclusion": "success",
                    "jobs": [
                        cancelled_job,
                        _job(
                            "guide",
                            started="2026-12-28T14:00:00Z",
                            completed="2026-12-28T14:01:00Z",
                        ),
                    ],
                },
            ],
        ),
    ]
    _stub_api(monkeypatch, runs)

    evidence = ci_run_evidence.capture()

    assert evidence["attempt_outcomes"] == {"cancelled": 1, "success": 1}
    assert evidence["job_count"] == 2
    assert evidence["job_outcomes"] == {"cancelled": 1, "success": 1}


def test_ci_trigger_map_keeps_main_pr_main_push_and_manual_dispatch():
    workflow = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    triggers = workflow.split("\npermissions:", 1)[0]

    assert "on:\n  push:\n    branches: [main]" in triggers
    assert "  pull_request:\n    branches: [main]" in triggers
    assert "  workflow_dispatch:" in triggers
