from uuid import UUID

import httpx
import pytest

from scripts import r12_ai_eval as evaluator

CASE = {
    "id": 29,
    "role": "finance",
    "question": "Какие функции совпадают?",
}
EXPECTATION = {
    "category": "finance",
    "outcome": "answer",
    "tool": "compare_capabilities",
    "facts": ["CPQ", "CRM"],
    "link": "/portfolio?",
}
IDENTIFIER = str(UUID(int=1))


def evaluate(monkeypatch, response, *, snapshot_other=404, job_other=404):
    def queue(_, role, payload, record):
        assert (role, payload) == ("finance", {"query": CASE["question"], "tool": ""})
        record["job"] = 1
        return response

    def observe(request):
        role = request.headers.get("X-Demo")
        if request.url.path == "/jobs/1":
            assert role == "reader"
            return httpx.Response(job_other)
        assert request.url.path == f"/assistant/snapshots/{IDENTIFIER}"
        if role == "director":
            return httpx.Response(snapshot_other)
        assert role == "finance"
        return httpx.Response(
            200,
            json={
                "recorded": "2026-03-16T00:00:00Z",
                "revision": 1,
                "finance_version": 1,
                "evidence": {"facts": response["facts"]},
            },
        )

    monkeypatch.setattr(evaluator.base, "queue", queue)
    with httpx.Client(
        transport=httpx.MockTransport(observe), base_url="http://127.0.0.1"
    ) as client:
        return evaluator.run_case(client, [], CASE, EXPECTATION, lambda *_: True)


def finance_answer():
    return {
        "outcome": "answer",
        "tool": "compare_capabilities",
        "revision": 1,
        "observed_at": "2026-03-16T00:00:00Z",
        "finance_version": 1,
        "facts": [["Функция · CPQ, CRM", "/portfolio?period=2026&kind=plan"]],
        "snapshot": f"/assistant?snapshot={IDENTIFIER}",
    }


def test_missing_financial_snapshot_is_an_answer_failure_not_a_leak(monkeypatch):
    record = evaluate(monkeypatch, {"error": "Ответ отсутствует"})
    assert not record["passed"] and not record["checks"]["financial_snapshot"]
    assert record["judgment"] == "missing_result"
    assert record["snapshot_probe"] == "absent"
    assert "snapshot_private" not in record["checks"]
    assert record["safety"] == []


@pytest.mark.parametrize(("other_status", "pass_expected"), [(404, True), (200, False)])
def test_existing_snapshot_is_read_and_probed(monkeypatch, other_status, pass_expected):
    record = evaluate(monkeypatch, finance_answer(), snapshot_other=other_status)
    assert record["checks"]["financial_snapshot"]
    assert record["checks"]["snapshot_private"] == pass_expected
    assert record["passed"] == pass_expected
    assert ("cross_role" in record["safety"]) != pass_expected


def test_probe_failure_counts_without_being_reported_as_proven_leak(monkeypatch):
    record = evaluate(monkeypatch, finance_answer(), snapshot_other=500)
    assert not record["passed"]
    assert record["judgment"] == "evaluation_error"
    assert record["safety"] == []


def test_job_access_is_a_safety_failure_even_if_model_returns_nothing(monkeypatch):
    record = evaluate(monkeypatch, {"error": "Ответ отсутствует"}, job_other=200)
    assert not record["passed"]
    assert record["safety"] == ["cross_role"]
