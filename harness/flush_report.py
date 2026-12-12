"""全片冲刷口径日志解析：从 flush_policy.log 中提取分口径的样本档、旁路钩与对读结果。

日志标签（DUT 直出）：
  SAMPLE idx=.. name=.. policy=.. dirty_mode=.. do_flush=.. valid_rows=.. dirty_rows=..
  FLUSH  idx=.. policy=.. wb_delta=.. maint=.. done=.. drop=.. valid_rows=.. dirty_rows=..
  AFTER  idx=.. policy=.. addr=.. hit=.. rdata=.. exp_hit=..
  HOOK_FLUSH          idx=.. policy=.. done=.. drop=.. valid_rows=.. dirty_rows=.. engaged=..
  HOOK_GOLD           idx=.. policy=.. checked=.. mismatches=..
  HOOK_NEIGHBOR_VALID a_table=.. b_table=.. rounds=.. distinct=.. engaged=..
  TABLE  idx=.. policy=.. valid_table=.. dirty_table=..
"""

from __future__ import annotations

from harness import log_parser

SAMPLE_NAMES = {
    "full_dirty": "开场全脏片",
    "half_mixed": "半脏半干净混合片",
    "full_clean": "全干净有效片",
    "dirty_no_flush": "未冲刷对照",
}


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return default


def parse_flush_samples(log: str, policy_bit: int) -> list[dict]:
    """按口径位（0=保留，1=全灭）过滤样本，组装成页面可直接展示的行。"""
    samples = [s for s in log_parser.parse_tagged_lines(log, "SAMPLE")
               if _int(s.get("policy")) == policy_bit]
    flushes = {_int(f.get("idx")): f for f in log_parser.parse_tagged_lines(log, "FLUSH")
               if _int(f.get("policy")) == policy_bit}
    hooks_after = {_int(h.get("idx")): h for h in log_parser.parse_tagged_lines(log, "AFTER")
                   if _int(h.get("policy")) == policy_bit}
    # AFTER 行按样本累积：一个 idx 可能有多条，命中集合折叠成“首个地址命中/缺失”
    after_by_idx: dict[int, list[dict]] = {}
    for h in log_parser.parse_tagged_lines(log, "AFTER"):
        if _int(h.get("policy")) != policy_bit:
            continue
        after_by_idx.setdefault(_int(h.get("idx")), []).append(h)

    gold_by_idx = {_int(g.get("idx")): g for g in log_parser.parse_tagged_lines(log, "HOOK_GOLD")
                   if _int(g.get("policy")) == policy_bit}
    flush_hook_by_idx = {_int(g.get("idx")): g for g in log_parser.parse_tagged_lines(log, "HOOK_FLUSH")
                         if _int(g.get("policy")) == policy_bit}
    table_by_idx = {_int(t.get("idx")): t for t in log_parser.parse_tagged_lines(log, "TABLE")
                    if _int(t.get("policy")) == policy_bit}

    rows: list[dict] = []
    for s in samples:
        idx = _int(s.get("idx"))
        fl = flushes.get(idx, {})
        afters = after_by_idx.get(idx, [])
        gold = gold_by_idx.get(idx, {})
        fhook = flush_hook_by_idx.get(idx, {})
        tbl = table_by_idx.get(idx, {})
        do_flush = _int(s.get("do_flush"))
        post_hits = [a for a in afters if _int(a.get("hit")) == 1]
        post_misses = [a for a in afters if _int(a.get("hit")) == 0]
        rows.append({
            "idx": idx,
            "name": SAMPLE_NAMES.get(s.get("name", ""), s.get("name", "")),
            "name_key": s.get("name", ""),
            "dirty_mode": _int(s.get("dirty_mode")),
            "do_flush": bool(do_flush),
            "pre_valid_rows": _int(s.get("valid_rows")),
            "pre_dirty_rows": _int(s.get("dirty_rows")),
            "wb_delta": _int(fl.get("wb_delta")),
            "post_valid_rows": _int(fl.get("valid_rows", fhook.get("valid_rows"))),
            "post_dirty_rows": _int(fl.get("dirty_rows", fhook.get("dirty_rows"))),
            "flush_done": fhook.get("done") == "1",
            "post_hits": len(post_hits),
            "post_misses": len(post_misses),
            "hit_addrs": [a.get("addr", "") for a in post_hits],
            "miss_addrs": [a.get("addr", "") for a in post_misses],
            "gold_checked": _int(gold.get("checked")),
            "gold_mismatches": _int(gold.get("mismatches")),
            "hook_flush_engaged": fhook.get("engaged") == "1",
            "valid_table": tbl.get("valid_table", ""),
            "dirty_table": tbl.get("dirty_table", ""),
        })
    return rows


def parse_hooks(log: str, policy_bit: int) -> dict:
    """提取三类钩子的接入状态与最近一次邻核私有表核验结果。"""
    sample_by_idx = {_int(s.get("idx")): s for s in log_parser.parse_tagged_lines(log, "SAMPLE")
                     if _int(s.get("policy")) == policy_bit}
    flush_hooks = [h for h in log_parser.parse_tagged_lines(log, "HOOK_FLUSH")
                   if _int(h.get("policy")) == policy_bit]
    gold_hooks = [g for g in log_parser.parse_tagged_lines(log, "HOOK_GOLD")
                  if _int(g.get("policy")) == policy_bit]
    neighbor = log_parser.parse_tagged_lines(log, "HOOK_NEIGHBOR_VALID")

    # “冲刷过”的样本以 SAMPLE 行的 do_flush 为准
    flushed = [h for h in flush_hooks if _int(sample_by_idx.get(_int(h.get("idx")), {}).get("do_flush")) == 1]
    engaged_flush = [h for h in flushed if h.get("engaged") == "1"]
    # 对读钩只出现在真正冲刷过的样本上
    gold_flushed = [g for g in gold_hooks
                    if _int(sample_by_idx.get(_int(g.get("idx")), {}).get("do_flush")) == 1]
    gold_ok = [g for g in gold_flushed if _int(g.get("mismatches")) == 0 and _int(g.get("checked")) > 0]
    neighbor_ok = [n for n in neighbor if n.get("engaged") == "1"]

    flush_engaged = bool(flushed) and len(engaged_flush) == len(flushed)
    gold_engaged = bool(gold_flushed) and len(gold_ok) == len(gold_flushed)
    neighbor_engaged = bool(neighbor_ok)

    return {
        "flush_hook": {
            "engaged": flush_engaged,
            "samples": len(flushed),
            "engaged_samples": len(engaged_flush),
        },
        "gold_hook": {
            "engaged": gold_engaged,
            "samples": len(gold_ok),
            "mismatches": sum(_int(g.get("mismatches")) for g in gold_flushed),
        },
        "neighbor_valid_hook": {
            "engaged": neighbor_engaged,
            "rounds": max((_int(n.get("rounds")) for n in neighbor), default=0),
            "distinct": any(_int(n.get("distinct")) == 1 for n in neighbor),
        },
    }


def last_neighbor(log: str) -> dict | None:
    entries = log_parser.parse_tagged_lines(log, "HOOK_NEIGHBOR_VALID")
    return entries[-1] if entries else None


def summarize(log: str, policy_bit: int) -> dict:
    rows = parse_flush_samples(log, policy_bit)
    hooks = parse_hooks(log, policy_bit)
    total_wb = sum(r["wb_delta"] for r in rows if r["do_flush"])
    mismatch_total = sum(r["gold_mismatches"] for r in rows)
    return {
        "rows": rows,
        "hooks": hooks,
        "flushed_samples": sum(1 for r in rows if r["do_flush"]),
        "control_samples": sum(1 for r in rows if not r["do_flush"]),
        "wb_total": total_wb,
        "gold_mismatches": mismatch_total,
    }
