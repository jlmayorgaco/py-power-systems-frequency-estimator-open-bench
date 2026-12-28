"""Capture read-only GitHub Actions CI run and job timing evidence."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

REPO = "jlmayorgaco/py-power-systems-frequency-estimator-open-bench"
WORKFLOW_ID = 199728954
OUT = Path("docs/next/evidencia/ci384-runs.json")


def api(path: str) -> dict:
    result = subprocess.run(
        ["gh", "api", path],
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    return json.loads(result.stdout)


def seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    return (
        datetime.fromisoformat(end.replace("Z", "+00:00"))
        - datetime.fromisoformat(start.replace("Z", "+00:00"))
    ).total_seconds()


def queue_seconds(created_at: str | None, started_at: str | None) -> float | None:
    elapsed = seconds(created_at, started_at)
    # GitHub returned reversed job timestamps for some historical runs. Keep those
    # observations as unknown rather than reporting an impossible negative wait.
    return elapsed if elapsed is not None and elapsed >= 0 else None


def capture() -> dict:
    runs = api(f"repos/{REPO}/actions/workflows/{WORKFLOW_ID}/runs?per_page=100")[
        "workflow_runs"
    ]
    completed = [run for run in runs if run["status"] == "completed"][:30]
    records = []
    for run in completed:
        attempts = []
        for attempt_number in range(1, run["run_attempt"] + 1):
            attempt = api(
                f"repos/{REPO}/actions/runs/{run['id']}/attempts/{attempt_number}",
            )
            job_page = api(
                f"repos/{REPO}/actions/runs/{run['id']}/attempts/{attempt_number}/jobs?per_page=100",
            )
            if job_page.get("total_count", len(job_page["jobs"])) != len(
                job_page["jobs"],
            ):
                raise ValueError("Incomplete attempt job list, rerun with pagination")
            jobs = []
            for job in job_page["jobs"]:
                jobs.append(
                    {
                        "name": job["name"],
                        "os": next(
                            (
                                label
                                for label in job.get("labels", [])
                                if label
                                in {"ubuntu-latest", "windows-latest", "macos-latest"}
                            ),
                            "unknown",
                        ),
                        "conclusion": job["conclusion"],
                        # The Jobs endpoint omits queued_at; created_at is job enqueue time.
                        "created_at": job.get("created_at"),
                        "started_at": job.get("started_at"),
                        "completed_at": job.get("completed_at"),
                        "queue_seconds": queue_seconds(
                            job.get("created_at"),
                            job.get("started_at"),
                        ),
                        "queue_timestamp_anomaly": (
                            job.get("started_at") is not None
                            and queue_seconds(
                                job.get("created_at"),
                                job.get("started_at"),
                            )
                            is None
                        ),
                        "duration_seconds": seconds(
                            job.get("started_at"),
                            job.get("completed_at"),
                        ),
                    },
                )
            attempts.append(
                {
                    "number": attempt_number,
                    "conclusion": attempt["conclusion"],
                    "jobs": jobs,
                },
            )
        records.append(
            {
                "id": run["id"],
                "url": run["html_url"],
                "event": run["event"],
                "branch": run["head_branch"],
                "head_sha": run["head_sha"],
                "created_at": run["created_at"],
                "run_started_at": run["run_started_at"],
                "updated_at": run["updated_at"],
                "run_attempt": run["run_attempt"],
                "conclusion": run["conclusion"],
                "attempts": attempts,
            },
        )
    by_sha = defaultdict(list)
    for run in records:
        by_sha[run["head_sha"]].append(run)
    duplicates = [
        {
            "head_sha": sha,
            "run_ids": [r["id"] for r in group],
            "events": [r["event"] for r in group],
            "topic_push_pr_pair": any(
                p["event"] == "push"
                and p["branch"] != "main"
                and q["event"] == "pull_request"
                and p["branch"] == q["branch"]
                for p in group
                for q in group
            ),
        }
        for sha, group in by_sha.items()
        if len(group) > 1
    ]
    summary = Counter(run["conclusion"] for run in records)
    attempts = [attempt for run in records for attempt in run["attempts"]]
    jobs = []
    for run in records:
        seen = set()
        for attempt in run["attempts"]:
            for job in attempt["jobs"]:
                # GitHub's rerun endpoint carries unchanged completed jobs forward.
                key = (job["name"], job["started_at"], job["completed_at"])
                if key not in seen:
                    seen.add(key)
                    jobs.append({**job, "run_id": run["id"], "event": run["event"]})
    paired_push_ids = {
        push["id"]
        for pair in duplicates
        for push in by_sha[pair["head_sha"]]
        if push["event"] == "push"
        and push["branch"] != "main"
        and any(
            pr["event"] == "pull_request" and pr["branch"] == push["branch"]
            for pr in by_sha[pair["head_sha"]]
        )
    }
    return {
        "source": f"GET /repos/{REPO}/actions/workflows/{WORKFLOW_ID}/runs and GET /repos/{REPO}/actions/runs/{{id}}/attempts/{{n}} plus /attempts/{{n}}/jobs",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "sample_rule": "30 most recent completed CI workflow runs returned by GitHub API; no filtering by outcome",
        "run_count": len(records),
        "run_outcomes": dict(summary),
        "attempt_count": len(attempts),
        "attempt_outcomes": dict(Counter(a["conclusion"] for a in attempts)),
        "job_count": len(jobs),
        "job_outcomes": dict(Counter(j["conclusion"] for j in jobs)),
        "jobs_with_unusable_queue_timestamps": sum(
            j["queue_timestamp_anomaly"] for j in jobs
        ),
        "total_job_runner_minutes": round(
            sum(j["duration_seconds"] or 0 for j in jobs) / 60,
            2,
        ),
        "total_job_queue_minutes": round(
            sum(j["queue_seconds"] or 0 for j in jobs) / 60,
            2,
        ),
        "paired_topic_push_runner_minutes": round(
            sum(
                j["duration_seconds"] or 0
                for j in jobs
                if j["run_id"] in paired_push_ids
            )
            / 60,
            2,
        ),
        "duplicates": duplicates,
        "runs": records,
    }


if __name__ == "__main__":
    evidence = capture()
    if evidence["run_count"] < 20:
        raise SystemExit(
            f"Only {evidence['run_count']} completed runs available; need at least 20",
        )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote {evidence['run_count']} runs, {evidence['attempt_count']} attempts / {evidence['job_count']} jobs to {OUT}",
    )
