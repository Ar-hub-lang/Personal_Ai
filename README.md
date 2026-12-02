# IT Support

A local IT helpdesk assistant. It searches approved guides and cites the evidence
for its answers. The included pilot collection covers VPN, Wi-Fi, password
resets, printers, and software installation.

## Start and stop on macOS

Run these commands from the project folder. The launcher starts both Ollama and
FastAPI. It uses the IT Support collection by default.

```bash
./.venv/bin/python run_local.py
```

Open [IT Support](http://127.0.0.1:8000/). Press **Ctrl+C** in the launcher
terminal to stop both servers. From another terminal, find the launcher PID and
replace `PID` with that number.

```bash
pgrep -fl '(^|[[:space:]/])run_local[.]py([[:space:]]|$)'
kill -TERM PID
```

Use `curl --fail http://127.0.0.1:8000/health` to check FastAPI. Use
`curl --fail http://127.0.0.1:8000/models` to see the configured and installed
models. Use the **Model** menu to select an installed model for typed and spoken
questions. When the configured default is 4B and it is missing, automatic model
selection uses 1.7B. Benchmarks and explicit model choices use the selected
model directly.

## Install on macOS

Use Python 3.12. If the existing virtual environment works, start with the
dependency command.

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

If `.ollama-runtime/ollama` is missing, download the [Ollama macOS CLI](https://github.com/ollama/ollama/releases/tag/v0.40.4) and extract it into the project.

```bash
mkdir -p .ollama-runtime
curl -fL https://github.com/ollama/ollama/releases/download/v0.40.4/ollama-darwin.tgz \
  -o .ollama-runtime/ollama-darwin.tgz &&
  printf '%s  %s\n' a4ceae4b2aaf18df37ebcbfb56ba3a37a87838631112d66c2be07268693c8d58 \
    .ollama-runtime/ollama-darwin.tgz | shasum -a 256 -c - &&
  tar -xzf .ollama-runtime/ollama-darwin.tgz -C .ollama-runtime
```

For the first model download, start Ollama in one terminal. This keeps the model files in the project's ignored `models/` directory and enables local-only mode.

```bash
mkdir -p models
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS="$PWD/models" \
  OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 ./.ollama-runtime/ollama serve
```

With Ollama listening on port 11434, download the comparison model, the backup,
and the embedding model from a second terminal.

```bash
./.ollama-runtime/ollama pull qwen3:4b
./.ollama-runtime/ollama pull qwen3:1.7b
./.ollama-runtime/ollama pull nomic-embed-text:v1.5
```

Stop the temporary Ollama server before starting the combined launcher. IT
Support starts with Qwen3 4B. This command uses Qwen3 1.7B for the entire session.

```bash
IT_SUPPORT_MODEL=qwen3:1.7b ./.venv/bin/python run_local.py
```

## Install and run on Windows

Install Python 3.12 and open [Ollama for Windows](https://docs.ollama.com/windows).
Ollama runs in the background and serves its local API. In PowerShell, run these
commands from the project folder.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen3:4b
ollama pull qwen3:1.7b
ollama pull nomic-embed-text:v1.5
.\.venv\Scripts\python.exe run_local.py
```

Open [IT Support](http://127.0.0.1:8000/). **Ctrl+C** stops FastAPI. Manage
Ollama from the Windows system tray. If `ollama` is unavailable immediately
after installation, open a new PowerShell window.

For the first test, use typed chat and a PDF with selectable text. Scanned PDF
OCR and voice still use macOS tooling.

## Week 1 · Core infrastructure

Use the same index, prompt, and retrieval settings for both models. Keep the
holdout split for the final comparison once you finish tuning. The model
benchmark records correct answers with citations, retrieval hits, unsupported
answers on missing facts, and median response time.

```bash
RAG_EVIDENCE_IDS=1 RAG_PARTWISE_EVIDENCE=1 RAG_SECTION_CHUNKS=0 \
./.venv/bin/python -m benchmarks.it_collection_eval --model qwen3:1.7b \
  --split tuning --noisy --index collections/it-support/index/documents.sqlite3 \
  --report collections/it-support/evaluation/qwen-1.7b-tuning-report.json
```

Repeat with `--model qwen3:4b` and a separate report filename. For the held-out
run use `--split holdout` and omit `--noisy`. Follow `Personal_AI_Project_Tracker.pdf` for the
next week after reviewing the scores. Chat streams verified answer text and
displays citations with the final reply. Use **Stop** to cancel a reply.
The archived TinyGPT reader has a JSON configuration beside its checkpoint.
The reader validates that configuration when restoring the checkpoint.

### Model comparison on the M1 MacBook Air

Each model run answered the same 40 cases across the 15-guide collection. The tuning split included the existing spelling variations.

| Model | Tuning correct | Holdout correct | Retrieval hits | Unsupported missing-fact answers | Answerable cases with no cited evidence | Tuning median | Holdout median |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3 1.7B | 21/30 | 8/10 | 31/31 | 0/9 | 0 | 2.16 s | 3.33 s |
| Qwen3 4B with original format | 11/30 | 4/10 | 31/31 | 0/9 | 20 | 3.99 s | 2.86 s |
| Qwen3 4B with updated format | 26/30 | 9/10 | 31/31 | 0/9 | 0 | 4.59 s | 3.30 s |

The updated 4B response schema puts the evidence IDs before the nullable answer. With the original order, 4B returned an empty answer on 20 of 31 answerable cases. Qwen3 4B is the IT Support default. The **Model** menu also offers Qwen3 1.7B.

### Week 1 smoke checks

1. Open the local page and check that the guide count and model menu load.
2. Ask a question about a named guide, such as “How do I install Company Portal
   at St. Cloud State?” Check the source under the answer.
3. Ask for a fact the guides do not contain. Check that the answer says it
   couldn’t find evidence.
4. In Voice, record a guide question, review the transcript, and send it. Verify
   the text, its sources, and playback.

## Week 2 · Memory and knowledge

- **Add guide** accepts PDF, Word, TXT, and Markdown. Confirm approval when
  prompted. The same filename replaces the previous indexed version. Scanned
  PDF pages use macOS Vision OCR when the embedded text is missing or corrupt.
- Open **Add a note or website** in the knowledge library. Enter a title and
  an approved public HTTPS URL to import the page. You can also paste an
  excerpt or add a local note. URL imports need an internet connection.
  The app indexes the approved text locally and cites the source URL.
- Use **Remove** to delete a guide or note from the searchable index. Original
  files in the guide folder stay available for manual rebuilding.
- Chat and Voice save turns in the browser's current SQLite-backed conversation.
  Reload the page to see the transcript, and ask what you said earlier to recall
  a conversation fact. **Summary** extracts key user statements from the conversation.
  **New chat** starts a separate conversation. Approved guides and notes persist
  in the collection database.

To load the bundled guides into an empty index or refresh them from disk, run
the intake command below. It uses the aliases in the source manifest.

```bash
mkdir -p collections/it-support/index
PERSONAL_AI_COLLECTION=1 \
PERSONAL_AI_DOCUMENT_DB="$PWD/collections/it-support/index/documents.sqlite3" \
./.venv/bin/python -m backend.document_intake collections/it-support/documents \
  --sources collections/it-support/sources.json
```

### Week 2 smoke checks

1. Approve a test note with a distinctive troubleshooting fact. Ask for the
   fact and check that the answer cites the note.
2. Save the title again with an updated fact. Check after a restart that the
   new answer is available. Remove the note and check that its fact is absent.
3. Approve a public HTTPS guide, then ask a question about its content and
   verify the citation.
4. Share a fact in Chat, reload the page, then ask what you shared. Open
   **Summary** to check the stored statements and **New chat** to start a separate conversation.

## Week 3 · System diagnostics

Open **Diagnostics**, choose a check, and click **Run check**. Results come
directly from the macOS or Windows computer hosting the app.
The panel covers tracker items 20–33.

- Hardware and OS, CPU usage, RAM, and disk space.
- IPv4 and IPv6 default routes, a DNS lookup for example.com, TCP listener
  owners, top processes, and counts of recent system log events. Windows reads
  error and critical events from the System and Application logs.
- Git branch and conflict state, the active Python environment, Node.js and npm
  versions, read-only SQLite connectivity, and the local Docker engine.

The TCP check defaults to the app and Ollama ports. Enter a port to see whether
a process is already listening on it. The log check returns totals only.
Docker reports unavailable when the local engine is stopped or inaccessible.
Windows collects its system metrics through built-in Windows PowerShell. Git and
Node.js require their tools on PATH. Start Docker Desktop to check its engine.

```bash
curl --fail http://127.0.0.1:8000/diagnostics
curl --fail-with-body http://127.0.0.1:8000/diagnostics/run \
  -H 'Content-Type: application/json' -d '{"check":"ports","port":8000}'
```

### Wi-Fi and Internet

Choose **Diagnostics → Wi-Fi & Internet → Run check** on the computer you want
to diagnose. The result checks the adapter link, usable addressing, and default
route. Expand **Show local IP, MAC, gateway, and DNS addresses** for interface names, local IPv4 and
IPv6 addresses with subnet prefixes, adapter MAC addresses, default gateways,
and configured DNS servers.

The check reads local settings by default. Select **Test DNS lookup and HTTPS
at example.com** to check name resolution and try a direct HTTPS connection to
that host. This test covers one destination.

Network addresses are returned only to the local diagnostic panel with caching
disabled. They are kept out of the Qwen explanation and chat history.

### Explain a result with Qwen

After running a check, select **Explain with Qwen**. Qwen uses that reading to
explain the result, give a possible cause when the evidence supports one, and
suggest an existing read-only check. Use the **Model** selector to try either
Qwen model. Run the diagnostic again if its reading has expired.

### Windows smoke test

In IT Support, select **Diagnostics → Hardware and OS → Run check**. Then run
**TCP port usage** and confirm the live app appears on port 8000. The native
pytest cases verify the Windows measurements and use a temporary local listener
to check port ownership and release.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_windows_diagnostics.py -v
```

## Optional voice setup

[Whisper multilingual models](https://github.com/openai/whisper/blob/main/model-card.md) run locally through whisper.cpp. The runtime and weights go in Git-ignored directories. To set them up on another Mac, use CMake and the Xcode Command Line Tools to build the CLI and download the Base fallback.

```bash
mkdir -p .whisper-runtime/src models
curl -fL https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.9.5 \
  -o .whisper-runtime/source.tar.gz &&
  tar -xzf .whisper-runtime/source.tar.gz --strip-components 1 -C .whisper-runtime/src &&
  cmake -S .whisper-runtime/src -B .whisper-runtime/build -DCMAKE_BUILD_TYPE=Release \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF &&
  cmake --build .whisper-runtime/build --config Release --target whisper-cli -j 4

curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin \
  -o models/ggml-base.bin.partial &&
  printf '%s  %s\n' 60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe \
    models/ggml-base.bin.partial | shasum -a 256 -c - &&
  mv models/ggml-base.bin.partial models/ggml-base.bin
```

To use [Whisper Small multilingual](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small.bin), download its 488 MB model file. Voice mode uses Small when the verified file is in `models/`.

```bash
mkdir -p models
curl -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin \
  -o models/ggml-small.bin.partial &&
  printf '%s  %s\n' 1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b \
    models/ggml-small.bin.partial | shasum -a 256 -c - &&
  mv models/ggml-small.bin.partial models/ggml-small.bin
```

To test a recorded WAV file directly, use `-l en` for English or set it to the language of the recording. Substitute `models/ggml-base.bin` to test Base.

```bash
./.whisper-runtime/build/bin/whisper-cli -m models/ggml-small.bin \
  -f /path/to/recording.wav -l en -nt
```

Add `--prompt 'Custom command name: KodeKove.'` to give Whisper a vocabulary hint for that recording. Hints take effect immediately and leave the model weights unchanged.

## Automated tests

```bash
./.venv/bin/python -m pytest -q
```

The local IT Support mode isolates its knowledge index from the earlier
personal assistant's database. Start that older mode with
`PERSONAL_AI_COLLECTION=0 ./.venv/bin/python run_local.py` when you need it.
The experimental training source remains in the repository. Retired weights and
the old project reports have a recoverable archive next to the project.


## Phase 4 · Resolution engine

Open **Resolution → Guided troubleshooting**. Under **Guided issues**, choose VPN,
Printer, Password reset, or Software installation. Pick the symptom that best
matches what you see, then select **Get troubleshooting steps**. The guide
separates the reported symptom from possible causes, lists any supporting
measurements, and puts the most relevant steps first.
Links to source guides appear next to the steps they support.

| Issue | How to verify |
| --- | --- |
| Wi-Fi & Internet | Select **Verify connection** to compare fresh measurements with the original. |
| VPN | Confirm that the approved client connects and the work resource opens. |
| Printer | Print a non-sensitive test page and check that the job leaves the queue. |
| Password reset | Finish signing in on the organization's official page. |
| Software installation | Confirm the installation completes and the app launches. |

For the four guided workflows, select **It worked** or **Still failing** after
trying the suggested verification. A failed outcome shows what to share with IT
support. Account recovery takes place in your organization's sign-in portal.

You can also run **Wi-Fi & Internet** in Diagnostics and select **Troubleshoot**
to use the existing reading. Select **Test DNS and HTTPS at example.com** before
each network check that should contact that site. A successful probe covers that
destination. VPN and network printer guides may use a local-only network check.
Software installation may show available space on the volume hosting this app.

The Resolution engine runs read-only checks. You perform the guided steps in
your usual VPN client, printer settings, recovery portal, or software catalog.
Local IP and MAC addresses stay out of resolution results.

Choose **Slow computer** to collect CPU, RAM, and project disk readings
together. **Diagnostic checks** in the issue picker offers all remaining
Diagnostics checks. You can also select **Troubleshoot** on any diagnostic
result. The **Open in Diagnostics** button returns to the matching check for
local details such as network addresses or process owners.

Select **Verify measurements** to repeat a check with the same scope. For
example, TCP port verification checks the same port, and DNS lookup requires
permission to contact the test host on each run. The comparison shows which
measurements changed, and the suggested steps reflect the latest result. A
cleared measurement or successful probe still calls for retrying the affected
task to confirm it works.

Use **Describe the issue → Find issue** to match a short description to a
supported workflow. If more than one issue fits, choose a suggested match or
pick a workflow manually. Classification runs locally and only sets the
selection. Use the separate run button to start a check.

When a guided workflow proposes a possible cause, use **Narrow down the cause**
to report the relevant observation. The guide labels reported observations
and device measurements separately and reranks the troubleshooting steps. For
example, a VPN timeout before authentication starts in a different place than
a tunnel that connects while only one resource fails. Software compatibility
guidance can add the measured OS and CPU architecture. Account-recovery
observations come from the official portal.


## Week 8 · Support workspace

- **Dashboard** shows CPU, memory, disk space, and the local network. Use **Refresh
  readings** or turn on the 15-second refresh while the dashboard is visible.
  The network card checks the local route. An internet test is available separately
  in **Diagnostics** after you select the DNS and HTTPS checkbox.
- **Diagnostics** displays the time of the latest measurement. **History** shows
  recent checks from the current browser tab together with approved saved cases and
  local repair events. Use the filter to view one type of activity.
- **Knowledge library** can filter by title or URL. Use **Ask** on a PDF to open
  scoped chat, **Update** to replace an existing source, and **Remove** to delete
  that source from the searchable index.
- **Resolution → Automatic repairs → Repair approvals** shows when a repair has
  an open preview. Review its change and undo information before approving it.
- **Model** remembers your selection in this browser. **Refresh models** checks
  availability again. If your preferred model is unavailable, the app switches
  to **Automatic** for that session and keeps your saved preference.

## Phase 5 · First automatic repair

On macOS, open **Resolution → Automatic repairs → Start Ollama**. If the
project’s bundled Ollama is installed and stopped, choose **Review repair**.
The preview lists the change and its risk. **Approve and start** launches the
bundled binary on the configured loopback port using the existing models, then
checks the version endpoint and verifies which process owns the listener. The
result shows whether the service started. Model availability is checked
separately by the app's model selector.

The macOS launcher keeps the web app available if Ollama exits while it is
running. **Review undo → Approve and undo** stops the instance started by the
repair. Closing the app also stops that instance. The audit file at
`.repair-state/events.jsonl` records the approved before state and result.
The action changes service running state. It does not change network settings
or use administrator privileges. Windows continues to use its existing
Ollama tray app.


### Test the repair without interrupting your main app

**Check availability** refreshes the service status. A healthy server shows
**No repair needed**. To exercise start and undo, run a separate copy of
FastAPI from the project directory. This leaves the main app on port 8000
and its Ollama on port 11434.

```bash
IT_SUPPORT_PRODUCT=1 PERSONAL_AI_COLLECTION=1 \
PERSONAL_AI_API_PORT=8001 PERSONAL_AI_OLLAMA_PORT=11435 \
PERSONAL_AI_DOCUMENT_DB="$(mktemp -d)/documents.sqlite3" \
  ./.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

1. Open http://127.0.0.1:8001 and open **Resolution → Automatic repairs → Start Ollama**.
2. Confirm that the test Ollama is stopped. Select **Review repair → Approve and start**.
3. Check for **Repair verified**, then select **Review undo → Approve and undo**.
4. Press **Ctrl+C** in the test terminal when finished.

### Test an actual macOS preference repair

Open **Resolution → Automatic repairs → macOS setting test** on the Mac.
**Create test issue** writes **Off** to a test-only `ShowRepairDetails`
preference. Choose a Qwen model and click **Review repair**. The preview shows
the exact preference and the proposed change from **Off** to **On**. Click
**Cancel** to leave it **Off**, or select **Approve and repair** on an open
preview to apply and verify the change. **Undo test repair** returns it to **Off**.
**Clean up test setting**
removes the test key. This workflow uses a dedicated user preference domain
and leaves network settings alone.

For an independent read on the main app's port:

```bash
/usr/bin/defaults read com.localitsupport.repair-demo-8000 ShowRepairDetails
```

The command prints `0` before the repair and `1` after it. The setting is
absent after cleanup. Approval, before and after values, and outcome are
recorded in `.repair-state/events.jsonl`.

Run a repeatable model-assisted trial from the project folder while the local
Ollama service has both Qwen models installed. This uses a temporary preference
domain and reports model selection, independent verification, and undo separately.

```bash
./.venv/bin/python -m benchmarks.demo_repair_trials --repeats 20 \
  --output results/demo-repair-trials.json
```

### Show filename extensions in Finder

Go to **Resolution → Automatic repairs → Finder file extensions**. Select
**Check setting → Review change**, confirm the exact preview, and click
**Approve change**. The app verifies the stored setting using a fresh macOS
read. Check the effect in **Finder → Settings → Advanced → Show all filename
extensions**. Reopen the Finder settings window if it was already open.

If Finder still shows the previous value, wait for any Finder file transfers
to finish. Press **Option + Command + Esc**, choose **Finder**, and select
**Relaunch**. Check the checkbox again in Finder Settings. The app reports the
saved preference separately from what the running Finder window displays.

Choose **Review undo → Approve undo** to restore the prior value. Undo restores
the system default if the preference was originally unset. The recovery record
is kept in the app's private repair storage so you can undo after restarting it.

### Wi-Fi power and Wi-Fi DNS repairs

Open **Resolution → Automatic repairs** and select **Wi-Fi power** or
**Wi-Fi DNS settings**. Choose **Check setting → Review change** before
approving. Wi-Fi power can turn the radio on when it is off. Wi-Fi DNS can
remove manual servers to return to automatic DNS on the current Wi-Fi service.
The review shows the selected service, current value, and proposed value.

**Review undo → Approve undo** restores the saved value for the same service.
Undoing Wi-Fi power turns the radio off. If macOS requires administrator
approval, use System Settings. Changes are verified by rereading macOS settings.
Use **Diagnostics → Wi-Fi & Internet** to check the connection separately.

On the **Wi-Fi DNS settings** card, **Check setting** shows any manually
configured servers, the resolvers macOS reports for the Wi-Fi interface, and
the macOS default resolver. Select **Test DNS lookup at example.com** to see
the IPv4 and IPv6 addresses the system resolver returns for that hostname.
The resolver can return cached answers.

Use a spare Mac or a VM with a supported Wi-Fi device for fault injection.
The **DNS test fixture** card continues to provide a disposable test.

## Week 9 · macOS release verification

The [Week 9 closeout](results/week-9.md) records the model comparison, guided
resolution cases, repair rejection checks, performance, and release scope.
To reproduce the checks from the project checkout on macOS, install the requirements and local models
above. The browser acceptance tests use Node.js. Scanned-PDF acceptance uses
Swift and the macOS Vision framework.

```bash
./.venv/bin/python -m benchmarks.release_check --output results/release-check
```

Use a new output directory for each run. The command rebuilds the 15-guide
benchmark index, runs the same tuning and holdout questions on both models,
and runs the test suite in a temporary project with its own loopback Ollama.
The reports include case-by-case benchmark JSON, a pytest XML report, and an
acceptance table with warm latency and loaded model memory. Read the JSON for
answer scores. The command exits unsuccessfully on runtime or pytest failures.
Use `--only models` or `--only tests` to rerun just that part. If the historical reader archive is
stored elsewhere, add `--archive /path/to/Personal_Ai_archive`. Those two
archive checks are skipped when the archive is absent.

The macOS source release starts with an empty knowledge index. Upload approved
guides in the Knowledge library or build the included benchmark collection
with the commands under **Week 2**. Downloaded models and native dependencies
are installed separately using the macOS setup above. The full release test
runner and its test files live in the project checkout.

### Repair and pilot validation

Run the repair scenarios from the project root. The command tests temporary
listeners, files, environments, and preference domains. It reports native
fixtures, controlled tests, and manual checks separately.

```bash
./.venv/bin/python -m benchmarks.repair_validation --report /tmp/it-repair-validation.json
```

Choose a new report filename for each run. The live Wi-Fi DNS settings
round trip needs a spare Mac or a VM with a Wi-Fi service supported by the
repair. On that target, record the original settings, enter known-working
manual DNS servers, and run **Check setting → Review change → Approve change**.
Verify automatic DNS in macOS and use **Test DNS lookup**. Then approve undo,
check that macOS shows the exact manual servers again, and restore the
pre-test configuration.

The additional document pilot uses five fictional support guides and 20 new
questions, including five missing facts. The benchmark indexes these guides
in a temporary database. Run it with local Ollama running.

```bash
IT_SUPPORT_PRODUCT=1 PERSONAL_AI_COLLECTION=1 RAG_EVIDENCE_IDS=1 \
RAG_PARTWISE_EVIDENCE=1 RAG_SECTION_CHUNKS=0 \
  ./.venv/bin/python -m benchmarks.it_collection_eval \
  --root collections/it-support/pilot --split holdout --model qwen3:4b \
  --report /tmp/it-pilot-qwen-4b.json
```

See the [validation report](results/phase-4-6-validation.md) for the latest
scores. The [Week 9 closeout](results/week-9.md) remains the record of the
original release candidate and its 40-question benchmark.
