"""Validated, non-secret route registry and failover policy (issue #18).

Loaded from ``backend/config/model_routes.toml``. Validation rejects duplicate
models or ranks, unknown quota domains, and operation lists naming unknown
models. A pool smaller than ``minimum_pool_size`` is allowed but reported by
``pool_shortfall`` (P0-07 section 4.5: 9 working models, requirement 10-15).
"""

import tomllib
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DEFAULT_ROUTES_FILE = (
    Path(__file__).resolve().parents[2] / "config" / "model_routes.toml"
)
MAX_POOL_SIZE = 15


class Operation(StrEnum):
    """LLM operations of the P0-05 Decision A matrix (the model writes words only)."""

    TUTOR_REPLY = "tutor_reply"
    TUTOR_TOPIC_CHECK = "tutor_topic_check"
    TUTOR_RELEVANCE_CHECK = "tutor_relevance_check"
    QUIZ_DRAFT = "quiz_draft"
    MISTAKE_NORMALIZATION = "mistake_normalization"
    PROGRESS_NARRATIVE = "progress_narrative"
    RECOMMENDATION_WORDING = "recommendation_wording"
    DISCUSSION_HINT = "discussion_hint"


class Gateway(StrEnum):
    """Text-generation gateways (P0-07 S1 and §10). Each has its own account."""

    OPENROUTER = "openrouter"
    GROQ = "groq"


class Mode(StrEnum):
    """Selects the total deadline (P0-07 S8a)."""

    INTERACTIVE = "interactive"
    BACKGROUND = "background"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FailoverPolicy(_Strict):
    attempt_timeout_s: float = Field(gt=0)
    max_models_per_operation: int = Field(ge=1, le=MAX_POOL_SIZE)
    max_regenerations: int = Field(ge=0)
    interactive_deadline_s: float = Field(gt=0)
    background_deadline_s: float = Field(gt=0)
    cooldown_default_s: float = Field(gt=0)
    breaker_failure_threshold: int = Field(ge=1)
    probe_interval_s: float = Field(gt=0)
    minimum_pool_size: int = Field(ge=1, le=MAX_POOL_SIZE)

    def deadline_s(self, mode: Mode) -> float:
        if mode is Mode.INTERACTIVE:
            return self.interactive_deadline_s
        return self.background_deadline_s


class QuotaDomain(_Strict):
    description: str
    requests_per_minute: int | None = Field(default=None, ge=1)
    requests_per_day: int | None = Field(default=None, ge=1)


class Route(_Strict):
    model: str = Field(min_length=1)
    rank: int = Field(ge=1)
    quota_domain: str
    gateway: Gateway = Gateway.OPENROUTER
    allow_provider_fallbacks: bool = False


class OperationRouting(_Strict):
    prefer: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    max_output_tokens: int = Field(ge=1)
    max_prompt_chars: int = Field(ge=1)


class RouteRegistry(_Strict):
    policy: FailoverPolicy
    quota_domains: dict[str, QuotaDomain] = Field(min_length=1)
    routes: tuple[Route, ...] = Field(min_length=1, max_length=MAX_POOL_SIZE)
    operations: dict[Operation, OperationRouting]

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        models = [route.model for route in self.routes]
        if len(set(models)) != len(models):
            raise ValueError("each model may appear in only one route")
        ranks = [route.rank for route in self.routes]
        if len(set(ranks)) != len(ranks):
            raise ValueError("route ranks must be distinct")
        domain_gateway: dict[str, Gateway] = {}
        for route in self.routes:
            if route.quota_domain not in self.quota_domains:
                raise ValueError(f"route {route.model}: unknown quota domain")
            # A quota domain is one account, so it cannot span two gateways.
            if domain_gateway.setdefault(route.quota_domain, route.gateway) != (
                route.gateway
            ):
                raise ValueError(f"quota domain {route.quota_domain}: mixed gateways")
        missing = set(Operation) - set(self.operations)
        if missing:
            raise ValueError(f"operations without routing: {sorted(missing)}")
        known = set(models)
        for operation, routing in self.operations.items():
            unknown = (set(routing.prefer) | set(routing.exclude)) - known
            if unknown:
                raise ValueError(f"{operation}: unknown models {sorted(unknown)}")
            if len(set(routing.prefer)) != len(routing.prefer):
                raise ValueError(f"{operation}: duplicate preferred model")
            if set(routing.prefer) & set(routing.exclude):
                raise ValueError(f"{operation}: a model is both preferred and excluded")
            if not self.eligible(operation):
                raise ValueError(f"{operation}: no eligible route")
        return self

    def eligible(self, operation: Operation) -> tuple[Route, ...]:
        """Routes for an operation: preferred first, then by global rank."""
        routing = self.operations[operation]
        by_model = {route.model: route for route in self.routes}
        preferred = [by_model[model] for model in routing.prefer]
        rest = sorted(
            (
                route
                for route in self.routes
                if route.model not in routing.prefer
                and route.model not in routing.exclude
            ),
            key=lambda route: route.rank,
        )
        return tuple(preferred + rest)

    @property
    def pool_shortfall(self) -> int:
        """How many distinct models the pool lacks against the minimum (0 if met)."""
        return max(0, self.policy.minimum_pool_size - len(self.routes))


class RouteConfigurationError(RuntimeError):
    """The route file is missing or invalid. The message never includes secrets."""


def load_registry(path: Path = DEFAULT_ROUTES_FILE) -> RouteRegistry:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RouteConfigurationError(f"Route file not found: {path.name}") from None
    except tomllib.TOMLDecodeError as error:
        raise RouteConfigurationError(
            f"Route file is not valid TOML: {error}"
        ) from None
    try:
        return RouteRegistry.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            ".".join(str(part) for part in item["loc"]) + ": " + item["msg"]
            if item["loc"]
            else item["msg"]
            for item in error.errors(include_input=False)
        )
        raise RouteConfigurationError(f"Invalid route file: {problems}") from None
