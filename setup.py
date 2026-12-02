"""Install the Python environment, Ollama, and models for IT Support."""

import hashlib
import http.client
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import venv
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
MODELS = ("qwen3:4b", "qwen3:1.7b", "nomic-embed-text:v1.5")
RELEASE = "https://github.com/ollama/ollama/releases/download/v0.40.4"
MAC_SHA256 = "a4ceae4b2aaf18df37ebcbfb56ba3a37a87838631112d66c2be07268693c8d58"
WINDOWS_SHA256 = "45fcd47d70dd047ab95736802e71a7497ef1a473a50470471fc2fb0eb90badde"


def install_python(windows: bool) -> None:
    environment = ROOT / ".venv"
    python = environment / ("Scripts/python.exe" if windows else "bin/python")
    if not python.is_file():
        print("Creating the Python 3.12 virtual environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    version = subprocess.check_output([python, "-c", "import sys; print(sys.version_info[:2])"], text=True)
    if version.strip() != "(3, 12)":
        raise RuntimeError("The existing .venv uses a different Python version. Move it aside and run setup with Python 3.12.")
    print("Installing Python requirements…", flush=True)
    subprocess.run([python, "-m", "pip", "install", "-r", ROOT / "requirements.txt"], cwd=ROOT, check=True)


def download_asset(filename: str, digest: str, directory: Path) -> Path:
    print(f"Downloading official Ollama installer: {filename}…", flush=True)
    destination = directory / filename
    with urlopen(f"{RELEASE}/{filename}", timeout=60) as response, destination.open("wb") as output:
        shutil.copyfileobj(response, output, 1024 * 1024)
    with destination.open("rb") as downloaded:
        if hashlib.file_digest(downloaded, "sha256").hexdigest() != digest:
            raise RuntimeError("The Ollama installer checksum did not match. Run setup again to retry.")
    return destination


def mac_ollama() -> Path:
    runtime = ROOT / ".ollama-runtime"
    binary = runtime / "ollama"
    if binary.is_file():
        return binary
    if runtime.exists() and any(runtime.iterdir()):
        raise RuntimeError("The existing .ollama-runtime is incomplete. Move that folder aside and rerun setup.")
    with TemporaryDirectory(prefix=".ollama-setup-", dir=ROOT) as directory:
        temporary = Path(directory)
        archive = download_asset("ollama-darwin.tgz", MAC_SHA256, temporary)
        unpacked = temporary / "runtime"
        unpacked.mkdir()
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(unpacked, filter="data")
        if not (unpacked / "ollama").is_file():
            raise RuntimeError("The Ollama archive did not contain its expected CLI.")
        unpacked.rename(runtime)
    return binary


def windows_ollama() -> Path | None:
    home = os.environ.get("LOCALAPPDATA")
    if home:
        binary = Path(home) / "Programs" / "Ollama" / "ollama.exe"
        if binary.is_file():
            return binary
    if binary := shutil.which("ollama.exe"):
        return Path(binary)
    return None


def install_windows_ollama() -> Path:
    if binary := windows_ollama():
        return binary
    with TemporaryDirectory(prefix="ollama-setup-") as directory:
        installer = download_asset("OllamaSetup.exe", WINDOWS_SHA256, Path(directory))
        print("Complete the Ollama installer window if it appears.", flush=True)
        subprocess.run([installer], check=True)
    if binary := windows_ollama():
        return binary
    raise RuntimeError("Ollama CLI was not found after installation. Open a new PowerShell window and rerun setup.")


def installed_models(port: int) -> set[str] | None:
    connection = http.client.HTTPConnection(HOST, port, timeout=2)
    try:
        connection.request("GET", "/api/tags")
        response = connection.getresponse()
        if response.status != 200:
            return None
        models = json.load(response)["models"]
        if not isinstance(models, list) or any(not isinstance(row, dict) or not isinstance(row.get("name"), str) for row in models):
            return None
        return {row["name"] for row in models}
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return None
    finally:
        connection.close()


def available_port() -> int:
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        return listener.getsockname()[1]


def ensure_models(binary: Path, windows: bool, default_port: int) -> None:
    port = default_port if windows else available_port()
    env = os.environ | {"OLLAMA_HOST": f"{HOST}:{port}", "OLLAMA_NO_CLOUD": "1", "OLLAMA_NOPRUNE": "1"}
    if not windows:
        models = ROOT / "models"
        models.mkdir(exist_ok=True)
        env["OLLAMA_MODELS"] = str(models)
    with TemporaryFile(mode="w+b") as log:
        server = None
        try:
            present = installed_models(port) if windows else None
            if present is None:
                server = subprocess.Popen([binary, "serve"], cwd=ROOT, env=env,
                                          stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    present = installed_models(port)
                    if present is not None or server.poll() is not None:
                        break
                    time.sleep(0.25)
                if present is None:
                    log.seek(max(0, log.seek(0, os.SEEK_END) - 1500))
                    detail = log.read().decode(errors="replace").strip()
                    raise RuntimeError(f"Ollama did not start on port {port}.\n{detail}".rstrip())
            for model in MODELS:
                if model in present:
                    print(f"Already installed: {model}", flush=True)
                else:
                    print(f"Downloading model: {model}…", flush=True)
                    subprocess.run([binary, "pull", model], cwd=ROOT, env=env, check=True)
            missing = set(MODELS) - (installed_models(port) or set())
            if missing:
                raise RuntimeError("Ollama could not confirm these models: " + ", ".join(sorted(missing)))
        finally:
            if server is not None and server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main() -> int:
    try:
        from backend.local_settings import OLLAMA_PORT

        if sys.version_info[:2] != (3, 12):
            raise RuntimeError("Run setup with Python 3.12.")
        windows = sys.platform == "win32"
        machine = platform.machine().lower()
        mac_major = int((platform.mac_ver()[0] or "0").split(".")[0])
        if not ((windows and machine in {"amd64", "x86_64"}) or
                (sys.platform == "darwin" and machine == "arm64" and mac_major >= 14)):
            raise RuntimeError("Use Windows x64 or Apple Silicon macOS 14 or newer.")
        install_python(windows)
        binary = install_windows_ollama() if windows else mac_ollama()
        ensure_models(binary, windows, OLLAMA_PORT)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(f"Setup failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Setup interrupted. Run it again to finish.", file=sys.stderr)
        return 130

    print("Setup complete.")
    if windows:
        print(r"Open Ollama from Start if it is closed, then run .\.venv\Scripts\python.exe run_local.py")
    else:
        print("Start IT Support with ./.venv/bin/python run_local.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
