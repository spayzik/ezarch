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


def test_export_label_not_hidden_by_intermediate_node():
    from apps.api.diagram import render
    from apps.api.views import Position

    points = {
        name: Position(x=pos, y=0)
        for name, pos in (("ERP", 0), ("CRM", 300), ("ESB", 600))
    }
    systems = [{"id": name, "name": name + " <test>"} for name in points]
    flows = [
        dict(
            sender="ERP",
            receiver="ESB",
            local_code="A4",
            label="Заказ",
            environment="PROD",
        )
    ]
    svg = ElementTree.fromstring(render(points, systems, flows, 1))
    label = next(element for element in svg if element.text == "A4")
    x, y = float(label.get("x")), float(label.get("y"))
    for center in (100, 400, 700):
        assert abs(x - center) > 110 or abs(y - 30) > 42
    assert not list(svg.iter("test"))
