import pytest
from apps.api.core import tx

@pytest.fixture(autouse=True)
def reset():
    import os

    assert os.environ["DB_NAME"] == "ezarch_test"
    with tx() as c:
        c.execute(
            "truncate org,proposals,sources,changes,events,systems,flows,fields,mapping,jobs,applied restart identity"
        )


