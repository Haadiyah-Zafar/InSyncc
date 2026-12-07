"""Shared helpers for the model-gateway tests (issue #18)."""

from app.llm.policy import Operation

POLICY = {
    "attempt_timeout_s": 20.0,
    "max_models_per_operation": 3,
    "max_regenerations": 1,
    "interactive_deadline_s": 45.0,
    "background_deadline_s": 300.0,
    "cooldown_default_s": 60.0,
    "breaker_failure_threshold": 3,
    "probe_interval_s": 300.0,
    "minimum_pool_size": 10,
}


def registry_data(models=("m1", "m2", "m3", "m4", "m5"), **policy) -> dict:
    return {
        "policy": {**POLICY, **policy},
        "quota_domains": {"shared": {"description": "one account"}},
        "routes": [
            {"model": model, "rank": rank, "quota_domain": "shared"}
            for rank, model in enumerate(models, start=1)
        ],
        "operations": {
            operation.value: {"max_output_tokens": 100, "max_prompt_chars": 2000}
            for operation in Operation
        },
    }
