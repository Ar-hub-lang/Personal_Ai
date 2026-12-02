# Phase 2 macOS repair approvals

Verified on 30 November 2026. Phase 2 covers six approved repair actions on macOS. A preview is tied to the target reviewed, expires, and can be used once.

| Repair | Reviewed target |
| --- | --- |
| Start Ollama | Loopback port, executable identity, and models directory identity |
| TCP conflict | Exact test port and the process owned by the app |
| Python dependency | The app-owned virtual environment and its filesystem identity |
| SQLite and DNS fixtures | The fixture instance and the exact bytes read during preview |
| macOS setting test | The app's preference domain, key, reviewed state, and proposed value. Qwen selects from fixed actions before approval. |

The macOS setting test now shows **Review repair**, with a separate **Approve and repair** button. Its Qwen-assisted endpoint requires the token from a matching Qwen recommendation. The approved built-in workflow remains available through its own review confirmation. The live tests used a unique, disposable macOS preference domain and checked the actual stored value after each change and undo.

| Model | Selected the fixed action | Verified Off → On | Verified undo | Verified cleanup | Median preview |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 20/20 | 20/20 | 20/20 | 20/20 | 0.35 s |
| Qwen3 4B | 20/20 | 20/20 | 20/20 | 20/20 | 1.10 s |

The model scores measure repeated trials of one supported demo repair. The focused regression suite passed **80 tests**, including changed targets, invalid model choices, canceled and expired approvals, replay, and repair and rollback behavior. The TCP harness passed all nine stages against an isolated app, including an independent loopback check.

[Per-trial results](demo-repair-trials.json)
