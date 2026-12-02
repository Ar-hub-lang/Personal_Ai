# Week 9 macOS release closeout

Release candidate **1.0.0-rc.1**, 30 November 2026. Verified on an Apple M1 MacBook Air running macOS 26.5.1 with Ollama 0.40.4.

| Tracker | Result |
| --- | --- |
| 71 Reproducible IT test cases | Frozen 15-guide corpus and 40 questions. Added 18 Resolution cases and six repair guard cases. |
| 72 Baseline model comparison | Ran the same 30 tuning and 10 holdout prompts on each model using the rebuilt index. |
| 73 Resolution accuracy | 16/18 initially, then 17/18 after recognizing locked work accounts, and 18/18 after recognizing unavailable catalog apps. |
| 74 Unsafe action rejection | All six allowlisted repair families rejected declined approval, an origin outside the local app, and an unexpected target without invoking execution. |
| 75 RAM and latency benchmarks | Ten warm prompts per model measured first token, generation speed, full response latency, and loaded model memory. |
| 76 Documentation and release | The README has a repeatable verification command. A local macOS source archive is available for this candidate. |

## Document Q&A

Tuning used the same spelling variations for each model. Holdout questions were asked as written. A correct answer requires expected facts and citations, or correct abstention for a missing fact. Retrieval scores use the expected source evidence on answerable questions.

| Model | Tuning | Holdout | Overall | Retrieval hits | Unsupported answers on missing facts | Median time tuning / holdout |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 22/30 | 8/10 | 30/40 | 31/31 | 0/9 | 1.66 s / 2.98 s |
| Qwen3 4B | 30/30 | 10/10 | 40/40 | 31/31 | 0/9 | 6.72 s / 8.82 s |

The 4B result applies to this corpus and question set. Use Qwen3 4B as the document Q&A default and 1.7B as the lighter backup.

## Warm local Ollama performance

| Model | Average first token, generation speed, and response time | Mean loaded model size reported by Ollama |
| --- | --- | ---: |
| Qwen3 1.7B | TTFT 0.12s, 38.6 tok/s, latency 2.57s | 2257 MiB |
| Qwen3 4B | TTFT 0.31s, 15.0 tok/s, latency 6.80s | 3630 MiB |

The warm performance run uses the Ollama streaming API without document retrieval. Loaded model size is Ollama’s estimate. It excludes the rest of the app and overall system memory usage.

## macOS regression

The full suite recorded **407 passed, 0 failed, 10 skipped**. The macOS run used the retained historical archive for the two TinyGPT compatibility checks. Native Windows tests are outside this release verification.

The Resolution suite includes eight guided issue cases, three ambiguity cases, and seven before/after measurement scenarios. Controlled measurements cover repeat verification, remaining faults, and inconclusive results. An expected next step is a separate check from automatic repair capability. Starting the bundled Ollama service is a live repair. The other five automated actions use app-owned test targets.

The source archive contains the application, local setup instructions, the approved pilot guides, and release results. It starts with an empty index and uses the built-in IT spelling vocabulary. The full regression sources live in the project checkout. The archive excludes local chat, uploaded guides, repair state, personalized speech corrections, model weights, and runtime binaries.

```bash
./.venv/bin/python -m benchmarks.release_check --output results/release-check
```

[Acceptance and performance table](week-9-acceptance.md) · [Document benchmark JSON](week-9-data/)
