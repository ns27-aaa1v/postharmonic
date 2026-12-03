from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Pack(BaseModel):
    id: str
    credits: int
    price_cents: int
    creem_product_id: str = ""


class Pricing(BaseModel):
    base_credits: int = 10
    gpu_minute_credits: int = 2
    hold_factor: float = 1.2
    packs: list[Pack] = Field(
        default_factory=lambda: [
            Pack(id="starter", credits=100, price_cents=1000),
            Pack(id="lab", credits=500, price_cents=4500),
        ]
    )


class Settings(BaseSettings):
    """Read from the environment, then `.env`. Nested groups use `__`: `PRICING__BASE_CREDITS`."""

    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__", extra="ignore")

    app_env: Literal["dev", "demo"] = "dev"
    serve_fixtures: bool = False
    dbos_enabled: bool = True  # tests turn it off: they run on SQLite without workflows
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://postharmonic:postharmonic@localhost:54329/postharmonic"
    )
    public_base_url: str = "http://localhost:8000"

    verda_inference_base_url: str = "https://inference.verda.com/v1"
    verda_inference_key: SecretStr = SecretStr("")
    # Flash wrote a valid plan in about 20 s; Kimi took 42 s. Kimi stays selectable by env.
    planner_model: str = "deepseek-4-1-flash-1017"
    cheap_model: str = "deepseek-4-1-flash-1017"

    keenable_api_key: SecretStr = SecretStr("")

    creem_api_base: str = "https://test-api.creem.io/v1"
    creem_api_key: SecretStr = SecretStr("")
    creem_webhook_secret: SecretStr = SecretStr("")
    creem_customer_id: str = ""
    creem_credits_api: bool = False  # set by the CREEM spike

    boat_api_base: str = "https://boat.dev/api/v1"
    boat_api_key: SecretStr = SecretStr("")
    boat_base_snapshot: str = ""  # empty: run harness/bootstrap.sh at launch
    anthropic_api_key: SecretStr = SecretStr("")
    agent_model: str = "claude-sonnet-5-5"
    agent_max_turns: int = 60

    gpu_host: str = ""
    gpu_ssh_private_key: SecretStr = SecretStr("")
    artifacts_dir: str = "/srv/artifacts"  # model outputs copied from the GPU box after each run

    run_cap_seconds: int = 25 * 60
    # A plan with 2+ hypotheses runs one sandbox per hypothesis, at once, up to this many;
    # 1 keeps every run in a single sandbox.
    max_tracks: int = 3
    gpu_shares: int = 4  # quarter-GPU Slurm shards on the GPU box (one H200: 4)
    gpu_name: str = "H200"
    stall_seconds: int = 5 * 60
    pricing: Pricing = Field(default_factory=Pricing)

    @field_validator("database_url", mode="before")
    @classmethod
    def _use_installed_driver(cls, value: object) -> object:
        # Hosts inject postgres:// or postgresql://, which SQLAlchemy maps to psycopg2.
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
