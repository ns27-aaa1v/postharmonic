from app import pricing


def test_reserve_rounds_up_with_headroom():
    assert pricing.reserve_credits(7) == 29  # ceil(1.2 * (10 + 14)) = ceil(28.8)


def test_budget_from_reserve():
    assert pricing.gpu_budget_seconds(29) == 570  # (29 - 10) / 2 * 60


def test_finished_run_charge_rounds_gpu_minutes_up():
    assert pricing.charge(gpu_seconds=361, finished=True, reserve=29) == 10 + 2 * 7


def test_failed_run_pays_gpu_only():
    assert pricing.charge(gpu_seconds=60, finished=False, reserve=29) == 2


def test_charge_never_exceeds_hold():
    assert pricing.charge(gpu_seconds=3600, finished=True, reserve=29) == 29
