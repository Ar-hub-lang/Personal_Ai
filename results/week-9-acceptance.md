# Week 1 and Week 2 acceptance comparison

Run `./.venv/bin/python -m pytest tests/ -v` from this checkout. A working environment on PATH also supports `pytest tests/ -v`. This checkout's generated activation script and pytest launcher point to the project's old path. Tests use temporary databases and loopback servers. The existing 15-guide index is copied read-only.

The same 10 clean prompts and five missing-fact prompts run on both models. Answers are checked for expected facts and source pages. Feature 09 measures the first nonblank content token, generation rate, and total wall time directly from warmed Ollama streams. RAM means Ollama's loaded model allocation, including context. Other times are whole test durations.

| Feature ID | Test | 1.7B | 4B | PASS/FAIL | Speed (1.7B / 4B) | RAM (1.7B / 4B) |
|---|---|---:|---:|---|---|---|
| 01 | FastAPI docs, health, and malformed body | 1/1 | 1/1 | PASS | 0.01s / 0.03s | — / — |
| 02a | Ollama answers while running | 1/1 | 1/1 | PASS | 3.10s / 6.36s | — / — |
| 02b | Clean error after the test Ollama stops | 1/1 | 1/1 | PASS | 0.95s / 1.70s | — / — |
| 03 / 06 | Same 10 IT questions with evidence and citations | 10/10 | 10/10 | PASS | 1.89s / 6.05s | — / — |
| 04 | Ordinary SQLite chat transcript survives restart | 1/1 | 1/1 | PASS | 1.90s / 2.15s | — / — |
| 05 | Answers use an uploaded document | 1/1 | 1/1 | PASS | 1.26s / 2.44s | — / — |
| 07 | Switch 1.7B → 4B → 1.7B and retain same-tab history | 1/1 | 1/1 | PASS | 13.88s / 13.88s | — / — |
| 07 UI | Visual model picker and history in a browser | MANUAL | MANUAL | MANUAL | — / — | — / — |
| 08a | Verified answer text streams incrementally | 1/1 | 1/1 | PASS | 1.73s / 4.83s | — / — |
| 08b | Cancel a live stream and use the API again | 1/1 | 1/1 | PASS | 1.15s / 3.50s | — / — |
| 09 | Warm Ollama TTFT, tokens/sec, latency and loaded memory | 10/10 | 10/10 | PASS | TTFT 0.12s, 38.6 tok/s, latency 2.57s / TTFT 0.31s, 15.0 tok/s, latency 6.80s | 2257 MiB / 3630 MiB |
| 10a | Archive is hidden and its checkpoint restores in isolation | 1/1 | 1/1 | PASS | 0.38s / 0.38s | — / — |
| 10b | Archived model configuration is saved and restorable | 1/1 | 1/1 | PASS | 0.01s / 0.01s | — / — |
| 11 | Recall a conversation-only fact after a few turns | 1/1 | 1/1 | PASS | 2.99s / 8.44s | — / — |
| 12 | Approved fact persists through restart and a new session | 1/1 | 1/1 | PASS | 2.13s / 4.41s | — / — |
| 13 | 20-turn context retains key facts and invents none | 1/1 | 1/1 | PASS | 0.63s / 1.36s | — / — |
| 14 | Semantic retrieval finds a reworded query's passage | 1/1 | 1/1 | PASS | 4.93s / 10.91s | — / — |
| 15a | Normal and multi-page PDFs | 1/1 | 1/1 | PASS | 0.58s / 0.99s | — / — |
| 15b | Empty and corrupt PDFs return clean errors | 1/1 | 1/1 | PASS | 2.48s / 4.19s | — / — |
| 15c | Image-only PDF uses OCR | 1/1 | 1/1 | PASS | 2.65s / 5.34s | — / — |
| 16a | Approved website excerpt and URL, unapproved URL rejected | 1/1 | 1/1 | PASS | 1.23s / 2.69s | — / — |
| 16b | Approved URL-only ingestion through a controlled fetch fixture | 1/1 | 1/1 | PASS | 0.02s / 0.09s | — / — |
| 17 | PDF page and Markdown section agree with the evidence | 1/1 | 1/1 | PASS | 1.84s / 5.80s | — / — |
| 18 | Update changes answer, deletion removes the evidence and citation | 1/1 | 1/1 | PASS | 1.75s / 6.55s | — / — |
| 19 | Add guide asks and honors No and Yes | 1/1 | 1/1 | PASS | 0.75s / 1.88s | — / — |
| Hallucination | Five out-of-document questions should abstain | 5/5 | 5/5 | PASS | 2.40s / 9.97s | — / — |

## Per-model summary

Pass rates count individual automated acceptance cases, including shared checks, and exclude MANUAL.

- **qwen3:1.7b** · 47/47 (100.0%) · TTFT 0.12s, 38.6 tok/s, latency 2.57s · average RAM 2257 MiB
- **qwen3:4b** · 47/47 (100.0%) · TTFT 0.31s, 15.0 tok/s, latency 6.80s · average RAM 3630 MiB

## Failures and manual checks

- **07 UI · qwen3:1.7b  · MANUAL** — Inspect the rendered controls and history in a real browser.
- **07 UI · qwen3:4b  · MANUAL** — Inspect the rendered controls and history in a real browser.

## Recommendation

- Use **qwen3:1.7b** for routine guide lookups. Both models passed 10 of the same 10 cases.
- Use **qwen3:4b** for more involved document questions when answer quality is the priority. It led the broader 40-question comparison on the same collection. [Broader benchmark](../README.md#model-comparison-on-the-m1-macbook-air)
- Use **qwen3:1.7b** when the Mac has limited available memory. See the measured loaded RAM in feature 09.
