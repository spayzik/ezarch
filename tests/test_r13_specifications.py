import json
from test_core import client,seed,tx,publish


def send(path,payload,role="analyst",rev=1):
    return client.post("/api/v1/"+path,json=payload,headers={"X-Demo":role,"If-Match":f'"{rev}"'})


def test_update_and_compare_do_not_publish():
    with tx() as c:
        seed(c)
    path="flows/F-A4/details"
    body={"timing":"async","retry_policy":"Три попытки","pattern":"Kafka"}
    assert send(path,body,"reader").status_code==403
    assert send(path,{"sender":"unknown"}).status_code==422
    draft=send(path,body)
    assert draft.is_success,draft.text
    with tx() as c:
        assert 'retry_policy' not in c.execute("select data from flows where id='F-A4'").fetchone()['data']
    assert publish(draft.json()["id"])==200
    assert send(path,body).status_code==412
    result=send("fields/FLD-41/details",{"business_name":"Цена приобретения","classification":"internal","constraints":"Неотрицательное число"},rev=2)
    assert result.is_success and publish(result.json()["id"])==200
    field=client.get("/api/v1/fields/FLD-41",headers={"X-Demo":"analyst"}).json()
    assert field["field"]["business_name"]=="Цена приобретения"
    assert field["flow"]["pattern"]=="Kafka"
    path="flows/F-A4/compare-schema"
    schema={"type":"object","properties":{"purchasePrice":{"type":"boolean"},"deliveryDate":{"type":"string"}},"required":["deliveryDate"]}
    doc={"text":json.dumps(schema)}
    assert send(path,doc,"sales_reader").status_code==403
    r=send(path,doc).json()
    assert r["revision"]==3 and r["added"]==["deliveryDate"]
    assert {k["code"] for f in r["risks"] for k in f["reasons"]}>={"required_added","removed","type"}
    assert send(path,{"text":json.dumps({"openapi":"3.1.0","components":{"schemas":{"Product":schema}}}),"component":"Product"}).json()==r
    for bad in ['{"properties":{"p":{"$ref":"https://example.invalid"}}}', '{"properties":{"p":{},"p":{}}}',"[]"]:
        assert send(path,{"text":bad}).status_code==422
    with tx() as c:
        assert c.execute("select rev from org").fetchone()["rev"]==3
