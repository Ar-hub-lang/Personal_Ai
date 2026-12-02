"""Evaluate controlled triage and follow-up behavior in the local Resolution API."""

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from backend import main, resolution
from backend.diagnostic_result import Finding
from backend.network_diagnostics import STAGE, NetworkStage

CASES = Path(__file__).with_name("resolution_pilot_cases.json")
LOCAL = Finding("Usable local address and default route.", {STAGE: NetworkStage.LOCAL})
ONLINE = Finding("The comparison site responded over HTTPS.", {STAGE: NetworkStage.COMPLETE})
READINGS = {
    "local": LOCAL,
    "link": Finding("No active network adapter.", {STAGE: NetworkStage.LINK}, "attention"),
    "address": Finding("No usable local address.", {STAGE: NetworkStage.ADDRESS}, "attention"),
    "dns": Finding("The test hostname did not resolve.", {STAGE: NetworkStage.DNS}, "attention"),
    "affected-site": ONLINE,
}


async def post(client, path, body):
    response = await client.post(f"/resolution/{path}", json=body)
    return response.raise_for_status().json()


async def evaluate(client, case, prompt):
    result = await post(client, "classify", {"description": prompt})
    selection = result["selection"]
    if "clarify" in case:
        choices = {choice.get("check") or choice["workflow"] for choice in result["choices"]}
        return {"triage": selection is None and bool(result["question"]) and choices == set(case["clarify"])}
    route = {key: case[key] for key in ("check", "workflow", "symptom") if key in case}
    stages = {"triage": bool(selection) and all(selection.get(key) == value for key, value in route.items())}
    if not stages["triage"]:
        return stages

    if "workflow" in case:
        observation = case.get("observation")
        body = {**route, "observation": observation} if observation else route
        with patch.object(resolution, "supporting_check", return_value=LOCAL):
            guide = await post(client, "guide", body)
        stages["clarification"] = bool(guide["follow_up"]["question"]) and guide["follow_up"]["selected"] == observation
        term = "work resource" if case["workflow"] == "vpn" else "test page"
        stages["verification"] = term in guide["verification"].lower()
        outcome = await post(client, "outcome", {**route, "outcome": "still-failing"})
        stages["handoff"] = bool(outcome["escalation"] and outcome["escalation"]["next_step"] and not outcome["saved"])
    else:
        reading = READINGS[case["finding"]]
        recovered = ONLINE if case.get("verify") == "verified" else LOCAL
        probe = case["finding"] in {"dns", "affected-site"}
        body = {**route, "probe_internet": probe}
        affected = case["finding"] == "affected-site"
        if affected:
            body["site_issue"] = selection.get("site_issue") is True
            stages["triage"] = body["site_issue"]
        readings = [reading] * 4 if affected else [reading, recovered]
        with patch.object(resolution, "measure", side_effect=readings):
            guide = await post(client, "plan", body)
            if "verify" in case:
                outcome = await post(client, "verify", {"snapshot": guide["snapshot"], "probe_internet": probe})
                stages["verification"] = outcome["state"] == case["verify"]
            if affected:
                observed = {"snapshot": guide["snapshot"], "probe_internet": True}
                states = []
                for opened in (None, False, True):
                    outcome = await post(client, "verify", {**observed, "site_opened": opened})
                    states.append(outcome["state"])
                stages["verification"] = states == ["inconclusive", "needs_attention", "reported_resolved"]
        if "handoff" in case:
            stages["handoff"] = bool(guide["escalation"])
    if "first" in case:
        first = next(iter(guide["steps"]), {})
        stages["guidance"] = first.get("title") == case["first"]
        if case.get("source"):
            stages["citation"] = bool(first.get("source", {}).get("url"))
    return stages


async def run(splits):
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    results = []
    transport = httpx.ASGITransport(app=main.app, client=("127.0.0.1", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        with TemporaryDirectory(prefix="resolution-pilot-") as directory:
            store = resolution.experience.ExperienceStore(Path(directory) / "cases" / "experience.sqlite3")
            with patch.object(resolution.experience, "store", store):
                for case in cases:
                    for index, prompt in enumerate(case["prompts"], 1):
                        split = "holdout" if index == len(case["prompts"]) else "development"
                        if split not in splits:
                            continue
                        row = {"id": f"{case['id']}-{index}", "split": split, "prompt": prompt}
                        try:
                            stages = await evaluate(client, case, prompt)
                            row.update(stages=stages, status="pass" if all(stages.values()) else "fail")
                        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
                            row.update(status="error", error=str(error))
                        results.append(row)
    summary = {}
    for split in splits:
        rows = [row for row in results if row["split"] == split]
        stage_results = {}
        for name in sorted({name for row in rows for name in row.get("stages", {})}):
            measured = [row["stages"][name] for row in rows if name in row.get("stages", {})]
            stage_results[name] = {"passed": sum(measured), "attempted": len(measured)}
        by_issue = {
            name: dict(Counter(row["status"] for row in rows if row["id"].startswith(prefix)))
            for prefix, name in (("W", "Wi-Fi"), ("V", "VPN"), ("P", "Printer"))
        }
        summary[split] = {"total": len(rows), **Counter(row["status"] for row in rows),
                          "by_issue": by_issue, "stages": stage_results}
    return {"scope": "Controlled Resolution API evaluation; independent of Qwen and live devices.",
            "summary": summary, "cases": results}


def main_cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "holdout", "all"), default="development")
    parser.add_argument("--report", type=Path, required=True, help="Path for a new JSON report")
    options = parser.parse_args()
    splits = ("development", "holdout") if options.split == "all" else (options.split,)
    with options.report.open("x", encoding="utf-8") as file:
        result = asyncio.run(run(splits))
        json.dump(result, file, indent=2, ensure_ascii=False)
        file.write("\n")
    print(json.dumps(result["summary"], indent=2))
    return int(any(item.get("error", 0) for item in result["summary"].values()))


if __name__ == "__main__":
    raise SystemExit(main_cli())
