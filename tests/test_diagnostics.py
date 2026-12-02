import asyncio
import shutil
import sqlite3
import subprocess
from contextlib import closing

import httpx
import pytest

from backend import diagnostics, documents, main


def make_request(method, path, *, peer="127.0.0.1", host="127.0.0.1", **kwargs):
    async def call():
        transport = httpx.ASGITransport(app=main.app, client=(peer, 50133))
        async with httpx.AsyncClient(transport=transport, base_url=f"http://{host}") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(call())


def test_catalog_lists_the_week_3_checks_and_connectivity():
    data = make_request("GET", "/diagnostics").raise_for_status().json()
    checks = data["checks"]
    assert [check["feature"] for check in checks if check["id"] != "connectivity"] == list(range(20, 34))
    assert {"id": "connectivity", "feature": 24, "label": "Wi-Fi & Internet"} in checks
    assert len({check["id"] for check in checks}) == 15


@pytest.mark.parametrize("options", [
    {"peer": "192.0.2.10"},
    {"host": "other.example"},
    {"headers": {"origin": "http://other.example"}},
])
def test_rejects_nonlocal_access(options):
    response = make_request("POST", "/diagnostics/run", json={"check": "cpu"}, **options)
    assert response.status_code == 403


@pytest.mark.parametrize("payload", [
    {"check": "sh"},
    {"check": "ports", "port": 65536},
    {"check": "ports", "port": "8000"},
    {"check": "ports", "target": "example.com"},
    {"check": "hardware", "port": 8000},
    {"check": "logs", "command": "cat"},
    {"check": "dns", "probe_internet": True},
    {"check": "connectivity", "probe_internet": "true"},
    {"check": "connectivity", "target": "other.example"},
])
def test_rejects_non_catalog_checks_and_invalid_parameters(payload):
    response = make_request("POST", "/diagnostics/run", json=payload)
    assert response.status_code == 422


def test_ports_report_named_process_owners(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")

    def command(*args, **options):
        assert "-iTCP:9001" in args
        return "p305\ncOllama\np305\ncOllama\np407\ncpython"

    monkeypatch.setattr(diagnostics, "command", command)
    monkeypatch.setattr(diagnostics, "available_loopback_port", lambda _: 8081)
    data = make_request("POST", "/diagnostics/run", json={"check": "ports", "port": 9001}).json()
    assert data["finding"]["details"] == {
        "TCP 9001": "Ollama (PID 305), python (PID 407)", "Suggested IPv4 loopback port": 8081,
    }


def test_configured_api_port_recognizes_its_own_listener(monkeypatch):
    monkeypatch.setenv("PERSONAL_AI_API_PORT", "8000")
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "listeners", lambda _: [f"python (PID {diagnostics.os.getpid()})"])
    reading = make_request("POST", "/diagnostics/run", json={"check": "ports", "port": 8000}).json()["finding"]
    assert reading["details"]["Expected listener"] == "IT Support"
    assert "Suggested IPv4 loopback port" not in reading["details"]


def test_log_counts_exclude_messages(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "command", lambda *a, **kw: (
        '{"messageType":"Error","eventMessage":"example private log"}\n'
        '{"messageType":"Fault","eventMessage":"example private log"}\n'
        '{"messageType":"Default","eventMessage":"example private log"}\n'
    ))
    response = make_request("POST", "/diagnostics/run", json={"check": "logs"})
    assert response.json()["finding"]["details"] == {"Errors": 1, "Faults": 1}
    assert "private log" not in response.text


def test_database_handles_missing_and_open_indexes_without_writing(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    path = tmp_path / "name with spaces.sqlite3"
    monkeypatch.setattr(documents, "DATABASE_PATH", path)
    body = {"check": "database"}
    missing = make_request("POST", "/diagnostics/run", json=body).json()["finding"]
    assert missing["status"] == "unavailable"
    assert missing["details"]["Index status"] == "Missing"
    assert not path.exists()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE fixture (value TEXT)")
        db.execute("INSERT INTO fixture VALUES ('private fixture')")
    before = path.read_bytes()
    response = make_request("POST", "/diagnostics/run", json=body)
    assert response.json()["finding"]["details"]["Schema objects"] == 1
    assert response.json()["finding"]["details"]["Quick integrity check"] == "Passed"
    assert response.json()["finding"]["details"]["Index status"] == "Readable"
    assert "private fixture" not in response.text
    assert path.read_bytes() == before


def test_database_reports_a_corrupt_index_without_changing_it(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    path = tmp_path / "damaged.sqlite3"
    content = b"not a sqlite index" * 256
    path.write_bytes(content)
    monkeypatch.setattr(documents, "DATABASE_PATH", path)
    result = make_request("POST", "/diagnostics/run", json={"check": "database"}).raise_for_status().json()["finding"]
    assert result["status"] == "attention"
    assert result["details"]["Quick integrity check"] == "Failed"
    assert result["details"]["Index status"] == "Damaged"
    assert path.read_bytes() == content

def test_git_reports_worktree_lock_and_local_author_without_changing_them(monkeypatch, tmp_path):
    git = shutil.which("git")
    if not git:
        pytest.skip("Git executable unavailable")
    monkeypatch.setattr(diagnostics, "PROJECT", tmp_path)

    def setup(*args):
        subprocess.run(
            [git, "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={tmp_path / 'no-hooks'}", *args],
            cwd=tmp_path, check=True, capture_output=True,
        )

    setup("init", "-b", "main")
    setup("config", "--local", "user.name", "Fixture Author")
    setup("config", "--local", "user.email", "fixture@example.invalid")
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("initial\n")
    setup("add", "tracked.txt")
    setup("commit", "-m", "Initial fixture")
    args = {"check": "git"}
    clean = make_request("POST", "/diagnostics/run", json=args).raise_for_status().json()["finding"]
    assert clean["status"] == "ok"
    assert clean["details"]["Repository-local author name set"] is True
    assert "Fixture Author" not in str(clean)

    setup("config", "--local", "--unset", "user.name")
    tracked.write_text("edited\n")
    lock = tmp_path / ".git/index.lock"
    lock.write_text("lock fixture")
    index = (tmp_path / ".git/index").read_bytes()
    result = make_request("POST", "/diagnostics/run", json=args).raise_for_status().json()["finding"]
    assert result["status"] == "attention"
    assert result["details"]["Worktree has changes"] is True
    assert result["details"]["Index lock present"] is True
    assert result["details"]["Repository-local author name set"] is False
    assert lock.read_text() == "lock fixture"
    assert (tmp_path / ".git/index").read_bytes() == index


def test_python_reports_missing_and_conflicting_direct_requirements(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics, "PROJECT", tmp_path)
    (tmp_path / "requirements.txt").write_text(
        "# fixture\npytest>=5 # available\nwrong-version==2.0\nabsent-package\n"
        "skip-marker; python_version < '2'\n-r indirect.txt\n"
    )

    def version(name):
        versions = {"pytest": "9.2.0", "wrong-version": "1.0"}
        if name not in versions:
            raise diagnostics.metadata.PackageNotFoundError(name)
        return versions[name]

    monkeypatch.setattr(diagnostics.metadata, "version", version)
    result = make_request("POST", "/diagnostics/run", json={"check": "python"}).raise_for_status().json()["finding"]
    assert result["status"] == "attention"
    assert result["details"]["Direct requirements checked"] == 3
    assert result["details"]["Missing packages"] == 1
    assert result["details"]["Example missing packages"] == "absent-package"
    assert result["details"]["Packages outside required versions"] == 1
    assert result["details"]["Example version mismatches"] == "wrong-version"
    assert result["details"]["Requirements not checked"] == 1
    assert result["details"]["Required · wrong-version"] == "==2.0"
    assert result["details"]["Installed · wrong-version"] == "1.0"
    assert result["details"]["Installed · absent-package"] == "Missing"


def test_timeout_omits_command_and_releases_check_slot(monkeypatch):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")

    def timeout(*args, **options):
        raise subprocess.TimeoutExpired("sensitive details", 5)

    monkeypatch.setattr(diagnostics, "command", timeout)
    for _ in range(3):
        response = make_request("POST", "/diagnostics/run", json={"check": "cpu"})
        assert response.json()["finding"]["status"] == "unavailable"
        assert "sensitive details" not in response.text


@pytest.mark.parametrize("inventory_ready", [True, False])
def test_docker_accesses_only_the_local_socket(monkeypatch, tmp_path, inventory_ready):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(diagnostics.Path, "is_socket", lambda path: path == tmp_path / ".docker/run/docker.sock")
    monkeypatch.setattr(diagnostics.shutil, "which", lambda tool: "/local/bin/docker")

    def command(*args, **options):
        socket = str(tmp_path / ".docker/run/docker.sock")
        if args[0] == "/usr/bin/curl":
            assert socket in args
            assert args[-1] == "http://localhost/_ping"
            assert "--disable" in args
            return "OK"
        assert args == ("/local/bin/docker", "--host", f"unix://{socket}",
                        "container", "ls", "--all", "--format", "{{.State}}")
        if not inventory_ready:
            raise diagnostics.CheckUnavailable("Fixture inventory error")
        return "running\nexited\ndead"

    monkeypatch.setattr(diagnostics, "command", command)
    response = make_request("POST", "/diagnostics/run", json={"check": "docker"})
    finding = response.json()["finding"]
    assert finding["status"] == "ok"
    if inventory_ready:
        assert finding["details"]["Running containers"] == 1
        assert finding["details"]["Exited containers"] == 1
        assert finding["details"]["Dead containers"] == 1
    else:
        assert finding["details"]["Container states"] == "Unavailable"
        assert "Exited containers" not in finding["details"]


def test_node_checks_direct_runtime_packages_and_lockfile(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(diagnostics, "PROJECT", tmp_path)
    monkeypatch.setattr(diagnostics.shutil, "which", lambda tool: f"/local/bin/{tool}")
    monkeypatch.setattr(diagnostics, "command", lambda path, option: "v20.0.0" if path.endswith("node") else "10.0.0")
    manifest = tmp_path / "package.json"
    manifest.write_text(
        '{"dependencies":{"@fixture/runtime":"^1.0.0","optional":"^2.0.0"},'
        '"optionalDependencies":{"optional":"^2.0.0"},"devDependencies":{"tests":"^1.0.0"}}'
    )
    lock = tmp_path / "package-lock.json"
    lock.write_text('{"lockfileVersion":3,"packages":{"":{}}}')
    check = {"check": "node"}
    finding = make_request("POST", "/diagnostics/run", json=check).raise_for_status().json()["finding"]
    assert finding["status"] == "attention"
    assert finding["details"]["Missing direct runtime packages"] == 1
    assert finding["details"]["Example missing runtime packages"] == "@fixture/runtime"
    assert finding["details"]["npm lockfile"] == "Readable"

    installed = tmp_path / "node_modules/@fixture/runtime"
    installed.mkdir(parents=True)
    (installed / "package.json").write_text("{}")
    finding = make_request("POST", "/diagnostics/run", json=check).raise_for_status().json()["finding"]
    assert finding["status"] == "ok"
    assert finding["details"]["Missing direct runtime packages"] == 0
    lock.write_text('{"lockfileVersion":3,"packages":null}')
    finding = make_request("POST", "/diagnostics/run", json=check).raise_for_status().json()["finding"]
    assert finding["status"] == "attention"
    assert finding["details"]["npm lockfile"] == "Unreadable or invalid"
