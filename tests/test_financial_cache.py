from test_core import client, post
from test_portfolio_safety import setup_catalog, expense, proof, contract
from apps.api.worker import claim, finish, process, work


def test_finance_answers_expire_including_late_worker():
    setup_catalog()
    expense().raise_for_status()
    proof().raise_for_status()

    def enqueue():
        return post(
            "assistant", "director", dict(tool="license_review", query="CRM-24")
        ).json()["id"]

    def read(key):
        return client.get(f"/api/v1/jobs/{key}", headers={"X-Demo": "director"}).json()

    first = enqueue()
    assert work()
    assert "подтверждено 1600000" in read(first)["result"]["facts"][0][0]
    late = enqueue()
    request = claim()
    delayed = process(request)
    contract().raise_for_status()
    finish(request, "done", delayed)
    for job in [first, late]:
        record = read(job)
        assert record["status"] == "cancelled" and "facts" not in record["result"]
    fresh = enqueue()
    assert work()
    assert "подтверждено 0 ₽" in read(fresh)["result"]["facts"][0][0]
