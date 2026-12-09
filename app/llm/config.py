"""Load and validate configs/models.yaml (J2): one RoleConfig per runtime LLM role."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "configs" / "models.yaml"
Role = Literal["scout", "detective", "judge", "scribe"]


class RoleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in the YAML fails loudly, not silently

    model: str = Field(pattern=r"^ollama_chat/[\w.:-]+$")
    temperature: float = Field(ge=0, le=2)
    top_p: float = Field(gt=0, le=1)
    num_ctx: int = Field(ge=512, le=131072)
    max_tokens: int = Field(ge=1, le=8192)
    timeout_s: float = Field(gt=0, le=3600)
    keep_alive: str | int
    seed: int | None = None
    think: bool | None = None  # Qwen3 reasoning switch; None = model default
    # Lowest average characters per token this model's tokenizer showed on log text (J0). Used
    # only to warn that a prompt may not fit num_ctx; 1.2 = the most pessimistic value measured.
    chars_per_token: float = Field(default=1.2, gt=0, le=10)

    @property
    def ollama_tag(self) -> str:
        return self.model.split("/", 1)[1]


class EmbeddingsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    prefix_document: str = ""
    prefix_query: str = ""


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_base_env: str = "OLLAMA_API_BASE"
    api_base_default: str = "http://localhost:11434"
    roles: dict[Role, RoleConfig]
    embeddings: EmbeddingsConfig

    @property
    def api_base(self) -> str:
        return os.environ.get(self.api_base_env) or self.api_base_default


def load_models_config(path: str | Path | None = None) -> ModelsConfig:
    data = yaml.safe_load(Path(path or DEFAULT_PATH).read_text(encoding="utf-8"))
    cfg = ModelsConfig.model_validate(data)
    missing = {"scout", "detective", "judge", "scribe"} - set(cfg.roles)
    if missing:
        raise ValueError(f"configs/models.yaml lacks roles: {sorted(missing)}")
    return cfg


@lru_cache
def get_models_config() -> ModelsConfig:
    return load_models_config()
