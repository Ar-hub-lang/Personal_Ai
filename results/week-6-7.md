# macOS Week 6 and Week 7 closeout

Verified on 30 November 2026. The scope is the app’s six supported macOS repair actions and the existing guided VPN, printer, password, and software workflows.

## Week 6 · Safe execution

| Tracker | Implemented and verified |
| --- | --- |
| 44 Restricted command execution | Six predefined actions use app-controlled targets |
| 45 Command validation | Request bodies reject unexpected fields. Each repair checks preconditions and intent. |
| 46 User approval | Local origin and explicit approval are required for changes |
| 47 Risk classification | The policy view lists each supported low-risk action with its scope and undo |
| 48 Sensitive data protection | Audit views disclose allowed states and outcomes. Audit files require private local storage. |
| 49 Audit logs | Approvals and results are recorded and viewable in the app |
| 50 Backup before repairs | SQLite and DNS fixture repairs save and verify the exact before image. Other actions retain their before state. |
| 51 Rollback | Restores the saved state or stops the app-owned service, with precondition checks |

Separately verified that a genuinely stopped local Ollama instance started, responded to its version endpoint, and stopped again on Undo. The test used a separate port and a temporary audit directory.

## Week 7 · Experience learning

| Tracker | Implemented and verified |
| --- | --- |
| 52 Successful case database | Saves approved Worked outcomes in private SQLite storage |
| 53 Failed solution tracking | Saves approved Still failing outcomes against the selected step |
| 54 Similar case retrieval | Retrieves recent cases that share the workflow and symptom |
| 55 Case-based reasoning | Uses only matching observations for ranking and reports the matching case count |
| 56 User feedback | The user chooses the step and explicitly opts in to saving |
| 57 Experience-based ranking | Repeated feedback can reorder eligible steps. Fresh evidence and explicit observations keep priority. |
| 58 Custom IT dataset | Exports structured approved case outcomes as JSON |

The verification used temporary test cases. Real case history grows from outcomes users choose to save.
An interface check exercised the feedback controls, the reordered guidance, the saved history panel, and the repair policy against the live local API.

## Automated tests

| Scope | Passed | Failed | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Week 6 repair and policy tests | 43 | 0 | 0 | 0 |
| Week 7 experience tests | 6 | 0 | 0 | 0 |
| Cumulative project suite | 382 | 0 | 0 | 10 |

The cumulative suite ran in a disposable checkout with both installed Qwen models and the retained guide benchmark. The fresh-evidence test was rerun after its fixture was corrected to use the network-aware VPN workflow. The existing 4B scanned-PDF case was rerun with a warm Swift cache after the original 120-second fixture-generation timeout. Each case counts once.

The four diagnostic-field repair demos apply to disposable local fixtures. The bundled Ollama repair is a real app service action. Native Windows checks remain outside this macOS closeout.
