# Week 5 closeout

Ran on 28 November 2026. The tracker identifies Week 5 as Phase 4, Resolution engine, features 34–43. This report covers the supported guided troubleshooting workflows and their measurements.

| Feature | Verified behavior |
| --- | --- |
| 34 Problem classification | Matches supported issue descriptions, retains a stated TCP port, and asks for clarification when multiple symptoms fit |
| 35 Root cause analysis | Narrows VPN, printer, sign-in and installation causes using reported observations and relevant measurements |
| 36 Hypothesis generation | Shows possible causes for supported symptoms or observed connection failures |
| 37 Evidence collection | Carries signed readings into Resolution and limits evidence to the relevant fields |
| 38 Tool selection | Suggests the relevant local check and carries its scope into the verification request |
| 39 Multi-step troubleshooting | Provides ordered instructions for the affected check or guided workflow |
| 40 Solution ranking | Prioritizes the measured DNS failure, Python dependency issue, Git index lock or npm problem when present |
| 41 Confidence estimation | Distinguishes confirmed measurements, reported symptoms and inconclusive evidence |
| 42 Solution verification | Repeats the same measurement, reports changed values, and requires user confirmation for tasks that need manual verification |
| 43 Escalation | Gives the next escalation step when the measurement remains inconclusive or the user reports the issue still happens |

## Tests through Week 5

| Scope | Passed | Failed | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Week 5 Resolution tests | 116 | 0 | 0 | 0 |
| Document cases rerun on both models | 30 | 0 | 0 | 0 |
| Full suite through Week 5 | 333 | 0 | 0 | 10 |

The suite collected 343 distinct cases through Week 5.

The TCP test used a real disposable local listener. The DNS recovery and Python package cases used controlled readings or package metadata. The earlier acceptance tests ran against isolated FastAPI and Ollama instances with both installed Qwen models. The archived checkpoint checks used the retained reference copy.

The original run used a copy of the active collection. It skipped 30 document cases because the benchmark guides were absent. Those cases were rerun with the retained 15-guide benchmark collection and counted once in the combined totals. Week 6 automatic repair tests are outside this run.

## Cases requiring a separate environment or review

- test_native_windows_network_measurements (skipped). Requires native Windows networking cmdlets
- test_native_windows_collectors[hardware] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[cpu] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[memory] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[disk] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[network] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[dns] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[processes] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_collectors[logs] (skipped). Requires native Windows PowerShell and CIM
- test_native_windows_listener_owner (skipped). Requires the Windows TCP table
