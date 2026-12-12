#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 - "$ROOT" <<'PY'
import os
import sys

root = sys.argv[1]
sys.path.insert(0, root)

from harness import policy

original = policy.active_policy()
try:
    # 两种口径都必须能落盘并在新进程中读回（模拟冷重启后重新锚定）
    for code in ("flush_keep", "flush_drop"):
        policy.set_active_policy(code)
        saved = policy.ACTIVE_POLICY_PATH.read_text(encoding="utf-8").strip()
        if policy.normalize_policy(saved) != code:
            print(f"POLICY_FAIL persist code={code} saved={saved}")
            sys.exit(1)
        # 环境变量优先级必须高于落盘文件
        expected = policy.opposite_policy(code)
        os.environ["WAYCACHE_FLUSH_POLICY"] = expected
        if policy.active_policy() != expected:
            print(f"POLICY_FAIL env_override code={code}")
            sys.exit(1)
        del os.environ["WAYCACHE_FLUSH_POLICY"]
        # 清除环境后应回落到落盘文件
        if policy.active_policy() != code:
            print(f"POLICY_FAIL fallback code={code} got={policy.active_policy()}")
            sys.exit(1)
    # 相反口径必须成对互斥
    if policy.opposite_policy("flush_keep") != "flush_drop" or policy.opposite_policy("flush_drop") != "flush_keep":
        print("POLICY_FAIL opposite_pair")
        sys.exit(1)
finally:
    policy.set_active_policy(original)

print(f"POLICY_PASS active={original}")
PY
