"""Case folding should not depend on default cluster LC_CTYPE."""

from test_core import post, publish
from test_import_preview import preview


def test_cyrillic_name_collision_is_visible_but_latin_lookalike_is_distinct():
    assert post("setup", data={"name": "Контроль", "domain": "Учёт"}).is_success
    header = "external_id,name,domain,purpose,owner_group\n"
    job, _ = preview({"systems.csv": header + "A,1С Учёт,Учёт,Счета,erp"})
    change = post(f"imports/{job}/apply?base=0", data=[0]).json()["id"]
    assert publish(change) == 200
    _, check = preview(
        {
            "systems.csv": header
            + "B, 1с учёт ,Учёт,Проверка,erp\n"
            + "C,1C Учёт,Учёт,Отдельная система,erp"
        }
    )
    assert check["duplicates"] == [{"name": "1с учёт", "ids": ["A", "B"]}]
    assert not check["errors"]
