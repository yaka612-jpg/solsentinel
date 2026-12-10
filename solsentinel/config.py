"""Configuration for SolSentinel."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    coingecko_api_key: str
    coingecko_api_tier: str
    solana_rpc_url: str
    patrol_interval_sec: int
    enable_bg_patrol: bool
    database_path: Path

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv(BASE_DIR / ".env")
        db_raw = os.environ.get("DATABASE_PATH", str(BASE_DIR / "data" / "solsentinel.db"))
        return cls(
            host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "8790")),
            coingecko_api_key=os.environ.get("COINGECKO_API_KEY", "").strip(),
            coingecko_api_tier=os.environ.get("COINGECKO_API_TIER", "demo").strip().lower(),
            solana_rpc_url=os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com").strip(),
            patrol_interval_sec=max(60, int(os.environ.get("PATROL_INTERVAL_SEC", "300"))),
            enable_bg_patrol=os.environ.get("ENABLE_BG_PATROL", "1").strip() not in ("0", "false", "False"),
            database_path=Path(db_raw),
        )
