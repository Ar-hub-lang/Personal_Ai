# Week 3 verification

Tested on November 27, 2026 against the running local IT Support app.

| Feature | Diagnostic | Live result |
| --- | --- | --- |
| 20 | Hardware and OS | PASS |
| 21 | CPU | PASS |
| 22 | RAM | PASS |
| 23 | Disk space | PASS |
| 24 | Network routes | PASS |
| 25 | DNS lookup | PASS |
| 26 | TCP port usage | PASS |
| 27 | Processes | PASS |
| 28 | System log counts | PASS |
| 29 | Git | PASS |
| 30 | Python environment | PASS |
| 31 | Node.js and npm | PASS |
| 32 | SQLite connectivity | PASS |
| 33 | Docker engine | PASS |

Docker Desktop was started for the test. Its local engine responded with version 29.8.0 and API 1.56.
The TCP test identified the owner of a temporary listener and reported the port free after it closed.
Invalid check requests and requests from an unrelated browser origin were rejected.

## Regression tests through Week 3

Across the full run and focused reruns, all 173 automated cases passed.

The first run passed 169 cases. The two streaming cases expected multiple chunks from a one-word answer. The revised test checks short and multiword answers and verifies that the chunks reconstruct the cited final reply. Both models passed.

The legacy TinyGPT archive was absent from the current checkout’s parent directory. Both archive checks passed on the retained test copy.

| Model | Cited IT answers | Missing-fact questions that abstained |
| --- | --- | --- |
| Qwen3 1.7B | 10/10 | 5/5 |
| Qwen3 4B | 10/10 | 5/5 |

The regression suite used a separate 15-guide index and temporary chat databases.
Safari opened the Diagnostics panel. The 14 system checks ran through the live API.


## Weeks 1–3 closeout

All tracker items 01–33 have implementation and verification evidence.

- Safari showed both Qwen models. Switching from 1.7B to 4B preserved the earlier reply and citation, and 4B answered a follow-up in the same chat.
- All 14 macOS diagnostic calls returned a result on the live app. The RAM check reported low available memory during the closeout.
- Arpit confirmed the Windows app worked on his Windows PC. The Mac pytest run passed 93 cases and skipped the nine native Windows cases.
- The retired TinyGPT checkpoint, configuration, and setup notes were restored to the archive beside the project. The checkpoint loaded successfully and the live model picker listed the two Qwen models.

The completed tracker copy records 33 of 85 project features.
