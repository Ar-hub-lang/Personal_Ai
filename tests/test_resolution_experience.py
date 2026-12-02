import sys

import pytest

from backend import resolution, resolution_experience as experience
from backend.diagnostic_result import Finding
from backend.network_diagnostics import NetworkStage, STAGE
from test_diagnostics import make_request

ORIGIN = {"Origin": "http://127.0.0.1"}
CASE = {"workflow": "printer", "symptom": "queue"}
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Uses the macOS private case store")


@pytest.fixture
def local_store(monkeypatch, tmp_path):
    monkeypatch.setattr(resolution.platform, "system", lambda: "Darwin")
    store = experience.ExperienceStore(tmp_path / "private" / "cases.sqlite3")
    monkeypatch.setattr(experience, "store", store)
    monkeypatch.setattr(resolution, "supporting_check", lambda check: Finding("Current measurement."))
    return store


def guide(case=CASE, **extra):
    return make_request("POST", "/resolution/guide", json={**case, **extra}).raise_for_status().json()


def outcome(**fields):
    return make_request("POST", "/resolution/outcome", headers=ORIGIN, json={**CASE, **fields})


def save(data, index, result, **case):
    related = data["experience"]
    return outcome(outcome=result, save=True, case_token=related["token"], step=related["options"][index]["id"], **case)


def test_opt_in_case_is_persistent_and_export_omits_tokens_and_unapproved_inputs(local_store, monkeypatch):
    data = guide()
    unsaved = outcome(outcome="worked").raise_for_status().json()
    assert unsaved["saved"] is False and not local_store.path.exists()
    first = save(data, 0, "worked").raise_for_status().json()
    assert first["saved"] is True
    repeated = save(data, 0, "worked").raise_for_status().json()
    assert repeated["saved"] is True
    assert save(data, 0, "still-failing").status_code == 409
    assert not local_store.path.stat().st_mode & 0o077
    monkeypatch.setattr(experience, "store", experience.ExperienceStore(local_store.path))
    export = make_request("GET", "/resolution/experience/export").raise_for_status()
    rows = export.json()["cases"]
    assert len(rows) == 1
    assert rows[0]["title"] == data["experience"]["options"][0]["title"]
    assert rows[0]["outcome"] == "worked"
    assert set(rows[0]) == {"workflow", "symptom", "observation", "step", "title", "outcome", "recorded_at"}
    assert data["experience"]["token"] not in export.text
    assert "attachment" in export.headers["Content-Disposition"]
    assert make_request("GET", "/resolution/experience").json()["cases"] == rows


def test_signed_guide_constrains_the_step_and_saving_requires_local_origin(local_store):
    data = guide()
    token = data["experience"]["token"]
    step = data["experience"]["options"][0]["id"]
    body = {**CASE, "outcome": "worked", "save": True, "case_token": token, "step": step}
    assert make_request("POST", "/resolution/outcome", json=body).status_code == 403
    assert outcome(outcome="worked", save=True, case_token=token, step="a" * 16).status_code == 409
    assert outcome(outcome="worked", save=True, case_token=token + "a", step=step).status_code == 409
    assert outcome(outcome="worked", save=True, case_token=token, step=step, symptom="offline").status_code == 409
    assert outcome(outcome="worked", save=True, case_token=token, step=step, description="private").status_code == 422
    assert make_request("GET", "/resolution/experience", host="remote.example").status_code == 403
    assert not local_store.path.exists()


def test_repeated_matching_outcomes_rerank_without_mixing_symptoms(local_store):
    initial = guide()["steps"]
    assert len(initial) >= 2
    for _ in range(2):
        data = guide()
        index = next(i for i, step in enumerate(data["steps"]) if step["title"] == initial[1]["title"])
        save(data, index, "worked").raise_for_status()
    data = guide()
    assert data["steps"][0]["title"] == initial[1]["title"]
    assert data["experience"]["matching"] == 2 and data["experience"]["reranked"]
    first = data["steps"][0]["title"]
    for _ in range(2):
        data = guide()
        index = next(i for i, step in enumerate(data["steps"]) if step["title"] == first)
        save(data, index, "still-failing").raise_for_status()
    data = guide()
    assert data["steps"] == initial
    assert data["experience"]["steps"] == [{"title": first, "worked": 2, "still_failing": 2}]
    assert guide({"workflow": "printer", "symptom": "missing"})["experience"]["similar"] == 0


def test_experience_from_a_different_observation_does_not_override_current_steps(local_store):
    unrefined = guide()
    save(unrefined, 1, "worked").raise_for_status()
    follow_up = unrefined["follow_up"]["choices"][0]["id"]
    current = guide(observation=follow_up)
    assert current["experience"]["similar"] == 1
    assert current["experience"]["matching"] == 0
    assert current["experience"]["reranked"] is False


def test_lost_private_storage_retains_guided_resolution(local_store):
    local_store.path.parent.mkdir(mode=0o755)
    data = guide()
    assert data["steps"]
    assert save(data, 0, "worked").status_code == 503
    assert not local_store.path.exists()


def test_current_network_failure_stays_first_despite_matching_case_history(local_store, monkeypatch):
    network_case = {"workflow": "vpn", "symptom": "cannot-connect"}
    for _ in range(2):
        save(guide(network_case), 1, "worked", **network_case).raise_for_status()
    assert guide(network_case)["experience"]["reranked"]
    monkeypatch.setattr(resolution, "supporting_check", lambda check: Finding(
        "No usable local address.", {STAGE: NetworkStage.ADDRESS}, "attention",
    ))
    current = guide(network_case)
    assert current["steps"][0]["title"] == "Check the local network first"
    assert current["experience"]["matching"] == 2


@pytest.mark.parametrize("case", [
    {"workflow": "vpn", "symptom": "sign-in"},
    {"workflow": "printer", "symptom": "queue"},
    {"workflow": "software", "symptom": "missing"},
])
def test_repeated_outcomes_promote_a_matching_step_after_reopening_store(local_store, monkeypatch, case):
    initial = guide(case)
    first, second = [step["title"] for step in initial["steps"][:2]]
    assert initial["experience"]["matching"] == 0

    for _ in range(2):
        current = guide(case)
        index = next(i for i, step in enumerate(current["steps"]) if step["title"] == second)
        save(current, index, "worked", **case).raise_for_status()

    monkeypatch.setattr(experience, "store", experience.ExperienceStore(local_store.path))
    repeated = guide(case)
    assert [step["title"] for step in repeated["steps"][:2]] == [second, first]
    assert repeated["experience"]["matching"] == 2
    assert repeated["experience"]["reranked"] is True
