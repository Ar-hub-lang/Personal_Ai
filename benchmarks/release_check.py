"""Run the macOS release checks without opening the active app's databases."""

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx


ROOT = Path(__file__).resolve().parents[1]
MODELS = ("qwen3:1.7b", "qwen3:4b")
COLLECTION = Path("collections/it-support")


def stage_project(directory: Path, archive: Path | None) -> Path:
    project = directory / ROOT.name
    project.mkdir()
    exclude = shutil.ignore_patterns("__pycache__", "*.pyc", "*.sqlite3*", ".DS_Store")
    for name in ("backend", "benchmarks", "collections", "frontend", "memory", "speech", "tests", "training"):
        shutil.copytree(ROOT / name, project / name, ignore=exclude)
    for name in (".ollama-runtime", "models"):
        (project / name).symlink_to(ROOT / name, target_is_directory=True)
    for name in ("run_local.py", "README.md", "requirements.txt"):
        shutil.copy2(ROOT / name, project / name)
    if archive:
        (directory / "Personal_Ai_archive").symlink_to(archive, target_is_directory=True)
    return project


def model_service(port: int, process: subprocess.Popen) -> dict:
    deadline = time.monotonic() + 30
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False) as client:
        while process.poll() is None and time.monotonic() < deadline:
            try:
                version = client.get("/api/version").raise_for_status().json()["version"]
                available = {model["name"]: model["digest"] for model in client.get("/api/tags").raise_for_status().json()["models"]}
            except httpx.HTTPError:
                time.sleep(.15)
                continue
            missing = set(MODELS) - available.keys()
            if missing:
                raise RuntimeError("Missing local models: " + ", ".join(sorted(missing)))
            return {"ollama": version, "models": {model: available[model] for model in MODELS},
                    "hardware": platform.machine(), "macos": platform.mac_ver()[0]}
    raise RuntimeError("The isolated Ollama did not become ready. See ollama.log.")


def run_module(project: Path, output: Path, name: str, env: dict, module: str, *args) -> int:
    print(f"Running {name}", flush=True)
    with (output / f"{name}.log").open("w", encoding="utf-8") as log:
        return subprocess.run([sys.executable, "-m", module, *map(str, args)], cwd=project, env=env,
                              stdout=log, stderr=subprocess.STDOUT).returncode


def verify(project: Path, output: Path, scope: str) -> bool:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = os.environ.copy()
    for name in ("IT_SUPPORT_PRODUCT", "PERSONAL_AI_COLLECTION", "PERSONAL_AI_DOCUMENT_DB",
                 "PERSONAL_AI_MEMORY_DB", "PERSONAL_AI_API_PORT", "IT_SUPPORT_MODEL"):
        env.pop(name, None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PERSONAL_AI_OLLAMA_PORT=str(port), OLLAMA_NOPRUNE="1")
    ollama_env = env | {"OLLAMA_HOST": f"127.0.0.1:{port}", "OLLAMA_MODELS": str(project / "models"),
                       "OLLAMA_NO_CLOUD": "1", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1"}
    with (output / "ollama.log").open("w", encoding="utf-8") as log:
        service = subprocess.Popen([str(project / ".ollama-runtime/ollama"), "serve"], cwd=project,
                                   env=ollama_env, stdout=log, stderr=subprocess.STDOUT)
        try:
            metadata = model_service(port, service)
            metadata["scope"] = scope
            (output / "environment.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            index = project / COLLECTION / "index/documents.sqlite3"
            index.parent.mkdir(parents=True, exist_ok=True)
            rag_env = env | {"PERSONAL_AI_COLLECTION": "1", "IT_SUPPORT_PRODUCT": "1", "RAG_EVIDENCE_IDS": "1",
                             "RAG_PARTWISE_EVIDENCE": "1", "RAG_SECTION_CHUNKS": "0"}
            if run_module(project, output, "index", rag_env | {"PERSONAL_AI_DOCUMENT_DB": str(index)},
                          "backend.document_intake", COLLECTION / "documents", "--sources", COLLECTION / "sources.json"):
                raise RuntimeError("The benchmark collection could not be indexed. See index.log.")
            passed = True
            if scope in ("all", "models"):
                for model in MODELS:
                    for split in ("tuning", "holdout"):
                        name = f"qwen-{model.split(':')[1]}-{split}"
                        report = output / f"{name}.json"
                        flags = ("--noisy",) if split == "tuning" else ()
                        status = run_module(project, output, name, rag_env, "benchmarks.it_collection_eval",
                                            "--model", model, "--split", split, "--index", index, "--report", report, *flags)
                        if status or json.loads(report.read_text(encoding="utf-8"))["summary"]["runtime_errors"]:
                            passed = False
            if scope in ("all", "tests"):
                status = run_module(project, output, "pytest", env, "pytest", "tests", "-q",
                                    f"--junitxml={output / 'pytest.xml'}")
                comparison = project / "results/comparison.md"
                if comparison.exists():
                    shutil.copy2(comparison, output / "acceptance-comparison.md")
                passed = passed and status == 0
            return passed
        finally:
            if service.poll() is None:
                service.terminate()
                try:
                    service.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the verification logs and scores.")
    parser.add_argument("--only", choices=("all", "tests", "models"), default="all")
    parser.add_argument("--archive", type=Path, help="Optional Personal_Ai_archive folder for the historical reader checks.")
    args = parser.parse_args()
    if platform.system() != "Darwin":
        parser.error("The release verification is scoped to macOS.")
    if not (ROOT / ".ollama-runtime/ollama").is_file():
        parser.error("Set up the project's bundled local Ollama first.")
    archive = args.archive.resolve() if args.archive else ROOT.parent / "Personal_Ai_archive"
    if args.archive and not archive.is_dir():
        parser.error("Choose an existing Personal_Ai_archive directory.")
    output = args.output.resolve()
    try:
        output.mkdir(mode=0o700, parents=True)
        with TemporaryDirectory(prefix="it-support-release-") as temporary:
            project = stage_project(Path(temporary).resolve(), archive if archive.is_dir() else None)
            passed = verify(project, output, args.only)
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"Release verification failed: {error}\n")
    print(f"Reports: {output}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
