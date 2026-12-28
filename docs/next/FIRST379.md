# First-study observation protocol

**Status — pending.** The [F34 recipe](../guide/first-study.md) has an automated smoke test. No human completion rate is available.

## Participant task

Invite five consenting researchers who have never used this workflow. Use one recorded build and a fresh browser profile per person. Describe the task and obtain consent before timing. Give each participant the same recipe. They must run F34 with one block, one worker and acceleration off, compare the Post RMSE of `ekf` and `zcd` on shared samples and save one complete JSON export.

Start the clock on first navigation. Stop only after interpretation and save. Count ordinary errors, assisted completions and durations over five minutes as misses. If someone withdraws or a privacy concern ends the session, discard that observation and recruit a replacement. If fewer than four of five finish unassisted within five minutes, correct the route and repeat with new participants.

## Timings and consent

Use a monotonic clock. Record only a session number, the outcome, elapsed times and a non-identifying issue category. Obtain separate permission before recording a broad device class, browser family and version or request timing. Do not keep identifiers, recordings, network logs, exports or free-text notes. Report aggregate completion and timing only. Suppress small breakdowns that could identify a participant.

- **Readiness** runs from navigation to the expected plan and Ready.
- **Asset requests** can start after Run study. Measure the union of observed request intervals through Finished. This overlaps other phases and can include service-worker and cache time. Do not add it to wall time.
- **Setup** runs from Run study to the first method progress message. It includes lazy transfers, initialization and input preparation.
- **Execution** runs from the first method message to Finished. This includes scoring, storage and rendering. A browser stopwatch cannot isolate CPU time.
- If a boundary is unavailable, record it as unobserved. End-to-end time includes the comparison and export.

## Automated check

With Playwright and Chromium installed, serve a built laboratory under a nested local path. Use a fresh output folder for each build.

```sh
node scripts/check_first_study.cjs http://127.0.0.1:8000/site/laboratory/studies.html artifacts/first-study
```

The script visits the study in a new context. It checks the plan and both displayed errors against the exported scores and records automation timings separately. It collects no human data.

### Local observations on 28 December 2026

The same Windows machine ran both builds in headless Chromium 151 over loopback. Each engine ran once with the reference Python path. All times are milliseconds. The request column overlaps setup.

| Engine digest prefix | Ready | Observed requests | Setup | Execution | Navigation to saved JSON |
| --- | ---: | ---: | ---: | ---: | ---: |
| `caa770fbba` | 168 | 701 | 2,245 | 28,155 | 30,808 |
| `318a147482` | 125 | 247 | 1,809 | 30,950 | 33,124 |

The two exports matched except for engine identity. Both reported 100% shared post-event support, zero failures and identical scores for all 16 methods. Post RMSE was 640.4658 mHz for `ekf` and 1,952.8009 mHz for `zcd`. The input digest was `28ae4aa71a513553ab5882fa512a421f633cd6e2d3a188a3e5e12e0042b11aee`. Two local visits cannot establish a speed difference or a human completion rate.
