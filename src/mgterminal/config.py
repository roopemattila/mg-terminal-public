"""Central settings loaded from the .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")


def _env_flag(name: str) -> bool:
    """Environment flag is on: 1, true, yes or on."""
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


class ConfigError(RuntimeError):
    """Missing or invalid setting."""


@dataclass(frozen=True)
class Config:
    sec_user_agent: str
    anthropic_api_key: str
    anthropic_model: str
    db_path: Path
    cache_dir: Path
    sec_rate_limit: float
    backend: str = "anthropic"
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 16_384
    ollama_num_predict: int = 3_000
    ollama_repeat_penalty: float = 1.1
    ollama_timeout: float = 300.0
    # 0 = backend default (Anthropic 60k characters, Ollama 10k).
    chunk_chars: int = 0
    # Risk factor prefilter (extract/prefilter.py). Off by default:
    # its effect on recall has not been measured with the evaluator.
    prefilter: bool = False
    prefilter_window: int = 0

    @classmethod
    def load(cls) -> "Config":
        db_path = Path(os.getenv("MGT_DB_PATH", "data/mgterminal.duckdb"))
        cache_dir = Path(os.getenv("MGT_CACHE_DIR", "data/cache"))
        if not db_path.is_absolute():
            db_path = PROJECT_ROOT / db_path
        if not cache_dir.is_absolute():
            cache_dir = PROJECT_ROOT / cache_dir

        return cls(
            sec_user_agent=os.getenv("SEC_USER_AGENT", "").strip(),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-opus-5").strip(),
            db_path=db_path,
            cache_dir=cache_dir,
            sec_rate_limit=float(os.getenv("SEC_RATE_LIMIT", "8")),
            backend=os.getenv("MGT_BACKEND", "anthropic").strip().lower(),
            ollama_host=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").strip(),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:8b").strip(),
            ollama_num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "16384")),
            ollama_num_predict=int(os.getenv("OLLAMA_NUM_PREDICT", "3000")),
            ollama_repeat_penalty=float(os.getenv("OLLAMA_REPEAT_PENALTY", "1.1")),
            ollama_timeout=float(os.getenv("OLLAMA_TIMEOUT", "300")),
            chunk_chars=int(os.getenv("MGT_CHUNK_CHARS", "0")),
            prefilter=_env_flag("MGT_PREFILTER"),
            prefilter_window=int(os.getenv("MGT_PREFILTER_WINDOW", "0")),
        )

    def require_sec_user_agent(self) -> str:
        """SEC rejects requests without an identifying User-Agent."""
        if not self.sec_user_agent or "@" not in self.sec_user_agent:
            raise ConfigError(
                "SEC_USER_AGENT is missing or has no email address. "
                "Set it in .env as: 'First Last name@example.com'"
            )
        return self.sec_user_agent

    def require_anthropic_key(self) -> str:
        if not self.anthropic_api_key:
            raise ConfigError("ANTHROPIC_API_KEY is missing from .env.")
        return self.anthropic_api_key


def get_config() -> Config:
    return Config.load()
