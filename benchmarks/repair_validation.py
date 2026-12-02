"""Verify repair and undo through disposable or controlled test targets."""

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = (
    ("TCP listener", "native", "test_port_repair.py::test_port_repair_detects_releases_verifies_and_restores_same_native_port"),
    ("Python dependency", "native", "test_python_dependency_repair.py::test_offline_dependency_repair_verifies_import_and_restores_exact_original"),
    ("SQLite copy", "native", "test_sample_repairs.py::test_native_fixture_repair_approval_verification_undo_and_cleanup[sqlite]"),
    ("Loopback DNS fixture", "native", "test_sample_repairs.py::test_native_fixture_repair_approval_verification_undo_and_cleanup[dns]"),
    ("Finder preference in a test domain", "native", "test_finder_repair.py::test_native_filename_preference_round_trip_in_disposable_domain"),
    ("Wi-Fi power", "controlled", "test_network_repair.py::test_explicit_approval_verify_and_exact_undo_after_restart[wifi]"),
    ("Wi-Fi DNS repair", "controlled", "test_network_repair.py::test_wifi_dns_repair_rechecks_native_settings_and_restores_both_servers"),
    ("Ollama restart", "controlled", "test_automatic_repairs.py::test_approved_repair_verifies_and_only_undoes_its_own_process"),
    ("macOS demo preference", "controlled", "test_macos_repair_demo.py::test_mac_demo_seed_preview_apply_undo_and_cleanup"),
)
MANUAL = (
    "Wi-Fi DNS change and undo on a spare Mac or suitable VM",
    "Host CPU/RAM pressure, a full test volume, and Docker faults on an isolated target",
)


def run() -> dict:
    with TemporaryDirectory(prefix="it-repair-validation-") as directory:
        xml = Path(directory) / "pytest.xml"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", f"--junitxml={xml}",
             *(f"tests/{node}" for _, _, node in SCENARIOS)],
            cwd=ROOT, check=False,
        )
        records = ET.parse(xml).getroot().iter("testcase") if xml.exists() else ()
        by_name = {(case.attrib["classname"].split(".")[-1], case.attrib["name"]): case for case in records}

    cases = []
    for scenario, environment, node in SCENARIOS:
        file, name = node.split("::")
        test = by_name.get((Path(file).stem, name))
        status = "passed"
        item = {"scenario": scenario, "environment": environment, "test": node}
        if test is None or test.find("error") is not None:
            status = "harness_error"
        elif test.find("skipped") is not None:
            status = "skipped"
        elif test.find("failure") is not None:
            status = "repair_failure"
        if test is not None:
            item["seconds"] = float(test.get("time", 0))
        cases.append({**item, "status": status, "attempted": status in {"passed", "repair_failure"}})
    cases.extend({"scenario": scenario, "environment": "isolated machine", "status": "manual", "attempted": False}
                 for scenario in MANUAL)
    return {"pytest_exit_code": result.returncode, "summary": dict(Counter(case["status"] for case in cases)),
            "attempted": sum(case["attempted"] for case in cases), "cases": cases}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True, help="Write the scenario results to this new JSON file.")
    args = parser.parse_args()
    with args.report.open("x", encoding="utf-8") as destination:
        report = run()
        json.dump(report, destination, indent=2)
        destination.write("\n")
    print(json.dumps(report["summary"]))
    return int(report["pytest_exit_code"] != 0 or bool(report["summary"].get("harness_error")))


if __name__ == "__main__":
    raise SystemExit(main())
