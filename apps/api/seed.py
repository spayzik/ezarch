from .main import seed, tx

with tx() as c:
    seed(c)
