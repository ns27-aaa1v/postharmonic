import math

from app.config import get_settings


def _p():
    return get_settings().pricing


def reserve_credits(est_gpu_minutes: int) -> int:
    p = _p()
    return math.ceil(p.hold_factor * (p.base_credits + p.gpu_minute_credits * est_gpu_minutes))


def gpu_budget_seconds(reserve: int) -> int:
    p = _p()
    return int((reserve - p.base_credits) / p.gpu_minute_credits * 60)


def charge(gpu_seconds: float, finished: bool, reserve: int) -> int:
    p = _p()
    gpu = p.gpu_minute_credits * math.ceil(gpu_seconds / 60)
    return min(reserve, (p.base_credits if finished else 0) + gpu)
