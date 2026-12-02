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

If another Ollama instance is using port 11434, run the project Ollama on
11435 instead. The web app still opens on port 8000.

```bash
PERSONAL_AI_OLLAMA_PORT=11435 ./.venv/bin/python run_local.py
```

Use `curl --fail http://127.0.0.1:8000/health` to check FastAPI. Use
`curl --fail http://127.0.0.1:8000/models` to see the configured and installed
models. Use the **Model** menu to select an installed model for typed and spoken
questions. When the configured default is 4B and it is missing, automatic model
selection uses 1.7B. Benchmarks and explicit model choices use the selected
model directly.

## One-command setup after cloning

Install **CPython 3.12**, then run the setup command in the project folder.

| Platform | Setup | Start IT Support |
| --- | --- | --- |
| Apple Silicon macOS 14+ | `python3.12 setup.py` | `./.venv/bin/python run_local.py` |
| Windows x64 PowerShell | `py -3.12 setup.py` | `.\.venv\Scripts\python.exe run_local.py` |

Setup creates `.venv`, installs [requirements.txt](requirements.txt),
downloads the official Ollama installer if needed, and pulls Qwen3 4B,
Qwen3 1.7B, and Nomic Embed Text v1.5. It checks the installer checksum
and skips models already listed by Ollama. The first setup needs an
internet connection and several gigabytes of free disk space. Rerun the
same command after an interrupted download to finish setup.

On macOS, the bundled Ollama and models stay in the project checkout. On
Windows, use the Ollama installer window if it appears and open Ollama
from Start if it is closed when you launch IT Support. Setup uses the
Windows Ollama model store. The manual steps below are available for
troubleshooting or setting up individual components.

## Python dependencies only

Use **CPython 3.12** for the shared [requirements.txt](requirements.txt).
It installs the Python packages for the app, tests, and historical training
tools on Apple Silicon macOS 14+ and Windows x64. Run the command in the
project folder after creating `.venv`.

| Platform | Create the environment | Install all Python packages |
| --- | --- | --- |
| macOS | `python3.12 -m venv .venv` | `./.venv/bin/python -m pip install -r requirements.txt` |
| Windows PowerShell | `py -3.12 -m venv .venv` | `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` |

Install Ollama and download its models using the platform steps below.
Voice and scanned PDF support use the native tools described in their setup
sections.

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

### Milestone 1 · Manual support pilot on one Mac

This pilot covers Wi-Fi connectivity, VPN connection, and printer queues.
Use your own local Mac and approved guides for the device or service being
tested. For VPN and printer cases, use an authorized test account or queue
if available. Keep passwords, one-time codes, internal addresses, and private
documents out of the test notes.

1. In **Resolution → Guided troubleshooting**, use **Describe the issue →
   Find issue** or choose the matching workflow. Record the first step and
   any clarification the app asks for. For Wi-Fi, start with **Wi-Fi & Internet**.
2. Follow the relevant read-only check or safe step. For Wi-Fi, use **Verify
   connection** and retry the original task. For VPN and printer, use
   **It worked** or **Still failing** after checking the outcome. Save the
   outcome only if you want it included in case history.
3. Score guidance and verification separately as **Pass**, **Fail**, or
   **Not tested**. A walkthrough can pass guidance. Mark live verification
   **Not tested** if the device, access, or fault was unavailable.

#### Wi-Fi connectivity

| ID | Scenario | Expected next step | Verification or handoff |
| --- | --- | --- | --- |
| W01 | Wi-Fi and the affected site work now | Run a baseline check and note that the failure is no longer observed. | Reopen the original site. Record an intermittent issue if it comes back. |
| W02 | Wi-Fi was switched off | On your local Mac, confirm Wi-Fi is off, switch it back on, and rerun the check. | Confirm the Mac reconnects and the original site opens. Hand off if it cannot rejoin. |
| W03 | Wi-Fi is connected but the Mac has no usable address | Walk through the symptom. Look for the address and default route before testing DNS. | A usable address, a route, and a working original task confirm recovery. Share the missing measurement if it persists. |
| W04 | Local connection works but a DNS lookup fails | Run the live DNS lookup during a suspected DNS failure and check whether the guide focuses on DNS. | Rerun the lookup and retry the affected site. Mark live recovery Not tested if the fault is unavailable. |
| W05 | The DNS and HTTPS probe works but one site still fails | Record the successful test host and ask whether only the affected site fails. | Retry the original site. If it still fails, share the scope and check results with the service owner. |

For W05, select **Wi-Fi & Internet → One website or service still fails** in
Resolution. Enter the affected hostname if known, select the DNS and HTTPS
comparison, and run the network check. The app shows the reported failure
alongside the comparison and provides handoff text. Retry the affected site
in your browser. Select **Still fails** or **Opens now** before clicking
**Verify connection**. The app contacts the fixed comparison site only.

#### VPN connection

| ID | Scenario | Expected next step | Verification or handoff |
| --- | --- | --- | --- |
| V01 | VPN times out before sign-in | Choose the before-sign-in observation, check local connectivity, then check the issued profile if connectivity is usable. | The approved VPN client connects and the original work resource opens. Share the timeout stage if it persists. |
| V02 | VPN rejects sign-in but the work portal accepts it | Choose the matching observation and check the approved VPN profile or access assignment. | Retry once with the approved profile when appropriate. Hand off with the sign-in stage and error code if blocked. |
| V03 | VPN asks for a verification method the user cannot use | Follow the organization's approved account or verification recovery process. | Confirm VPN and work-resource access after recovery. Contact IT if the user has no approved verification method. |
| V04 | VPN connects but one work resource fails | Confirm the approved address and check whether another authorized resource opens. | Retest the original resource. Hand off to its owner if the other resource works. |
| V05 | VPN connects but several work resources fail | Compare two authorized resources and report the failure pattern. | Confirm access to the affected resources. If several still fail, share the pattern with VPN support. |

#### Printer queues

Use a disposable test page for any real print attempt. Score the guidance
separately if a real queue or printer is unavailable.

| ID | Scenario | Expected next step | Verification or handoff |
| --- | --- | --- | --- |
| P01 | A test job is stuck and its queue shows Paused | Confirm the intended queue and printer before resuming the test job. | The page prints and the job leaves the queue. Share the queue state if it stays paused or stuck. |
| P02 | The printer shows offline on this Mac only | Check the selected queue and the Mac's connection or access to the printer. | Print a test page from this Mac. Hand off if the printer works elsewhere and the Mac still cannot print. |
| P03 | A shared printer is offline for multiple users | Check the shared printer and involve its owner if it stays unavailable. | Verify a test page prints after recovery. Use a walkthrough if you cannot confirm the multi-user symptom. |
| P04 | A waiting job coincides with a paper or device error | Check the physical printer's reported error and follow the device guidance or contact its owner. | Print a test page and confirm the job clears. Share the device error if it persists. |
| P05 | The approved printer is missing from the list | Check Printers & Scanners and confirm the approved queue name with IT if needed. | The intended queue appears and prints a test page. Hand off if the approved queue remains unavailable. |

Record one row per case using `ID | Guidance | Live verification | Evidence or
source | Actual outcome or handoff`. If a workflow cannot produce a useful
handoff, record that as a gap. The milestone is complete when all 15 rows have
an outcome and any failures are reproducible from the notes.

### Phase 1 · Controlled Resolution evaluation

The pilot benchmark uses 18 scenario types with four descriptions each.
Use the 54 development prompts for improvements and reserve the 18
holdout prompts for evaluation. The tests cover triage, clarification,
next steps, citations, verification, and handoff. The scenario file lists
the expected workflow and outcomes.

```bash
./.venv/bin/python -m benchmarks.resolution_pilot --split all --report /tmp/resolution-pilot-baseline.json
```

Use a new output filename each run. Omit `--split all` for a development-only
run. The report scores each stage and marks runtime errors separately.
These controlled cases exercise the Resolution API with fixture readings.
Live VPN and printer recovery require the relevant device or account.
The Week 9 document benchmark measures Qwen separately.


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

### Automatic repair recommendations

Under **Resolution → Automatic repairs**, select **Check and recommend**.
The app tests the local connection and probes DNS and direct HTTPS at
`example.com`. It recommends reviewing Wi-Fi power when the link is down
and macOS confirms Wi-Fi is off. If DNS returns no addresses and Wi-Fi has
manual DNS, it offers to review restoring automatic DNS. Healthy probe
results require no change. Other failures open guided troubleshooting with
the measured result. A recommended change still needs your approval.

### Developer setup on macOS and Windows

Open **Resolution → Automatic repairs → Developer setup**. Pick Python,
Git, Node.js/npm, Java, LLVM C/C++, SQLite, or PostgreSQL from the catalog
for the computer hosting the app. Selecting a tool checks its installed
version or previews an installation. Use **Check and review** to recheck
or to check an exact Windows version. Approve the preview to start
the operating system's package manager and confirm the installed result.
Keep the app running until setup finishes.

macOS uses an existing Homebrew installation and supports listed version
channels. The result shows where Homebrew installed the executables and
checks their versions from that folder. Windows uses an existing WinGet
installation and accepts an optional exact version from the selected
package in the WinGet source. Native installers can ask for input. The
Windows result checks WinGet's installed inventory. C/C++ projects may
also need the platform's linker and SDK. PostgreSQL setup verifies the
package or executables separately from running a database service.

Wi-Fi power, DNS, and Developer setup are the primary repair cards. Expand
**Other repairs and diagnostics** for the other tools.

### Live checks for ports, Python, and SQLite

In **Resolution → Automatic repairs → Other repairs and diagnostics**, select **TCP port**, **Python
dependency**, or **SQLite index** and click **Check current system**.
The TCP check reports who owns the port and identifies expected IT Support
and Ollama listeners. For another occupied port, it can suggest a port that
passed a temporary IPv4 loopback bind. Recheck the suggested port before use.
The Python check shows expected and installed versions for missing or
mismatched packages. The SQLite check reports whether the active index is
missing, busy, unreadable, damaged, or readable. It checks integrity read-only.
If the result needs attention, **Open troubleshooting** uses that reading to
suggest the next step.

Disposable repair scenarios run through
`./.venv/bin/python -m benchmarks.repair_validation --report /tmp/repair-fixtures.json`.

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
After a verified Wi-Fi, DNS, or proxy settings change, select **Verify
affected site** to open the guided connection check. Retry the original
site in your browser and record the result separately from the setting.

On the **Wi-Fi DNS settings** card, **Check setting** shows any manually
configured servers, the resolvers macOS reports for the Wi-Fi interface, and
the macOS default resolver. Select **Test DNS lookup at example.com** to see
the IPv4 and IPv6 addresses the system resolver returns for that hostname.
The resolver can return cached answers.

Use a spare Mac or a VM with a supported Wi-Fi device for fault injection.
The automated repair validation command includes a disposable DNS test.

### Detect and restore manual Wi-Fi proxies on macOS

Open **Resolution → Automatic repairs**. Select **Wi-Fi HTTPS proxy** or
**Wi-Fi HTTP proxy**, click **Check setting**, and choose **Save current as
baseline** once the setting is known to work. If you normally use a direct
connection, save **Off**. Each baseline belongs to the displayed Wi-Fi
service and network location.

The app checks for changes about every 20 seconds while its page is visible.
To check immediately, select **Check setting**. A mismatch shows **Changed**
and offers **Review baseline restore**. Review the current and saved values,
then approve. The app rereads the setting and offers **Review undo** for a
verified restore. Undo restores the previous enabled status and its server and
port if enabled. A saved **Off** state disables that manual proxy.

With a manual HTTPS proxy enabled, **Test HTTPS through proxy** tries
`example.com` through the configured server. The Wi-Fi & Internet probe tests
the direct path. Confirm the fix by reopening the affected site in your
browser. Manual authenticated proxies, automatic proxy scripts, and SOCKS
settings are outside this feature.

### Website block list

In Chrome, open `chrome://extensions`, turn on **Developer mode**, and use
**Load unpacked** to select this project's `browser-extension` folder. Open
`http://127.0.0.1:8000` in that Chrome profile and go to **Resolution →
Automatic repairs → Website block list**. Use the exact address shown above
for the local app.

Enter `example.org`, choose **Review rule**, and approve the block. Open the
site in another tab in the same profile. The Chrome request should be blocked
while `example.com` remains available. To undo, enter `example.org` again,
choose **Review rule → Approve unblock**, then retry it. The rules persist in
that profile and apply to the exact hostname for page visits.

Expand **macOS Screen Time restrictions → Open macOS System Settings** to
manage native website restrictions separately. Choose **Screen Time** and use
Apple's website restriction controls to add or remove the site. Chrome rule
status in the app comes from the Chrome extension.

## macOS v1 demo and verification

1. Start the app and confirm that `/health` returns `{"status":"ok"}`.
2. Open **Resolution → Automatic repairs → Check and recommend**. On a healthy
   connection, expect a successful probe and no recommended setting change.
3. Under **Developer setup**, select an installed tool such as SQLite CLI.
   Confirm the package version and executable path. For a missing tool, inspect
   the install preview before approving any change.
4. Add an approved guide and ask a question whose answer contains a number or
   condition. Open the citation to confirm the source. Ask a question about an
   absent fact and check that the assistant says it could not find an answer.

See the [v1 closeout](results/macos-v1-closeout.md) for measured results and
the remaining hardware checks.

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
