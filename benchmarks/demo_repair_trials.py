"""Repeat the approved macOS demo repair with both local Qwen models."""

import argparse
import asyncio
import json
import platform
import plistlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import httpx

from backend import macos_repair_demo, main as api


MODELS = ("qwen3:1.7b", "qwen3:4b")
PREFIX = "/repairs/macos-demo"
ORIGIN = "http://127.0.0.1"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def trial(client, demo, model, number):
    def preference():
        prefs = plistlib.loads(demo.defaults("export", demo.domain, "-"))
        require(prefs.get("HarnessMarker") is True, "The unrelated test preference was changed.")
        return prefs.get(macos_repair_demo.KEY)

    async def post(action, **body):
        return (await client.post(f"{PREFIX}/{action}", json=body)).raise_for_status().json()

    row = {"model": model, "trial": number, "model_status": "not_run", "verified": False,
           "undo_verified": False, "cleanup_verified": False}
    started = perf_counter()
    try:
        require(preference() is None, "The disposable preference was already present.")
        await post("seed", approved=True)
        require(preference() is False, "Could not establish the test fault.")
        preview_started = perf_counter()
        preview = await post("preview", model=model)
        row["model_seconds"] = round(perf_counter() - preview_started, 3)
        row["model_status"] = preview["model_status"]
        require(preview["domain"] == demo.domain and preview["key"] == macos_repair_demo.KEY
                and (preview["before"], preview["expected"]) == ("Off", "On") and preference() is False,
                "The preview did not match the untouched preference.")
        if preview["recommended"]:
            result = await post("auto-repair", approval=preview["approval"], approved=True)
            row["verified"] = result["verified"] and preference() is True
            require(row["verified"], "The preference did not verify as On.")
            status = (await client.get(f"{PREFIX}/status")).raise_for_status().json()
            undone = await post("rollback", approved=True, repair_id=status["rollback_id"])
            row["undo_verified"] = undone["verified"] and preference() is False
            require(row["undo_verified"], "Undo did not restore Off.")
    except (RuntimeError, httpx.HTTPError) as error:
        row["error"] = str(error)
    finally:
        try:
            if preference() is not None:
                await post("reset", approved=True)
            row["cleanup_verified"] = preference() is None
        except (RuntimeError, httpx.HTTPError) as error:
            row["cleanup_error"] = str(error)
    row["seconds"] = round(perf_counter() - started, 3)
    return row


async def run_trials(repeats):
    with TemporaryDirectory(prefix="it-support-demo-trials-") as temporary:
        previous_manager = macos_repair_demo.manager
        domain = f"com.localitsupport.repair-trials-{uuid4().hex}"
        demo = macos_repair_demo.MacRepairDemo(domain, Path(temporary).resolve() / "audit")
        demo.defaults("write", domain, "HarnessMarker", "-bool", "true")
        macos_repair_demo.manager = demo
        try:
            transport = httpx.ASGITransport(app=api.app)
            async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
                available = (await client.get("/models")).raise_for_status().json()["models"]
                require(set(MODELS).issubset(available), "Start local Ollama with both Qwen models before running the benchmark.")
                rows = []
                for model in MODELS:
                    for number in range(1, repeats + 1):
                        row = await trial(client, demo, model, number)
                        rows.append(row)
                        print(model, number, row["model_status"], "verified" if row["verified"] else "unverified", flush=True)
                        if not row["cleanup_verified"]:
                            return rows
                return rows
        finally:
            macos_repair_demo.manager = previous_manager
            demo.defaults("delete", domain)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True, help="New JSON report path.")
    args = parser.parse_args()
    if platform.system() != "Darwin" or args.repeats < 1:
        parser.error("Run on macOS with at least one trial per model.")
    with args.output.open("x", encoding="utf-8") as report:
        rows = asyncio.run(run_trials(args.repeats))
        json.dump({"scenario": "app_owned_macos_preference", "rows": rows}, report, indent=2)
        report.write("\n")
    return 0 if len(rows) == 2 * args.repeats and all(row["verified"] and row["undo_verified"]
                                                      and row["cleanup_verified"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
