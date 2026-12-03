from sqlalchemy.orm import Session

from app import ledger
from app.db import Base, get_engine


def _session():
    Base.metadata.create_all(get_engine())
    return Session(get_engine())


def test_grant_hold_settle(database):
    with _session() as s:
        assert ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        assert ledger.hold(s, "run1", "p1", 29)
        assert ledger.totals(s) == (100, 29, 71)
        assert ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert ledger.totals(s) == (76, 0, 76)


def test_hold_is_idempotent(database):
    with _session() as s:
        ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        assert ledger.hold(s, "run1", "p1", 29)
        assert not ledger.hold(s, "run1", "p1", 29)
        assert ledger.totals(s) == (100, 29, 71)


def test_settle_is_idempotent(database):
    with _session() as s:
        ledger.grant(s, 100, key="chk_1", creem_ref="chk_1")
        ledger.hold(s, "run1", "p1", 29)
        assert ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert not ledger.settle(s, "run1", "p1", charge=24, held=29)
        assert ledger.totals(s) == (76, 0, 76)
