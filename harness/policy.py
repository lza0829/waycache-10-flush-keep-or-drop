"""全片冲刷有效位口径：唯一真值来源。

两种互斥口径：
  flush_keep — 冲刷后仍有效：写回脏行并清脏位，保留有效位与标记，原地址可继续命中。
  flush_drop — 冲刷后全灭：写回脏行后打灭全部有效位，原地址后续读一律缺失回填。

口径优先级：环境变量 WAYCACHE_FLUSH_POLICY > policies/active_policy.txt > 默认 flush_keep。
所有观测页与联检终评都必须经此模块取口径，不得各自另编一套有效位结论。
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICIES_DIR = ROOT / "policies"
ACTIVE_POLICY_PATH = POLICIES_DIR / "active_policy.txt"

DEFAULT_POLICY = "flush_keep"

POLICY_DEFS: dict[str, dict] = {
    "flush_keep": {
        "code": "flush_keep",
        "name": "冲刷后仍有效",
        "drop_valid": False,
        "drop_valid_bit": 0,
        "desc": "全片冲刷写回脏行并清脏位，保持有效位便于后续命中",
        "post_flush_hit": "命中",
        "hit_word": "冲刷后继续命中",
        "color": "ok",
    },
    "flush_drop": {
        "code": "flush_drop",
        "name": "冲刷后全灭",
        "drop_valid": True,
        "drop_valid_bit": 1,
        "desc": "全片冲刷写回脏行后同时清除全部有效位，后续读必须重走缺失回填",
        "post_flush_hit": "缺失",
        "hit_word": "冲刷后一律缺失",
        "color": "warn",
    },
}

# 兼容按具体档位代号传入（与 configs/profiles 中的两档保持一致）
_ALIASES = {
    "flush_keep_valid": "flush_keep",
    "flush_drop_valid": "flush_drop",
    "keep": "flush_keep",
    "drop": "flush_drop",
    "0": "flush_keep",
    "1": "flush_drop",
}


def normalize_policy(value: str | None) -> str:
    """把任意写法归一到两种合法口径之一；非法值回落到默认口径。"""
    if not value:
        return DEFAULT_POLICY
    key = str(value).strip().lower()
    key = _ALIASES.get(key, key)
    return key if key in POLICY_DEFS else DEFAULT_POLICY


def active_policy() -> str:
    """当前生效口径：环境变量优先，其次持久化文件，最后默认。"""
    env_value = os.environ.get("WAYCACHE_FLUSH_POLICY")
    if env_value:
        return normalize_policy(env_value)
    if ACTIVE_POLICY_PATH.exists():
        try:
            return normalize_policy(ACTIVE_POLICY_PATH.read_text(encoding="utf-8"))
        except OSError:
            return DEFAULT_POLICY
    return DEFAULT_POLICY


def policy_def(code: str | None = None) -> dict:
    return dict(POLICY_DEFS[normalize_policy(code or active_policy())])


def opposite_policy(code: str | None = None) -> str:
    cur = normalize_policy(code or active_policy())
    return "flush_drop" if cur == "flush_keep" else "flush_keep"


def set_active_policy(code: str) -> str:
    """切换口径并持久化，供系统冷启动后继续锚定同一口径。"""
    normalized = normalize_policy(code)
    POLICIES_DIR.mkdir(parents=True, exist_ok=True)
    ACTIVE_POLICY_PATH.write_text(normalized + "\n", encoding="utf-8")
    # 同步进程内环境，保证同一进程后续页面读取一致
    os.environ["WAYCACHE_FLUSH_POLICY"] = normalized
    return normalized


def all_policies() -> list[dict]:
    return [dict(v) for v in POLICY_DEFS.values()]
