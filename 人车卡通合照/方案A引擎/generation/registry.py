"""Provider 注册与配置解析。配置是唯一真相来源，代码里不出现供应商分支。"""
from __future__ import annotations

import json
import os
from functools import lru_cache

from .paths import GENERATION
from .providers import KIND_MAP

CONFIG_FILE = GENERATION / "config.json"


@lru_cache(maxsize=1)
def load_config() -> dict:
    return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=16)
def get_provider(name: str):
    cfg = load_config()["providers"].get(name)
    if not cfg:
        raise KeyError(f"config.json 中没有 Provider {name}")
    kind = cfg.get("kind")
    if kind not in KIND_MAP:
        raise KeyError(f"未知 Provider 类型 {kind}（可用：{list(KIND_MAP)}）")
    return KIND_MAP[kind](name, dict(cfg))


def chain() -> list[dict]:
    override = os.getenv("HIMA_HEAD_PROVIDER", "").strip()
    if override:
        return [{"provider": override, "max_attempts": 2}]
    return list(load_config()["chain"])


def fallback_name() -> str:
    return str(load_config()["fallback_provider"])


def list_providers() -> list[dict]:
    cfg = load_config()
    out = []
    for name in cfg["providers"]:
        p = get_provider(name)
        desc = p.describe()
        desc["in_chain"] = any(c["provider"] == name for c in cfg["chain"])
        desc["is_fallback"] = name == cfg["fallback_provider"]
        out.append(desc)
    return out
