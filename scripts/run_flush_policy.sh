#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"
RTL="rtl/addr_decoder.v rtl/tag_array.v rtl/data_array.v rtl/repl_lru.v rtl/hit_arbiter.v rtl/wb_buffer.v rtl/refill_fsm.v rtl/maint_engine.v rtl/perf_counters.v rtl/bus_watchdog.v rtl/line_checksum.v rtl/waycache_top.v"
iverilog -g2005 -I rtl -o "$OUT/flush_policy.vvp" $RTL tb/tb_flush_policy.v
vvp "$OUT/flush_policy.vvp" 2>&1 | tee "$OUT/flush_policy.log"
grep -q "SIM_PASS flush_policy" "$OUT/flush_policy.log"
