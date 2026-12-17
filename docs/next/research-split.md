# Research split locks

Use this local workflow to separate exploratory tuning from confirmation. Install the project first so the script can import OpenFreqBench. The examples use PowerShell. Benchmark folders are produced by `ofb benchmark`.

1. Run and inspect an exploratory benchmark. Its seed range and method may be chosen during tuning.
2. Freeze the final source and calculate its SHA-256 with `(Get-FileHash .\method.py -Algorithm SHA256).Hash.ToLower()`. Choose the source's mode, a disjoint seed range and at least 60 trials per condition.
3. Save the lock before running confirmation.

```powershell
$methodHash = (Get-FileHash .\method.py -Algorithm SHA256).Hash.ToLower()
$retainedHash = python scripts/research_split.py lock exploratory lock.json --method-sha256 $methodHash --mode streaming --seed 50000 --trials 60
if ($LASTEXITCODE -ne 0) { throw "Plan lock failed" }
$retainedHash
```

The command prints the lock SHA-256. Retain that value independently before confirmation. The destination must be new. Run the exact source with the locked seed and trial count.

```powershell
ofb benchmark .\method.py --seed 50000 --trials 60 -o confirmation
python scripts/research_split.py audit lock.json exploratory confirmation --lock-sha256 $retainedHash
```

The audit verifies and rescores both folders, checks the locked method identity and mode, protocol, seed and input separation, and requires complete confirmatory comparisons. Exit 1 indicates invalid evidence or an inconsistent split. Exit 3 preserves both manifest hashes and the list of unsupported comparisons when the split is valid but the joint comparison is incomplete. In particular the impulsive case can have insufficient EKF coverage. Retain the failed cases and the original seeds. Choosing another seed until all effects appear would bias the study. Benchmark verification does not execute the candidate.

## Limits

A lock links one exploratory folder. Record the seeds used in all other tuning runs separately. Retain the confirmatory manifest digest independently when generated and supply it to `ofb verify-benchmark confirmation --expected-sha256 $manifestHash`. The lock has no trusted timestamp. Independent retention and process controls establish when it was recorded. Seeds are public and predictable, so this cannot prove the researcher never inspected confirmation inputs or tuned on them. A source hash covers the supplied file, not its dependencies or environment. The audit checks declared modes and recorded sample alignment. It does not prove causality or measure algorithm latency. Streaming and offline results have different information access. Use a separate latency experiment with a defined measurement boundary for timing claims.
