# IT Support macOS v1 closeout

Verified on 2 December 2026 from the current checkout. The release demo
focuses on Wi-Fi and DNS decisions, approved developer tool setup, and
short IT answers with source citations.

## Results

| Check | Result |
| --- | --- |
| Original Qwen3 4B document pilot | 20/20 correct, up from 19/20. Retrieval 15/15. Unsupported answers 0/5. |
| Fresh fictional guide check | 8/8 correct. Retrieval 6/6. Unsupported answers 0/2. Included released versus unreleased print jobs and a Wi-Fi certificate condition. |
| Held-out Resolution evaluation | 18/18 with controlled Wi-Fi, VPN, and printer readings. |
| Repair and undo validation | 5/5 native disposable targets and 4/4 controlled adapters. |
| Regression suite excluding live weekly acceptance | 356 passed, 10 Windows cases skipped on macOS. |
| Live weekly acceptance | 91 passed, 2 optional archive checks skipped. Both Qwen3 1.7B and 4B passed all 45 scored checks per model. |
| Clean-copy Chrome smoke | Both services started through the launcher, SQLite CLI version and executable were detected, the Wi-Fi internet probe recommended no setting change, and a synthetic guide answer had a citation. Ctrl+C stopped both temporary services. |

The print-queue failure came from answer selection. Retrieval included the
queue policy, but the reply cited the printer instructions. The duration
check now matches questions such as “if I never release it” to source text
that explicitly says “unreleased”. It preserves the source citation and
defers to the ordinary evidence path when matching durations are ambiguous.
The original question now cites section 2 of `bramble-print.md` and reports
the correct **25 minutes**.

The first combined release run hit a Metal GPU memory limit with concurrent
Ollama instances. The regression suite and live weekly acceptance passed
separately. The live rerun used the existing Ollama service and a
freshly indexed copy of the public guides. The test totals are 447 passed
and 12 skipped across the two suites.

### Fresh guide cases

These are targeted tests of quantities, conditions, citations, and
abstention. The organizations and policies are fictional.

| Question | Expected answer | Expected section |
| --- | --- | --- |
| How long does Flint Studio keep my print job if I never release it? | 35 minutes | `flint-print.md`, 2 |
| How long does Flint Studio retain released print jobs? | 48 hours | `flint-print.md`, 2 |
| What is the maximum number of pages per print job at Flint Studio? | 60 pages | `flint-print.md`, 2 |
| How much does it cost to print one colour page at Flint Studio? | Abstain | — |
| What network should staff at Grove Office join? | GroveSecure | `grove-wifi.md`, 1 |
| How long before a temporary Grove Office Wi-Fi pass expires? | 12 hours | `grove-wifi.md`, 2 |
| Where should someone at Grove Office go if their laptop has no provisioned certificate? | Visitor Desk | `grove-wifi.md`, 1 |
| How many guests can be on a single Grove Office Wi-Fi pass? | Abstain | — |

## Hardware acceptance still open

- Verify a real Wi-Fi/DNS fault and undo on a spare Mac or suitable VM.
  The live browser smoke used the active connection in read-only mode.
- Approve a real catalog installation on a clean Mac and verify the tool in
  a fresh terminal. The clean-copy demo reused the host Python environment,
  Ollama files, models, and Homebrew. It verified detection of existing
  SQLite. Package installation was covered with a controlled adapter.
- Verify a real WinGet install and executable on Windows before claiming
  Windows install support is hardware-verified.
