import json
from pathlib import Path

from . import discovery, monitoring, portfolio
from .main import seed, tx

with tx() as c:
    seed(c)
    portfolio.seed(c)
    monitoring.seed(c)
    discovery.sync(c, "routes", json.loads(Path("fixtures/routes.json").read_text()))
