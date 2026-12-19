"""R10.1 · invalid cursors must not strand the reader on an empty page."""

import pytest
from test_core import client, post


@pytest.fixture(autouse=True)
def north(reset):
    assert post("setup", data={"demo": True, "name": "Север", "domain": "D"}).is_success


def browse(kind, role="analyst", **params):
    response = client.get(
        "/api/v1/catalog/" + kind, params=params, headers={"X-Demo": role}
    )
    assert response.is_success, response.status_code
    return response.json()


def ids(page):
    return [row["external_id"] for row in page["rows"]]


def assert_reset(page, expected):
    assert not expected["cursor_reset"]
    assert page == {**expected, "cursor_reset": True}


@pytest.mark.parametrize(
    "kind,column,excluded,filters,expected",
    [
        ("flows", "local_code", "F-A2", {"sender": "ERP"}, "F-A3"),
        ("systems", "name", "ESB", {"owner": "erp"}, "ERP"),
        ("fields", "contract_version", "FLD-31", {"q": "purchasePrice"}, "FLD-41"),
    ],
)
def test_changed_filter_drops_cursor(kind, column, excluded, filters, expected):
    for order in ({}, {"sort": column}, {"sort": column, "dir": "desc"}):
        params = {**order, **filters, "limit": 1}
        first = browse(kind, **params)
        assert ids(first) == [expected] and first["total"] == 1
        assert not first["has_previous"] and not first["has_next"]
        for direction in ("after", "before"):
            assert_reset(browse(kind, **params, **{direction: excluded}), first)


@pytest.mark.parametrize(
    "order,descending",
    [
        ({}, False),
        ({"sort": "local_code", "dir": "asc"}, False),
        ({"sort": "local_code", "dir": "desc"}, True),
    ],
)
def test_boundary_resets_preserve_sort_and_normal_return(order, descending):
    expected = ["F-A1", "F-A2", "F-A3", "F-A4", "F-B1", "F-C1", "F-D1"]
    if descending:
        expected.reverse()

    def read(**params):
        return browse("flows", limit=3, **order, **params)

    first = read()
    assert ids(first) == expected[:3]
    assert first["has_next"] and not first["has_previous"]
    assert_reset(read(before=expected[0]), first)
    assert_reset(read(after=expected[-1]), first)
    middle = read(after=expected[2])
    last = read(after=expected[5])
    assert ids(middle) == expected[3:6] and ids(last) == expected[6:]
    assert last["has_previous"] and not last["has_next"]
    assert not middle["cursor_reset"] and not last["cursor_reset"]
    assert read(before=expected[6]) == middle
    assert read(before=expected[3]) == first


def test_empty_result_and_invalid_pair():
    empty = browse("flows", q="QA-missing", sort="sender")
    assert empty["total"] == empty["interactions"] == 0 and not ids(empty)
    assert not empty["has_previous"] and not empty["has_next"]
    assert_reset(browse("flows", q="QA-missing", sort="sender", before="F-A3"), empty)
    bad = client.get(
        "/api/v1/catalog/flows",
        params={"before": "F-A1", "after": "F-A4"},
        headers={"X-Demo": "analyst"},
    )
    assert bad.status_code == 422


@pytest.mark.parametrize(
    "kind,column,hidden,total",
    [
        ("systems", "external_id", "ERP", 2),
        ("flows", "local_code", "F-A4", 1),
    ],
)
def test_hidden_cursor_is_indistinguishable_from_missing_id(
    kind, column, hidden, total
):
    def read(**params):
        return browse(kind, "sales_reader", limit=1, sort=column, **params)

    first = read()
    assert first["total"] == total
    for direction in ("before", "after"):
        restricted = read(**{direction: hidden})
        assert restricted == read(**{direction: "QA-missing"})
        assert_reset(restricted, first)
        assert hidden not in ids(restricted)


def test_onboarding_missing_scope_and_stale_links():
    from apps.api.core import tx

    # Legacy rows can be missing owner metadata even when new edits require it.
    with tx() as c:
        c.execute("update systems set data=data-'owner_group' where id='ERP'")
        c.execute(
            """update systems set data=data||'{"owner_group":"   "}'::jsonb where id='WMS'"""
        )
    gaps = browse("systems", missing="owner", sort="external_id")
    assert ids(gaps) == ["ERP", "WMS"]
    assert_reset(
        browse("systems", missing="owner", sort="external_id", after="CRM"), gaps
    )
    unknown = browse("flows", missing="fields", sort="local_code")
    assert ids(unknown) == ["F-B1", "F-C1", "F-D1"]
    assert_reset(
        browse("flows", missing="fields", sort="local_code", before="F-A4"), unknown
    )
    for endpoint in ("systems?missing=owner", "flows?missing=fields"):
        for role in ("reader", "auditor", "sales_reader"):
            r = client.get("/api/v1/catalog/" + endpoint, headers={"X-Demo": role})
            assert r.status_code == 403 and "total" not in r.json()
