from xml.etree import ElementTree

from test_core import post, seed, tx


def test_visible_diagram_has_labels_and_rejects_subset_leaks():
    with tx() as c:
        seed(c)
    body = {
        "revision": 1,
        "layout": {"ESB": {"x": 5, "y": 1}, "CPQ": {"x": 340, "y": 10}},
        "flows": ["F-A4"],
    }
    response = post("views/diagram", data=body)
    assert response.is_success, response.text
    diagram = ElementTree.fromstring(response.json()["svg"])
    assert "A4" in list(diagram.itertext())
    assert "CRM" not in response.json()["svg"]
    assert post("views/diagram", "sales_reader", body).status_code == 403
    assert post("views/diagram", "auditor", body).status_code == 403
    assert post("views/diagram", data={**body, "flows": ["F-A3"]}).status_code == 403
    assert post("views/diagram", data={**body, "revision": 20}).status_code == 412
    assert post("views/diagram", data={**body, "name": "fake"}).status_code == 422
