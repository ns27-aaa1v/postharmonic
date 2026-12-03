from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LedgerRow


def _add(s: Session, key: str, kind: str, credits: int, project_id=None, creem_ref=None) -> bool:
    # ponytail: check-then-insert is safe with one worker; use ON CONFLICT if that changes.
    if s.scalar(select(LedgerRow.id).where(LedgerRow.key == key)) is not None:
        return False
    s.add(
        LedgerRow(key=key, kind=kind, credits=credits, project_id=project_id, creem_ref=creem_ref)
    )
    s.commit()
    return True


def totals(s: Session) -> tuple[int, int, int]:
    sums = dict(
        s.execute(
            select(LedgerRow.kind, func.sum(LedgerRow.credits)).group_by(LedgerRow.kind)
        ).all()
    )
    balance = sums.get("grant", 0) - sums.get("charge", 0)
    held = sums.get("hold", 0) - sums.get("release", 0)
    return balance, held, balance - held


def grant(
    s: Session, credits: int, key: str, creem_ref: str | None, creem_customer: str | None = None
) -> bool:
    if not _add(s, f"grant:{key}", "grant", credits, creem_ref=creem_ref):
        return False
    if creem_customer:
        row = s.scalar(select(LedgerRow).where(LedgerRow.key == f"grant:{key}"))
        row.creem_customer = creem_customer
        s.commit()
    return True


def last_customer(s: Session) -> str | None:
    """The CREEM customer of the latest grant: there is one demo account, so settle debits it."""
    return s.scalar(
        select(LedgerRow.creem_customer)
        .where(LedgerRow.creem_customer.is_not(None))
        .order_by(LedgerRow.id.desc())
        .limit(1)
    )


def hold(s: Session, run_id: str, project_id: str, credits: int) -> bool:
    return _add(s, f"{run_id}:hold", "hold", credits, project_id)


def settle(s: Session, run_id: str, project_id: str, charge: int, held: int) -> bool:
    if not _add(s, f"{run_id}:charge", "charge", charge, project_id):
        return False
    _add(s, f"{run_id}:release", "release", held, project_id)
    return True


def entries(s: Session) -> list[LedgerRow]:
    return list(s.scalars(select(LedgerRow).order_by(LedgerRow.id.desc())))
