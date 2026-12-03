import pytest
from pydantic import ValidationError

from app.llm import PlanDraft, check_draft
from app.workflows import to_plan

DRAFT = {
    "intent": "Find whether LoRA rank changes accuracy; answered by exact match per rank.",
    "hypotheses": [{"id": "H1", "text": "LoRA beats base [S2]"}],
    "experiments": [
        {
            "id": "E1",
            "hypothesis_id": "H1",
            "title": "r=8",
            "measures": "exact_match",
            "est_gpu_minutes": 3,
        },
        {
            "id": "E2",
            "hypothesis_id": "H1",
            "title": "r=64",
            "measures": "exact_match",
            "est_gpu_minutes": 4,
        },
    ],
}


def test_plan_prices_and_limits_from_estimates():
    plan = to_plan(PlanDraft.model_validate(DRAFT))
    assert (plan.est_credits, plan.reserve_credits) == (24, 29)
    assert plan.limits.gpu_budget_seconds == 570
    assert plan.intent.startswith("Find whether")


def test_a_simulation_measure_passes_and_an_unknown_one_fails():
    sim_experiments = [{**e, "measures": "seconds_balanced"} for e in DRAFT["experiments"]]
    sim = {**DRAFT, "experiments": sim_experiments}
    assert {e.measures for e in PlanDraft.model_validate(sim).experiments} == {"seconds_balanced"}
    bad = {**DRAFT, "experiments": [{**DRAFT["experiments"][0], "measures": "reward"}]}
    with pytest.raises(ValidationError, match="may measure only"):
        PlanDraft.model_validate(bad)


def test_experiment_must_reference_a_hypothesis():
    bad = {**DRAFT, "experiments": [{**DRAFT["experiments"][0], "hypothesis_id": "H9"}]}
    with pytest.raises(ValidationError):
        PlanDraft.model_validate(bad)


def test_gpu_minutes_capped_at_ten():
    bad = {**DRAFT, "experiments": [{**e, "est_gpu_minutes": 6} for e in DRAFT["experiments"]]}
    with pytest.raises(ValidationError):
        PlanDraft.model_validate(bad)


def test_every_experiment_estimates_at_least_one_gpu_minute():
    # Scoring alone runs on the GPU; a 0 estimate once left a three-experiment run 60 s of GPU.
    bad = {**DRAFT, "experiments": [{**DRAFT["experiments"][0], "est_gpu_minutes": 0}]}
    with pytest.raises(ValidationError, match="at least 1 GPU minute"):
        PlanDraft.model_validate(bad)


def test_draft_may_cite_only_sources_in_the_map():
    draft = PlanDraft.model_validate(
        {**DRAFT, "hypotheses": [{"id": "H1", "text": "see [S2] and [S9]"}]}
    )
    assert check_draft(draft, {"S1", "S2"}) == ["H1 cites [S9], which is not in the map"]
    assert check_draft(PlanDraft.model_validate(DRAFT), {"S2"}) == []


def test_grouped_citations_are_checked_too():
    draft = PlanDraft.model_validate({**DRAFT, "hypotheses": [{"id": "H1", "text": "x [S1, S9]"}]})
    assert check_draft(draft, {"S1"}) == ["H1 cites [S9], which is not in the map"]


def test_experiments_measure_only_metrics_the_gpu_box_reports():
    bad = {**DRAFT, "experiments": [{**DRAFT["experiments"][0], "measures": "effective_rank"}]}
    with pytest.raises(ValidationError):
        PlanDraft.model_validate(bad)


def test_a_hopper_measure_passes():
    for measure in ("pred_mse_unseen", "pred_mse_seen"):
        experiments = [{**e, "measures": measure} for e in DRAFT["experiments"]]
        hopper = {**DRAFT, "experiments": experiments}
        assert {e.measures for e in PlanDraft.model_validate(hopper).experiments} == {measure}


def test_a_time_machine_measure_passes_at_one_gpu_minute():
    from app.llm import PLANNER_RULES

    for measure in ("support_share_trend", "support_share_change", "support_share_latest"):
        experiments = [
            {**e, "measures": measure, "est_gpu_minutes": 1} for e in DRAFT["experiments"]
        ]
        study = {**DRAFT, "experiments": experiments}
        assert {e.measures for e in PlanDraft.model_validate(study).experiments} == {measure}
        assert measure in PLANNER_RULES
