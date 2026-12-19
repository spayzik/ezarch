from .main import seed, tx

with tx() as c:
    seed(c)
    from . import portfolio

    portfolio.seed(c)
    from . import monitoring

    monitoring.seed(c)
