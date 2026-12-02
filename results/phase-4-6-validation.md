# IT Support validation · 1 December 2026

## Repair and rollback

| Test scope | Verified repair and undo | Targets |
| --- | ---: | --- |
| Native disposable fixtures | 5/5 | TCP listener, temporary Python environment, SQLite copy, loopback DNS, Finder preference in a test domain |
| Controlled system adapters | 4/4 | Wi-Fi power, Wi-Fi DNS, Ollama restart, macOS demo preference |
| Isolated machine | Manual | Live Wi-Fi DNS settings and undo, plus host CPU/RAM pressure, a full test volume, and Docker faults |

Both repair and undo had to pass for a scenario to count. The controlled
Wi-Fi DNS case uses the real FastAPI routes, approval and rollback logic, and
macOS command parsing. Its command adapter is simulated. It verifies that
declining leaves DNS alone, approval clears both manual servers, and undo
restores the exact IPv4 and IPv6 addresses. The native DNS fixture exercises
an independent lookup against an isolated resolver. The live Mac reported
automatic DNS and returned two IPv4 answers and one IPv6 answer for the test
hostname during the read-only check.

All nine repair route families rejected declined approval, foreign origins,
and unexpected target fields before execution. The 18 guided Resolution
cases and the expanded repair guard, network, and outcome tests passed in a
45-test focused run.

[Scenario results and timings](repair-validation.json)

## Document evaluation

The Week 9 corpus has 15 public support guides and 40 questions. The new
pilot has five fictional Markdown guides and 20 fresh questions covering
lookups, numeric limits, questions spanning two sections, and missing facts.
A correct answer includes the expected evidence and cites the correct source,
or abstains on a missing fact. The new pilot tests citation accuracy on known
fictional policies. Its score has its own denominator.

| Set | Model | Correct with citations or abstention | Retrieval hits | Unsupported on missing facts | Median seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| Week 9 repeat | Qwen3 1.7B | 30/40 | 31/31 | 0/9 | 1.85 tuning / 3.18 holdout |
| Week 9 repeat | Qwen3 4B | 40/40 | 31/31 | 0/9 | 8.02 tuning / 9.61 holdout |
| New pilot | Qwen3 1.7B | 15/20 | 15/15 | 0/5 | 0.83 |
| New pilot | Qwen3 4B | 19/20 | 15/15 | 0/5 | 6.22 |

On the new pilot, Qwen3 4B retrieved the section that specifies a 25-minute
print-queue limit. The reply cited the printer instructions and omitted the
limit. The benchmark classified this as an evidence selection or answer
assembly failure. It also classified four of 1.7B's misses in that category
and one as a generation or selection failure.

The 4B pilot overlapped the original 4B benchmark on the isolated Ollama
service. These elapsed times include that load and describe this test run.

[Per-question results](phase-4-6-data/)

## Release regression and model speed

The isolated macOS release run passed **427 tests**, with **12 skipped**.
Ten require Windows and two require the optional historical TinyGPT archive.
The full suite ran before the new test cases were installed. The 45-test
focused run above includes the new checks. The full run emitted one
Starlette TestClient deprecation warning.

| Model | Mean first token | Mean generation speed | Mean full response | Ollama loaded allocation |
| --- | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 0.14 s | 32.9 tokens/s | 3.07 s | 2,090 MiB |
| Qwen3 4B | 0.30 s | 15.6 tokens/s | 6.47 s | 3,630 MiB |

The speed check uses ten warm Ollama prompts per model. The memory figure
is Ollama's allocation for the loaded model and context.

## Outcome learning

All nine outcome-learning tests passed. For VPN sign-in, a stuck print queue,
and an unavailable catalog app, two matching **Worked** outcomes moved the
second step to the top after reopening the case store. Other tests confirmed
that conflicting outcomes cancel the change, cases from another symptom or
observation do not change the order, and a current network failure keeps
the immediate network check first. This is evidence that the existing
ranking uses approved outcomes. Users still need to try the step and record
whether it worked to measure its value on real cases.

## Manual DNS acceptance

Use a spare Mac or a VM with a supported Wi-Fi service. Record the original
DNS setting and configure known-working manual servers. In **Resolution →
Automatic repairs → Wi-Fi DNS settings**, select **Check setting**, check
the servers in the preview, and approve the switch to automatic DNS.
Independently verify the setting in macOS and run **Test DNS lookup**.
Approve undo and verify that macOS reports the exact manual servers from the
preview. Restore the pre-test configuration on the same machine.
