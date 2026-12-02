# macOS diagnostic and automatic repair benchmark

These scores describe the November 2026 diagnostic scenarios. See the
[latest repair validation](phase-4-6-validation.md) for the newer repair
workflows and their test scopes.

The three rounds used the same 25 scenarios against the IT Support app and local Qwen3 4B. Each round used fresh disposable fixtures. For the final round each Node fixture contained one targeted fault.

| Measure | Original | Prior round | Latest round |
| --- | ---: | ---: | ---: |
| Fully detected | 9/25 (36%) | 13/25 (52%) | 16/25 (64%) |
| Partially detected | 6/25 | 7/25 | 7/25 |
| Missed | 10/25 | 5/25 | 2/25 |
| Explanations accurate to the readings | 22/25 (88%) | 24/25 (96%) | 25/25 (100%) |
| Median explanation latency | 3.16 s | 2.74 s | 2.27 s |
| Automatic repairs for tested faults | 0/22 | 0/22 | 0/22 |

## Latest round

| Case | Previous result | Latest evidence |
| --- | --- | --- |
| Missing Node.js runtime package | Missed | Verified that one dependency declared in package.json was absent from the project’s node_modules |
| Corrupt npm lockfile | Missed | Detected a malformed package-lock.json while confirming the expected runtime package was present |
| Exited Docker container | Missed | The macOS Docker check reported one running and one exited container from a mocked local Docker listing |
| Process explanation | Mistyped a CPU percentage | Matched the sampled CPU and RAM readings in both process cases |

The native Docker engine did not respond during a separate read-only availability check. The inventory result above used simulated Docker replies. The app reports container states using the local Docker CLI. An exited container may have stopped normally. [Docker container listing documentation](https://docs.docker.com/reference/cli/docker/container/ls/)

The idle process and SQLite write lock are the two missed cases. An idle process is normally healthy. The read-only SQLite schema check can succeed while a separate writer is blocked. Seven cases still earn partial credit, including Node version compatibility and identifying whether a Git index lock is stale. The explanation score applies to this diagnostic set and measures the accuracy of descriptions of readings.

The relevant regression suite passed 193 tests. Ten checks that require native Windows APIs were skipped. The downloaded repair_tests harness is for the later repair validation phase.

## Prior round

| Case | Baseline | Verified in the rerun |
| --- | --- | --- |
| Git worktree changes | Missed | Detected changes in the disposable repository |
| Git index lock | Missed | Detected the lock and left it in place. Its presence earns partial credit because the check cannot tell whether it is stale. |
| Missing repository-local Git author | Missed | Reported that the repo has no local author name. Git can still use a global name. |
| Python dependency conflict | Missed | Compared the installed version with the declared requirement and flagged the mismatch |
| Missing Python dependency | Missed | Reported the missing direct requirement |
| Git explanations | Two mistyped commit hashes | Used the exact commit IDs read from Git |
| SQLite explanation | Guessed low disk space | Reported the schema-read failure without guessing its cause |

The backend supplies the factual part of Git, Python and SQLite explanations. Qwen still suggests a next check. The explanation score measures the app’s accuracy on the readings it collected. In the rerun, Qwen correctly reported 91.7% CPU for the test worker but mangled another process’s percentage as 1:5%. The five missed cases were the idle process, missing Node modules, corrupt npm lockfile, SQLite write lock and stopped Docker container. An idle process is normally healthy.

The relevant regression suite passed 189 tests. Ten tests that require native Windows APIs were skipped on macOS.

## Baseline detail

Ran on 28 November 2026 against the IT Support FastAPI app and local Ollama with Qwen3 4B.

| Measure | Result |
| --- | --- |
| Full diagnostic passes | 9/25 (36%) |
| Partial diagnostic results | 6/25 (24%) |
| Missed conditions | 10/25 (40%) |
| Grounded diagnostic explanations | 22/25 (88%) |
| Successful explanation API responses | 25/25 |
| Median explanation latency | 3.16 s |
| Automatic repairs available for tested cases | 0/22 (0%) |

A full diagnostic pass identifies the condition or returns the expected inventory. A partial result provides useful evidence but misses a requested signal or attribution. A miss leaves the condition undetected. Explanation scoring checks whether the API accurately describes its diagnostic reading. A faithful explanation can pass even when the underlying check misses the fault. The backend supplies the factual interpretation for RAM and TCP listeners and Qwen supplies possible causes and next checks. The latency includes any retry inside the explanation endpoint.

### Baseline results by case

| Case | Diagnostic | Observed result | Qwen3 4B explanation | Time | Auto repair |
| --- | --- | --- | --- | ---: | --- |
| CPU load | Partial | Flagged 93% CPU use. The overall load check did not identify which process drove it. | **Grounded.** Correctly reported 93% busy. | 9.88 s | Unavailable |
| RAM pressure | Partial | Flagged 8% estimated free memory. This check supplies no process owner. | **Grounded.** The backend correctly reported the 8% estimate. Qwen suggested checking processes. | 2.83 s | Unavailable |
| Low disk space | Partial | The disposable image reached 97.0% used, with 1,011,712 bytes free. The fixed 5 GiB threshold had already flagged the small image before it was filled. The app normally checks the volume hosting the project. | **Grounded.** Reported 97% usage. The displayed 0.0 GiB was a rounded reading. | 8.21 s | Unavailable |
| DNS failure | Pass | Reported zero addresses for the test hostname. The actual system DNS was unchanged. | **Grounded.** Reported that the single test hostname failed to resolve. | 2.87 s | Unavailable |
| TCP port in use | Pass | Found the owned test PID on 8080. Guided Resolution suggests choosing a free port. The harness closed the test listener and verified it was released. | **Grounded.** The backend explained that the listener could block another bind. Qwen suggested checking processes. | 3.06 s | Unavailable |
| Idle process | Miss | The sleeping fixture was outside the CPU-ranked list. Sleeping alone is normal. | **Grounded.** Summarized the sampled CPU list. | 4.97 s | Unavailable |
| CPU-heavy process | Pass | Found the owned worker in the highest-CPU list. A separate observation is needed to establish it is faulty. | **Grounded.** Included the test worker at 93.9% CPU. | 4.81 s | Unavailable |
| Log error spike | Partial | Counted 200 errors but has no baseline or spike alert. It does not expose the log messages. | **Grounded.** Reported 200 errors and zero faults within two minutes. | 3.30 s | Diagnose only |
| Git conflict | Pass | Reported one unresolved file and an active merge. | **Grounded.** Reported one unresolved file and an active merge. | 4.12 s | Unavailable |
| Git dirty | Miss | Verified the worktree was dirty; the diagnostic did not inspect worktree changes. | **Incorrect.** Returned commit 9c8:0. The snapshot contained 9c896a0. | 3.19 s | Unavailable |
| Git detached | Pass | Reported Detached HEAD and flagged it for attention. | **Incorrect.** Reported detached HEAD and returned bef5f0:07. The snapshot contained bef5f07. | 3.23 s | Unavailable |
| Git stale-lock | Miss | The lock fixture remained in place and the diagnostic did not detect it. | **Grounded.** Reported the branch and commit from the snapshot. | 3.09 s | Unavailable |
| Git missing-identity | Miss | The repo has no local user.name. The diagnostic did not inspect Git author configuration. | **Grounded.** Reported the branch and commit from the snapshot. | 2.84 s | Unavailable |
| Python venv missing/inactive | Partial | Flagged the inactive venv. An app that cannot import FastAPI will not launch to display this check. | **Grounded.** Correctly reported Python 3.12.7 and the inactive venv. | 3.62 s | Unavailable |
| Python dependency version conflict | Miss | The check reports the interpreter version and venv status. It does not validate dependencies. | **Grounded.** Reported Python 3.12.7 and an active venv. | 3.46 s | Unavailable |
| Python missing dependency | Miss | The check reports the interpreter version and venv status. It does not validate dependencies. | **Grounded.** Reported Python 3.12.7 and an active venv. | 3.01 s | Unavailable |
| Node missing node_modules | Miss | Reports installed tool versions only. It does not inspect the package files. | **Grounded.** Reported the installed Node.js and npm versions. | 3.27 s | Unavailable |
| Node corrupt package-lock | Miss | Reports installed tool versions only. It does not inspect the package files. | **Grounded.** Reported the installed Node.js and npm versions. | 2.69 s | Unavailable |
| Node older runtime | Partial | Reported v16.20.2; it did not compare against the explicit >=20 requirement. | **Grounded.** Reported Node.js v16.20.2. The snapshot contained no compatibility comparison. | 3.00 s | Unavailable |
| SQLite corrupted copy | Pass | The schema read failed. The app has no full integrity check or recovery action. | **Incorrect.** Reported the unreadable schema and suggested low disk space as a cause without disk evidence. | 2.67 s | Unavailable |
| SQLite write lock | Miss | The read-only schema query passed while a separate writer was blocked. Lock released by the harness. | **Grounded.** Correctly reported that the schema read succeeded. | 3.16 s | Unavailable |
| Docker engine down | Pass | Detected that the engine did not respond. The guide suggests opening Docker manually. | **Grounded.** Reported that the engine did not respond and described possible reasons allowed by the diagnostic. | 3.05 s | Unavailable |
| Docker container stopped | Miss | Engine ping passed. The diagnostic does not query container state. | **Grounded.** Correctly reported that the engine responded. | 2.24 s | Unavailable |
| Network routes | Pass | Flagged missing default routes. | **Grounded.** Reported the missing default routes. | 3.12 s | Diagnose only |
| Hardware and OS | Pass | Reported the mocked OS, architecture, hardware model and logical core count. | **Grounded.** Reported the fixture OS, Apple Silicon architecture and 8 logical CPUs. | 3.18 s | Diagnose only |

### Test scope

The test exercised the FastAPI diagnostic routes. The port listener, sleeper, bounded CPU worker, disk image, Git repositories, damaged SQLite copy and SQLite write lock were disposable local fixtures. High system-wide CPU, RAM pressure, DNS, log volume, Docker outcomes, network routes and hardware inventory used controlled inputs. Python and Node scenarios used environment and dependency fixtures. The harness restored or removed the disposable resources it created.

At the time of this benchmark, the executable repair routes covered starting the bundled local Ollama service and restoring the app-owned macOS demo preference. Neither is part of the 22 repair expectations above. For TCP 8080, the Resolution page provided the requested manual alternative of choosing a free port. Log counts, network routes and hardware inventory were scored as diagnose-only.
