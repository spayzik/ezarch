import httpx
import pytest

from apps.api.explanations import generate


@pytest.mark.parametrize(
    "reply,status",
    [
        ("Поле TARGET получает значение из поля SOURCE по правилу RULE.", "generated"),
        ("Подтверждено 100 рублей", "unverified"),
        ("", "unverified"),
        (None, "timeout"),
    ],
)
def test_constrained_generation(monkeypatch, reply, status):
    monkeypatch.setenv("LLM_URL", "http://localhost")
    monkeypatch.setenv("LLM_MODEL", "test")
    mapping = dict(
        SOURCE="account", TARGET="total", RULE="private", link="/contracts?revision=2"
    )

    def complete(url, **kwargs):
        assert all(v not in str(kwargs) for v in mapping.values())
        if reply is None:
            raise httpx.ReadTimeout("test")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": reply}}]},
        )

    result = generate(mapping, complete, 1)
    assert result["status"] == status
    if status == "generated":
        assert result["link"] == mapping["link"]
        assert (
            result["text"]
            == "Поле «total» получает значение из поля «account» по правилу «private»."
        )
    else:
        assert set(result) == {"status"}
