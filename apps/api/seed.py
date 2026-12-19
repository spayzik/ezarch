"""Populate explicitly selected local demo data through the publication service."""

import os

from .main import seed, tx

if __name__ == "__main__":
    with tx() as c:
        seed(c, os.getenv("EZ_DATASET", "north"), include_routes=True)
