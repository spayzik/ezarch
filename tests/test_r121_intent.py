import httpx
import pytest

from apps.api.assistant import ClarifySelection, select_local_intent


@pytest.mark.parametrize("reply", ["0", "-1", "2", "3", None, True, "", "1\n2"])
def test_local_selection_stays_within_allowed_choices(reply, monkeypatch):
    def post(url, **options):
        assert options["json"]["max_tokens"] == 2
        assert options["json"]["grammar"] == "root ::= [0-1]"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": reply}}]},
        )

    monkeypatch.setattr(httpx, "post", post)
    with pytest.raises(ClarifySelection if reply == "0" else ValueError):
        select_local_intent(
            "http://127.0.0.1:18089/v1",
            "local",
            "Откуда orderRef?",
            ["trace_field"],
            "orderRef",
        )


def test_local_selection_uses_supplied_field_argument(monkeypatch):
    def post(url, **options):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "1"}}]},
        )

    monkeypatch.setattr(httpx, "post", post)
    assert select_local_intent(
        "http://127.0.0.1:18089/v1",
        "local",
        "Откуда orderRef?",
        ["trace_field"],
        "orderRef",
    ) == ("trace_field", "orderRef")
    with pytest.raises(ValueError):
        select_local_intent(
            "http://127.0.0.1:18089/v1",
            "local",
            "Откуда orderRef?",
            ["trace_field"],
            "otherField",
        )
