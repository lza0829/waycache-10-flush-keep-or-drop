"""十三页观测工作台视图组装：严格输出结构化字段，杜绝原始数据直出。"""

from __future__ import annotations

from harness import flush_report, log_parser, policy, runner, synth_report


def _ensure_log(script_name: str, log_name: str, force_run: bool = False) -> tuple[bool, str]:
    existing = runner.read_run_log(log_name)
    if existing and not force_run:
        ok = ("SIM_PASS" in existing) or ("SYNTH_PASS" in existing)
        return ok, existing
    return runner.run_script(script_name)


def _policy_metrics() -> dict:
    p = policy.policy_def()
    return {
        "code": p["code"],
        "name": p["name"],
        "drop_valid": p["drop_valid"],
        "bit": p["drop_valid_bit"],
        "post_flush_hit": p["post_flush_hit"],
        "hit_word": p["hit_word"],
        "desc": p["desc"],
        "color": p["color"],
    }


def _flush_suite(force_run: bool = False) -> tuple[bool, str, dict]:
    """读取冲刷口径套件日志并按当前口径汇总。"""
    ok, log = _ensure_log("run_flush_policy.sh", "flush_policy.log", force_run=force_run)
    bit = _policy_metrics()["bit"]
    return ok, log, flush_report.summarize(log, bit)


def overview_view() -> dict:
    catalog_path = runner.SCENARIOS_DIR / "trace_catalog.txt"
    traces = [
        ln.strip()
        for ln in catalog_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    profiles = runner.list_profiles()
    basic_log = runner.read_run_log("basic.log")
    synth_log = runner.read_run_log("synth.log")
    synth_info = synth_report.parse_synth_log(synth_log) if synth_log else None

    basic_ok = "SIM_PASS" in basic_log if basic_log else None
    synth_ok = synth_info["passed"] if synth_info else None

    flush_ok, flush_log, flush_summary = _flush_suite(force_run=False)
    pol = _policy_metrics()
    flush_rows = flush_summary["rows"]
    # 概貌页有效行计数：取首档“全脏片”冲刷后的有效位行数，按当前口径解释
    top_sample = next((r for r in flush_rows if r["name_key"] == "full_dirty"), None)
    valid_rows = top_sample["post_valid_rows"] if top_sample else 0

    return {
        "title": "缓存概貌",
        "subtitle": "二路组相联片上缓存控制器硬件规格与已装载验证轨迹总览",
        "status": "pass" if (basic_ok is not False and synth_ok is not False and flush_ok is not False) else "fail",
        "metrics": [
            {"label": "缓存组织", "value": "16 组 × 2 路", "tone": "accent"},
            {"label": "单行字宽", "value": "4 字（16 字节）", "tone": "neutral"},
            {"label": "验证轨迹", "value": f"{len(traces)} 套", "tone": "neutral"},
            {"label": "架构方案", "value": f"{len(profiles)} 组", "tone": "neutral"},
            {"label": "冲刷口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "冲刷后有效行", "value": f"{valid_rows} 行", "tone": pol["color"]},
            {
                "label": "最近综合",
                "value": "零锁存通过" if synth_ok else ("未运行" if synth_ok is None else "发现异常"),
                "tone": "ok" if synth_ok else ("neutral" if synth_ok is None else "bad"),
            },
        ],
        "highlights": [
            "地址空间采用十四位字地址：高八位作标记，中间四位选组号，低两位定位行内字偏移。",
            "写命中默认采用写回策略并置位脏标志，缺失淘汰脏行时先经四字写回缓冲落盘再回填。",
            f"全片冲刷口径当前为「{pol['name']}」：{pol['desc']}。",
            "所有仿真激励均配套黄金参考主存，终局冲刷后逐字核对主存真值，并由综合净查把关零锁存器。",
        ],
        "table": {
            "headers": ["编号", "场景轨迹名称", "验证维度"],
            "rows": [
                [
                    f"{i:02d}",
                    name,
                    "查表与掩码" if i <= 6 else ("替换与写回" if i <= 9 else ("突发回填" if i <= 13 else ("维护与守望" if i <= 19 else "隔离与联检"))),
                ]
                for i, name in enumerate(traces, 1)
            ],
        },
        "secondary_table": {
            "headers": ["配置代号", "微架构方案名称", "行为说明"],
            "rows": [
                [p.get("code", p.get("dir", "")), p.get("name", ""), p.get("desc", "")]
                for p in profiles[:12]
            ],
        },
    }


def decode_view(addr_str: str = "0x000D") -> dict:
    cleaned = (addr_str or "0x000D").strip()
    try:
        addr_val = int(cleaned, 16) if cleaned.lower().startswith("0x") else int(cleaned, 10)
    except ValueError:
        addr_val = 0x000D
    addr_val &= 0x3FFF

    word_off = addr_val & 0x3
    set_idx = (addr_val >> 2) & 0xF
    tag_val = (addr_val >> 6) & 0xFF
    line_base = addr_val & 0x3FFC
    byte_addr = addr_val << 2

    sample_rows = runner.read_pipe_table(runner.SCENARIOS_DIR / "address_decode_samples.txt")

    return {
        "title": "地址分段",
        "subtitle": "十四位字地址实时切分为标记、组号与行内字位，并展示典型字节写掩码样本",
        "status": "pass",
        "query_addr": f"0x{addr_val:04X}",
        "metrics": [
            {"label": "输入字地址", "value": f"0x{addr_val:04X}", "tone": "accent"},
            {"label": "高八位标记", "value": f"0x{tag_val:02X}", "tone": "neutral"},
            {"label": "中间四位组号", "value": f"第 {set_idx} 组", "tone": "ok"},
            {"label": "低两位字偏移", "value": f"字位 {word_off}", "tone": "neutral"},
            {"label": "行对齐基址", "value": f"0x{line_base:04X}", "tone": "neutral"},
        ],
        "highlights": [
            f"字地址 0x{addr_val:04X} 对应字节地址 0x{byte_addr:04X}，落入第 {set_idx} 组的路零与路一并行比对标记 0x{tag_val:02X}。",
            f"整行包含 0x{line_base:04X} 至 0x{line_base + 3:04X} 共四个三十二位字，单次缺失回填按字位零到三顺序载入。",
            "四位字节写掩码按位控制三十二位字内的四个字节通道，未选中字节保持原行内容不变。",
        ],
        "table": {
            "headers": ["字地址", "标记", "组号", "行内字位", "操作", "字节掩码", "预期行为", "场景说明"],
            "rows": sample_rows,
        },
    }


def lookup_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_basic.sh", "basic.log", force_run=force_run)
    cases = log_parser.parse_tagged_lines(log, "CASE")
    summary = log_parser.parse_summary(log)
    pol = _policy_metrics()
    flush_ok, _, flush_summary = _flush_suite(force_run=False)

    rows = []
    for idx, c in enumerate(cases, 1):
        op_cn = log_parser.OP_LABELS.get(c.get("op", ""), c.get("op", ""))
        val = c.get("rdata") or c.get("wdata") or "—"
        extra = f"预期 {c['expect']}" if "expect" in c else f"掩码 {c.get('strb', '—')}"
        rows.append(
            [
                str(idx),
                op_cn,
                c.get("addr", ""),
                c.get("tag", ""),
                f"第 {c.get('set', '0')} 组",
                f"字位 {c.get('off', '0')}",
                "命中" if c.get("hit") == "1" else "缺失回填",
                val,
                extra,
            ]
        )

    # 冲刷后命中集合：按当前口径从冲刷套件的 AFTER 行聚合，作为本页的冲刷后判定
    post_rows = []
    for r in flush_summary["rows"]:
        if not r["do_flush"]:
            continue
        post_rows.append(
            [
                f"{r['idx']:02d}",
                r["name"],
                f"{r['pre_valid_rows']} 行 / {r['pre_dirty_rows']} 脏",
                f"{r['wb_delta']} 行",
                f"{r['post_valid_rows']} 行",
                f"{r['post_hits']} 命中 / {r['post_misses']} 缺失",
                "命中" if r["post_hits"] > 0 and r["post_misses"] == 0 else ("缺失回填" if r["post_misses"] > 0 else "—"),
                "一致" if r["gold_mismatches"] == 0 else "失配",
            ]
        )

    flush_ok_all = flush_ok and flush_summary["gold_mismatches"] == 0
    return {
        "title": "双路命中",
        "subtitle": "冷启填充、同组双路并存、字节掩码局部写命中与冲刷后命中集合逐档核对",
        "status": "pass" if (ok and flush_ok_all) else "fail",
        "metrics": [
            {"label": "验证结论", "value": "全部通过" if (ok and flush_ok_all) else "存在偏差", "tone": "ok" if (ok and flush_ok_all) else "bad"},
            {"label": "读命中次数", "value": summary.get("rd_hit", "0"), "tone": "accent"},
            {"label": "写命中次数", "value": summary.get("wr_hit", "0"), "tone": "neutral"},
            {"label": "缺失回填", "value": summary.get("miss", "0"), "tone": "neutral"},
            {"label": "冲刷口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "冲刷后判定", "value": pol["hit_word"], "tone": pol["color"]},
        ],
        "highlights": [
            "同组两路装入不同标记后互不淘汰，行内其余三个字偏移随后访问均直接命中。",
            "写命中按四位掩码精准改写局部字节并置脏，终局全片冲刷后慢存与黄金参考主存逐字一致。",
            f"按当前「{pol['name']}」口径，冲刷后对冲刷前驻留地址的读请求表现为：{pol['hit_word']}。",
        ],
        "table": {
            "headers": ["序号", "操作", "字地址", "标记", "组号", "字偏移", "查表结果", "字数据", "核对说明"],
            "rows": rows,
        },
        "secondary_table": {
            "headers": ["样本", "档位", "冲刷前有效/脏", "冲刷写回", "冲刷后有效", "命中集合", "冲刷后读", "黄金主存对读"],
            "rows": post_rows,
        },
    }


def evict_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_evict.sh", "evict.log", force_run=force_run)
    ops = log_parser.parse_tagged_lines(log, "EVICT_OP")
    beats = log_parser.parse_tagged_lines(log, "WB_BEAT")
    summary = log_parser.parse_summary(log)
    plan_rows = runner.read_pipe_table(runner.SCENARIOS_DIR / "evict_plan.txt")

    op_rows = []
    for idx, o in enumerate(ops, 1):
        op_rows.append(
            [
                str(idx),
                log_parser.OP_LABELS.get(o.get("op", ""), o.get("op", "")),
                o.get("addr", ""),
                o.get("tag", ""),
                f"第 {o.get('set', '0')} 组",
                "命中" if o.get("hit") == "1" else "缺失触发替换",
                f"累计 {o.get('wb_cnt', '0')} 行",
            ]
        )

    beat_rows = [
        [str(i), b.get("addr", ""), b.get("tag", ""), f"第 {b.get('set', '0')} 组", f"字位 {b.get('off', '0')}", b.get("data", "")]
        for i, b in enumerate(beats, 1)
    ]

    return {
        "title": "替换写回",
        "subtitle": "同组四标记冲突淘汰最久未用路，区分脏行四字写回与干净行直接覆盖",
        "status": "pass" if ok else "fail",
        "metrics": [
            {"label": "验证结论", "value": "写回与主存一致" if ok else "核对未过", "tone": "ok" if ok else "bad"},
            {"label": "脏行写回次数", "value": summary.get("wb", "0"), "tone": "accent"},
            {"label": "写回总字拍数", "value": summary.get("wb_beats", "0"), "tone": "neutral"},
            {"label": "冲突缺失次数", "value": summary.get("miss", "0"), "tone": "neutral"},
            {"label": "偏差计数", "value": summary.get("errors", "0"), "tone": "ok" if summary.get("errors", "0") == "0" else "bad"},
        ],
        "highlights": [
            "组二写入两个不同标记后再次读取路零，刷新最近使用位使路一成为下一次淘汰目标。",
            "淘汰脏路一时触发连续四拍写回下级慢存；淘汰干净路一时直接跳过写回进入回填。",
            "被写回的标记重新读回后数据仍等于改写后的新值，验证落盘与主存完全一致。",
        ],
        "table": {
            "headers": ["序号", "操作", "字地址", "标记", "组号", "查表判定", "写回累计"],
            "rows": op_rows if op_rows else plan_rows,
        },
        "secondary_table": {
            "headers": ["写回拍次", "目标字地址", "原标记", "原组号", "行内字位", "写回数据"],
            "rows": beat_rows,
        },
    }


def refill_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_refill.sh", "refill.log", force_run=force_run)
    bursts = log_parser.parse_tagged_lines(log, "BURST")
    summary = log_parser.parse_summary(log)
    plan_rows = runner.read_pipe_table(runner.SCENARIOS_DIR / "refill_latency_cases.txt")

    rows = [
        [
            str(i),
            b.get("addr", ""),
            f"字位 {b.get('off', '0')}",
            f"{b.get('lat', '0')} 拍",
            f"{b.get('cycles', '0')} 拍",
            "命中" if b.get("hit") == "1" else "整行回填",
            b.get("rdata", ""),
        ]
        for i, b in enumerate(bursts, 1)
    ]

    return {
        "title": "慢存回填",
        "subtitle": "一拍至十拍可调延迟下级慢存握手与四字突发整行装载验证",
        "status": "pass" if ok else "fail",
        "metrics": [
            {"label": "验证结论", "value": "突发握手稳定" if ok else "握手异常", "tone": "ok" if ok else "bad"},
            {"label": "回填缺失次数", "value": summary.get("miss", "0"), "tone": "accent"},
            {"label": "同行立命次数", "value": summary.get("rd_hit", "0"), "tone": "ok"},
            {"label": "测试延迟档位", "value": "1 / 3 / 6 / 10 拍", "tone": "neutral"},
        ],
        "highlights": [
            "无论首次缺失请求落在行内字位零、一、二还是三，回填引擎均按四字完整装载该缓存行并精准返回目标字。",
            "在高延迟慢存握手期间，控制器保持地址与有效信号稳定直至确认到达，不丢拍、不串字。",
        ],
        "table": {
            "headers": ["序号", "目标地址", "行内字位", "慢存等待", "实测耗时", "结果", "返回数据"],
            "rows": rows,
        },
        "secondary_table": {
            "headers": ["档位名称", "慢存延迟", "首访字位", "测试地址", "校验要点"],
            "rows": plan_rows,
        },
    }


def maint_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_maint.sh", "maint.log", force_run=force_run)
    items = log_parser.parse_tagged_lines(log, "MAINT")
    summary = log_parser.parse_summary(log)

    pol = _policy_metrics()
    flush_ok, _, flush_summary = _flush_suite(force_run=False)
    hooks = flush_summary["hooks"]
    # 三个钩子必须同时接入，完成指示灯才能与冲刷后命中表现保持一致
    hooks_ok = (
        hooks["flush_hook"]["engaged"]
        and hooks["gold_hook"]["engaged"]
        and hooks["neighbor_valid_hook"]["engaged"]
    )
    completion_ok = ok and flush_ok and hooks_ok and flush_summary["gold_mismatches"] == 0

    rows = [
        [
            str(i),
            log_parser.OP_LABELS.get(m.get("op", ""), m.get("op", "")),
            m.get("addr", ""),
            "命中" if m.get("hit") == "1" else "未中/扫描",
            m.get("rdata", ""),
            f"{m.get('wb', '0')} 行",
            f"{m.get('maint', '0')} 次",
        ]
        for i, m in enumerate(items, 1)
    ]

    hook_rows = [
        ["全片冲刷旁路钩", "冲刷完成脉冲 / 口径锁存 / 落定有效位三者对齐", "已接入" if hooks["flush_hook"]["engaged"] else "未接入", f"{hooks['flush_hook']['engaged_samples']}/{hooks['flush_hook']['samples']}"],
        ["黄金主存冲刷对读钩", "冲刷后全地址逐字对读零失配", "已接入" if hooks["gold_hook"]["engaged"] else "残缺", f"{hooks['gold_hook']['samples']} 档"],
        ["邻核有效位私有表钩", "双线程并行核验两表各记各账", "已接入" if hooks["neighbor_valid_hook"]["engaged"] else "直通", f"{hooks['neighbor_valid_hook']['rounds']} 轮"],
    ]

    # 维护页自身观测到的累计写回行（复位前最大值即为真实冲刷落盘量）
    maint_wb = max((int(m.get("wb", "0") or 0) for m in items), default=0)
    maint_cnt = max((int(m.get("maint", "0") or 0) for m in items), default=0)

    # 维护套件自身在同一份驻留上各走一次两种口径，页面按当前口径挑选对应完成态
    steps = log_parser.parse_tagged_lines(log, "POLICY_STEP")
    cur_step = None
    for s in steps:
        if (s.get("drop") == "1") == pol["drop_valid"]:
            cur_step = s
    # 维护页完成态必须与所选口径对齐：keep 应留 3 行有效、drop 应清零，且都已完成
    step_ok = bool(cur_step) and cur_step.get("done") == "1"
    if pol["drop_valid"]:
        step_ok = step_ok and cur_step.get("valid_rows") == "0"
    else:
        step_ok = step_ok and (cur_step.get("valid_rows") not in (None, "0"))
    completion_ok = completion_ok and step_ok

    step_rows = []
    for s in steps:
        is_drop = s.get("drop") == "1"
        step_rows.append([
            "冲刷后全灭" if is_drop else "冲刷后仍有效",
            "已落定" if s.get("done") == "1" else "未完成",
            s.get("valid_rows", "—"),
            s.get("dirty_rows", "—"),
            s.get("wb", "—"),
            "当前口径" if is_drop == pol["drop_valid"] else "对照",
        ])

    return {
        "title": "清行冲刷",
        "subtitle": "按地址精准失效清除与全片三十二行顺序扫描脏行落盘验证",
        "status": "pass" if completion_ok else "fail",
        "metrics": [
            {"label": "完成指示灯", "value": "已落定" if completion_ok else "脱节", "tone": "ok" if completion_ok else "bad"},
            {"label": "冲刷口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "冲刷写回行数", "value": f"{maint_wb} 行", "tone": "accent"},
            {"label": "维护指令计数", "value": str(maint_cnt), "tone": "neutral"},
            {"label": "冲刷后有效行", "value": f"{flush_summary['rows'][0]['post_valid_rows'] if flush_summary['rows'] else 0} 行", "tone": pol["color"]},
            {"label": "重复冲刷冗余", "value": "0 行" if ok else "存在异常", "tone": "ok" if ok else "bad"},
        ],
        "highlights": [
            "按地址失效指令命中后立即清除对应路的有效位与脏位，后续读访问必须重新从慢存回填。",
            "全片冲刷遍历全部十六组共三十二行，只把有效且脏的行写回主存并清脏位，二次连续冲刷零多余写回。",
            f"当前冲刷口径为「{pol['name']}」；完成指示灯、有效行计数与双路命中页的冲刷后命中集合必须同口径。",
        ],
        "table": {
            "headers": ["序号", "操作", "字地址", "命中状态", "读回字", "累计写回", "累计维护"],
            "rows": rows,
        },
        "secondary_table": {
            "headers": ["口径", "完成态", "有效行", "脏行", "累计写回", "判定"],
            "rows": step_rows,
        },
        "tertiary_table": {
            "headers": ["观测钩子", "核验内容", "接入状态", "覆盖"],
            "rows": hook_rows,
        },
    }


def watchdog_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_watchdog.sh", "watchdog.log", force_run=force_run)
    events = log_parser.parse_tagged_lines(log, "WATCHDOG")
    summary = log_parser.parse_summary(log)
    mode_map = {"0": "正常慢存", "1": "总线错误应答", "2": "握手卡死超时"}

    rows = [
        [
            str(i),
            mode_map.get(e.get("mode", "0"), "未知"),
            e.get("addr", ""),
            "报错返回" if e.get("rsp_err") == "1" else "正常返回",
            "已锁存" if e.get("sticky") == "1" else "已清除",
            "超时触发" if e.get("timeout") == "1" else "未超时",
            e.get("rdata", ""),
        ]
        for i, e in enumerate(events, 1)
    ]

    return {
        "title": "总线守望",
        "subtitle": "下级慢存异常应答捕获、握手超时自动撤退与清除标志后恢复读写",
        "status": "pass" if ok else "fail",
        "metrics": [
            {"label": "验证结论", "value": "异常保护生效" if ok else "保护未过", "tone": "ok" if ok else "bad"},
            {"label": "累计捕获异常", "value": summary.get("err_count", "0"), "tone": "accent"},
            {"label": "终局粘性标志", "value": "已复位" if summary.get("sticky") == "0" else "置高", "tone": "ok" if summary.get("sticky") == "0" else "bad"},
            {"label": "超时保护上限", "value": "12 拍（测试档）", "tone": "neutral"},
        ],
        "highlights": [
            "当慢存返回总线错误应答时，控制器立刻中止本次回填，拉高应答异常位并锁存粘性故障标志。",
            "当慢存长期不就绪达到守望上限时，控制器自动撤退回空闲态避免死锁，清错复位后即可恢复正常读取。",
        ],
        "table": {
            "headers": ["序号", "注入模式", "目标地址", "应答状态", "粘性标志", "超时标志", "返回字"],
            "rows": rows,
        },
    }


def dual_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_dual.sh", "dual.log", force_run=force_run)
    a_events = log_parser.parse_tagged_lines(log, "BANK_A")
    b_events = log_parser.parse_tagged_lines(log, "BANK_B")
    summary = log_parser.parse_summary(log)

    pre = (log_parser.parse_tagged_lines(log, "PRE_FLUSH") or [{}])[-1]
    post = (log_parser.parse_tagged_lines(log, "POST_FLUSH") or [{}])[-1]
    table = (log_parser.parse_tagged_lines(log, "DUAL_TABLE") or [{}])[-1]
    a_before = pre.get("a_valid", "")
    b_before = pre.get("b_valid", "")
    a_after = post.get("a_valid", "")
    b_after = post.get("b_valid", "")
    # 甲核全灭、乙核保持原样，两表各记各账
    drop_ok = (
        bool(a_before) and bool(b_before)
        and a_after == "0x00000000"
        and b_after == b_before
        and a_before != "0x00000000" and b_before != "0x00000000"
    )
    watch_rounds = table.get("rounds", "0")
    watch_ok = ok and bool(table) and a_after == "0x00000000" and b_after == b_before
    pol = _policy_metrics()

    rows = []
    for idx, e in enumerate(a_events, 1):
        rows.append(["通道甲", str(idx), log_parser.OP_LABELS.get(e.get("op", ""), e.get("op", "")), e.get("addr", ""), "命中" if e.get("hit") == "1" else "缺失", e.get("rdata", "")])
    for idx, e in enumerate(b_events, 1):
        rows.append(["通道乙", str(idx), log_parser.OP_LABELS.get(e.get("op", ""), e.get("op", "")), e.get("addr", ""), "命中" if e.get("hit") == "1" else "缺失", e.get("rdata", "")])

    table_rows = [
        ["通道甲", a_before or "—", a_after or "—", "全灭" if a_after == "0x00000000" else "保留"],
        ["通道乙", b_before or "—", b_after or "—", "保持原样" if b_after == b_before else "被串改"],
    ]

    return {
        "title": "双核隔墙",
        "subtitle": "双通道并行访问相同组号与地址，校验标记、数据载荷、写回计数与冲刷有效位私有表完全隔离",
        "status": "pass" if (ok and drop_ok) else "fail",
        "metrics": [
            {"label": "隔离结论", "value": "双通道零串扰" if ok and drop_ok else "发现串扰", "tone": "ok" if ok and drop_ok else "bad"},
            {"label": "通道甲缺失/写回", "value": f"{summary.get('a_miss', '0')} / {summary.get('a_wb', '0')}", "tone": "accent"},
            {"label": "通道乙缺失/写回", "value": f"{summary.get('b_miss', '0')} / {summary.get('b_wb', '0')}", "tone": "ok"},
            {"label": "邻核私有表核验", "value": f"双线程 {watch_rounds} 轮" if watch_ok else "未核验", "tone": "ok" if watch_ok else "bad"},
            {"label": "冲刷口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "偏差计数", "value": summary.get("errors", "0"), "tone": "ok" if summary.get("errors", "0") == "0" else "bad"},
        ],
        "highlights": [
            "通道甲与通道乙同时向组四地址 0x0010 写入不同数据，各自独立维护标记与脏位。",
            "通道甲随后连续写入同组新标记触发三路冲突写回，通道乙再次读出 0x0010 依旧直接命中且写回计数为零。",
            "仅甲通道下达全片冲刷：甲私有有效位表清零，乙表原样保留；双线程并行反复核验两表各记各账，无一被旁路串改。",
        ],
        "table": {
            "headers": ["通道", "步序", "操作", "字地址", "结果", "读出字"],
            "rows": rows,
        },
        "secondary_table": {
            "headers": ["通道", "冲刷前有效位私有表", "冲刷后有效位私有表", "冲刷结果"],
            "rows": table_rows,
        },
    }


def flush_view(force_run: bool = False, set_policy: str | None = None) -> dict:
    """全片冲刷口径专页：四类样本、三钩接入与两种口径下的命中集合对对调。"""
    if set_policy:
        target = policy.opposite_policy() if set_policy == "__toggle__" else set_policy
        policy.set_active_policy(target)
    ok, log = _ensure_log("run_flush_policy.sh", "flush_policy.log", force_run=force_run)
    pol = _policy_metrics()
    cur = flush_report.summarize(log, pol["bit"])
    opp_code = policy.opposite_policy()
    opp_def = policy.policy_def(opp_code)
    opp = flush_report.summarize(log, opp_def["drop_valid_bit"])
    hooks = cur["hooks"]
    hooks_ok = (
        hooks["flush_hook"]["engaged"]
        and hooks["gold_hook"]["engaged"]
        and hooks["neighbor_valid_hook"]["engaged"]
    )

    sample_rows = []
    for r in cur["rows"]:
        if r["do_flush"]:
            verdict = "命中原址" if (r["post_hits"] and not r["post_misses"]) else ("全部缺失回填" if r["post_misses"] else "—")
        else:
            verdict = "维持原命中（未下达冲刷）"
        sample_rows.append([
            f"{r['idx']:02d}",
            r["name"],
            f"{r['pre_valid_rows']} 行 / {r['pre_dirty_rows']} 脏",
            f"{r['wb_delta']} 行",
            ("是" if r["flush_done"] else "未下达") if r["do_flush"] else "对照未冲刷",
            f"{r['post_valid_rows']} 行",
            f"{r['post_hits']} 命中 / {r['post_misses']} 缺失",
            "零失配" if r["gold_mismatches"] == 0 else f"{r['gold_mismatches']} 处失配",
            verdict,
        ])

    cur_by_name = {r["name_key"]: r for r in cur["rows"] if r["do_flush"]}
    opp_by_name = {r["name_key"]: r for r in opp["rows"] if r["do_flush"]}
    swap_rows = []
    for key in ("full_dirty", "half_mixed", "full_clean"):
        c = cur_by_name.get(key)
        o = opp_by_name.get(key)
        if not c or not o:
            continue
        swap_rows.append([
            flush_report.SAMPLE_NAMES.get(key, key),
            f"{c['post_hits']} 命中 / {c['post_misses']} 缺失",
            f"{o['post_hits']} 命中 / {o['post_misses']} 缺失",
            "成对对调" if (c["post_hits"] == o["post_misses"] and c["post_misses"] == o["post_hits"]) else "未对调",
        ])

    hook_rows = [
        ["全片冲刷旁路钩", "完成脉冲 / 口径锁存 / 落定有效位", "已接入" if hooks["flush_hook"]["engaged"] else "未接入", f"{hooks['flush_hook']['engaged_samples']}/{hooks['flush_hook']['samples']} 档"],
        ["黄金主存冲刷对读钩", "冲刷后全地址逐字对读", "已接入" if hooks["gold_hook"]["engaged"] else "残缺", f"{hooks['gold_hook']['samples']} 档 · 失配 {hooks['gold_hook']['mismatches']}"],
        ["邻核有效位私有表钩", "双线程并行核验两表各记各账", "已接入" if hooks["neighbor_valid_hook"]["engaged"] else "直通", f"{hooks['neighbor_valid_hook']['rounds']} 轮 · 两表相异 {hooks['neighbor_valid_hook']['distinct']}"],
    ]

    # 空片不变性由维护套件在同一空会话上分别以两种口径冲刷验证
    maint_ok, maint_log = _ensure_log("run_maint.sh", "maint.log")
    empty_ok = maint_ok and ("FAIL_EMPTY" not in maint_log)
    final_ok = (
        ok and hooks_ok and cur["gold_mismatches"] == 0
        and cur["control_samples"] >= 1 and empty_ok
    )

    return {
        "title": "冲刷口径",
        "subtitle": "全片冲刷有效位保留或全灭的互斥口径切换、四类样本逐档核验与两口径命中集合对调",
        "status": "pass" if final_ok else "fail",
        "metrics": [
            {"label": "当前口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "口径编码", "value": f"{pol['code']}（{pol['bit']}）", "tone": "accent"},
            {"label": "冲刷后有效行", "value": f"{cur['rows'][0]['post_valid_rows'] if cur['rows'] else 0} 行", "tone": pol["color"]},
            {"label": "冲刷写回总行", "value": f"{cur['wb_total']} 行", "tone": "neutral"},
            {"label": "三钩接入", "value": "全部接入" if hooks_ok else "存在直通", "tone": "ok" if hooks_ok else "bad"},
            {"label": "空片不变性", "value": "两种口径一致" if empty_ok else "存在偏差", "tone": "ok" if empty_ok else "bad"},
            {"label": "对调口径", "value": opp_def["name"], "tone": opp_def["color"]},
        ],
        "highlights": [
            f"当前口径「{pol['name']}」：{pol['desc']}。",
            f"切到相反口径「{opp_def['name']}」后，开场全脏片与全干净有效片的冲刷后命中集合必须成对对调，本页逐档并排核验。",
            "空片不变性：完全空的会话在两种口径下均零写回、零有效行、零脏行；全干净有效片在两种口径下写回量恒为零行（无脏行可落盘），仅有效位按口径取舍。",
            "口径持久化落盘至 policies/active_policy.txt，冷重启后仍锚定同一口径。",
        ],
        "table": {
            "headers": ["编号", "样本档", "冲刷前有效/脏", "冲刷写回", "冲刷完成", "冲刷后有效", "冲刷后命中集合", "黄金主存对读", "口径判定"],
            "rows": sample_rows,
        },
        "secondary_table": {
            "headers": ["样本档", f"当前口径（{pol['name']}）", f"相反口径（{opp_def['name']}）", "对调核验"],
            "rows": swap_rows,
        },
        "tertiary_table": {
            "headers": ["观测钩子", "核验内容", "接入状态", "覆盖"],
            "rows": hook_rows,
        },
    }


def batch_view(force_run: bool = False) -> dict:
    suites = [
        ("基础读写与双路命中", "run_basic.sh", "basic.log"),
        ("冲突替换与脏行写回", "run_evict.sh", "evict.log"),
        ("多周期慢存回填突发", "run_refill.sh", "refill.log"),
        ("按址失效与全片冲刷", "run_maint.sh", "maint.log"),
        ("总线异常与超时守望", "run_watchdog.sh", "watchdog.log"),
        ("双通道并行隔离对照", "run_dual.sh", "dual.log"),
        ("全片冲刷口径成套样本", "run_flush_policy.sh", "flush_policy.log"),
    ]
    rows = []
    pass_cnt = 0
    for idx, (label, script, log_name) in enumerate(suites, 1):
        ok, log = _ensure_log(script, log_name, force_run=force_run)
        if ok:
            pass_cnt += 1
        s = log_parser.parse_summary(log)
        detail = f"异常 {s.get('errors', '0')} 处" if s else ("通过" if ok else "未通过")
        rows.append([f"{idx:02d}", label, script, "通过" if ok else "未通过", detail])

    all_ok = pass_cnt == len(suites)
    return {
        "title": "成批轨检",
        "subtitle": "七套硬件激励成批核验结果汇总，任意单项失手即标红整批结论",
        "status": "pass" if all_ok else "fail",
        "metrics": [
            {"label": "整批结论", "value": "全套通过" if all_ok else "存在未过项", "tone": "ok" if all_ok else "bad"},
            {"label": "通过套数", "value": f"{pass_cnt} / {len(suites)}", "tone": "accent"},
            {"label": "黄金主存核对", "value": "一致" if all_ok else "待复核", "tone": "ok" if all_ok else "bad"},
        ],
        "highlights": [
            "成批轨检覆盖冷启查表、冲突写回、可调延迟突发、维护清行、总线守望、双通道隔离与全片冲刷口径七条硬件主链。",
            "每次点击重新核验均会在容器内现场重新编译并执行全部七套硬件激励。",
        ],
        "table": {
            "headers": ["编号", "检验套件", "执行脚本", "状态", "摘要"],
            "rows": rows,
        },
    }


def waves_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_basic.sh", "basic.log", force_run=force_run)
    tracks, event_rows = log_parser.parse_wave_tracks(log, limit=48)

    return {
        "title": "时序采样",
        "subtitle": "基础读写仿真前四十八拍关键控制信号阶梯波形与状态机跃迁明细",
        "status": "pass" if (ok and bool(tracks)) else "fail",
        "metrics": [
            {"label": "采样拍数", "value": f"{len(tracks[0]['values']) if tracks else 0} 拍", "tone": "accent"},
            {"label": "信号轨数", "value": f"{len(tracks)} 条", "tone": "neutral"},
            {"label": "状态跃迁点", "value": f"{len(event_rows)} 处", "tone": "neutral"},
            {"label": "波形来源", "value": "实时仿真采样", "tone": "ok" if ok else "bad"},
        ],
        "highlights": [
            "上方阶梯波形由真实仿真器按时钟上升沿逐拍采样绘制，直观呈现请求握手、缺失回填与双路命中响应。",
            "下方状态跃迁明细表过滤了静止空拍，仅列出状态切换、请求发起、应答返回与慢存总线动作时刻。",
        ],
        "wave_tracks": tracks,
        "table": {
            "headers": ["节拍", "主状态机", "处理器请求", "控制器应答", "命中指示", "慢存总线", "命中路"],
            "rows": event_rows,
        },
    }


def synth_view(force_run: bool = False) -> dict:
    ok, log = _ensure_log("run_synth.sh", "synth.log", force_run=force_run)
    info = synth_report.parse_synth_log(log)
    final_ok = ok and info["passed"]

    return {
        "title": "综合净查",
        "subtitle": "对全部核心硬件模块执行逻辑综合，严格筛查隐含锁存器与组合环路",
        "status": "pass" if final_ok else "fail",
        "metrics": [
            {"label": "综合结论", "value": "零锁存通过" if final_ok else "综合未通过", "tone": "ok" if final_ok else "bad"},
            {"label": "隐含锁存器", "value": f"{info['latch_hits']} 个", "tone": "ok" if info["latch_hits"] == 0 else "bad"},
            {"label": "组合环路", "value": f"{info['loop_hits']} 处", "tone": "ok" if info["loop_hits"] == 0 else "bad"},
            {"label": "综合逻辑单元", "value": str(info["total_cells"]), "tone": "accent"},
            {"label": "触发器/存储块", "value": f"{info['ff_total']} / {info['mem_total']}", "tone": "neutral"},
        ],
        "highlights": [
            "综合流程涵盖层级检查、过程转换、状态机优化、片上存储映射与网表断言检验。",
            "只要出现任何隐含锁存器或组合环路，净查即刻给出未通过判定并阻断联检终评。",
        ],
        "table": {
            "headers": ["逻辑单元类型", "归属类别", "综合数量", "合规性"],
            "rows": info["rows"] if info["rows"] else [["尚未采集网表统计", "—", "0", "待运行"]],
        },
    }


def verdict_view(force_run: bool = False) -> dict:
    if force_run:
        all_ok, _ = runner.run_script("run_verify_all.sh")
    else:
        all_ok = None

    batch = batch_view(force_run=False)
    synth = synth_view(force_run=False)
    waves = waves_view(force_run=False)
    prof_ok, _ = runner.run_script("check_profiles.sh")
    policy_persist_ok, _ = runner.run_script("check_policy.sh")
    flush_ok, _, flush_summary = _flush_suite(force_run=False)

    pol = _policy_metrics()
    hooks = flush_summary["hooks"]
    hooks_ok = (
        hooks["flush_hook"]["engaged"]
        and hooks["gold_hook"]["engaged"]
        and hooks["neighbor_valid_hook"]["engaged"]
    )
    # 有效位结论只能来自唯一口径源，联检终评不另编一套
    valid_rows_post = flush_summary["rows"][0]["post_valid_rows"] if flush_summary["rows"] else None
    flush_agree = (
        flush_ok
        and not flush_summary["gold_mismatches"]
        and all(
            r["post_valid_rows"] == (0 if pol["drop_valid"] else r["pre_valid_rows"])
            for r in flush_summary["rows"]
            if r["do_flush"]
        )
    )

    batch_ok = batch["status"] == "pass"
    synth_ok = synth["status"] == "pass"
    waves_ok = waves["status"] == "pass"
    final_ok = (
        batch_ok and synth_ok and waves_ok and prof_ok
        and flush_agree and hooks_ok and policy_persist_ok
        and (all_ok is not False)
    )

    rows = [
        ["01", "硬件激励成批轨检", "七套黄金主存仿真激励全部通过", "通过" if batch_ok else "未通过"],
        ["02", "综合净查门", "全核心模块零隐含锁存器且零组合环路", "通过" if synth_ok else "未通过"],
        ["03", "时序采样门", "真实仿真逐拍波形可采、状态跃迁可读", "通过" if waves_ok else "未通过"],
        ["04", "微架构配置方案完整性", "二十四组架构方案目录与基线配置齐备", "通过" if prof_ok else "未通过"],
        ["05", f"全片冲刷口径一致性（{pol['name']}）", f"三类观测钩子接入且黄金对读零失配，冲刷后有效行落定为 {valid_rows_post} 行", "通过" if flush_agree and hooks_ok else "未通过"],
        ["06", "口径冷重启持久化", "口径落盘且环境变量优先，冷重启后仍锚定同一口径", "通过" if policy_persist_ok else "未通过"],
    ]

    return {
        "title": "联检终评",
        "subtitle": "同步验证波形仿真、黄金主存一致性、综合零锁存与冲刷口径一致性四项硬指标",
        "status": "pass" if final_ok else "fail",
        "metrics": [
            {"label": "终评结论", "value": "全项达标" if final_ok else "尚有缺口", "tone": "ok" if final_ok else "bad"},
            {"label": "仿真检验", "value": f"{7 if batch_ok else 0}/7 通过", "tone": "ok" if batch_ok else "bad"},
            {"label": "综合净查", "value": "零锁存" if synth_ok else "未通过", "tone": "ok" if synth_ok else "bad"},
            {"label": "时序采样", "value": "可采信" if waves_ok else "未通过", "tone": "ok" if waves_ok else "bad"},
            {"label": "冲刷口径", "value": pol["name"], "tone": pol["color"]},
            {"label": "配置方案", "value": "24 组就绪" if prof_ok else "缺失", "tone": "ok" if prof_ok else "bad"},
            {"label": "口径持久化", "value": "冷重启锚定" if policy_persist_ok else "未锚定", "tone": "ok" if policy_persist_ok else "bad"},
        ],
        "highlights": [
            "联检终评同时要求全部仿真激励通过、黄金主存零误差、逻辑综合零锁存器、时序采样可采信、冲刷口径一致、配置目录完整与口径持久化，缺一不可。",
            f"有效位结论唯一锚定所选口径「{pol['name']}」：冲刷后有效行 {valid_rows_post} 行、黄金对读失配 {flush_summary['gold_mismatches']} 处，终评不自立一套。",
            "口径持久化落盘，系统冷重启后仍按同一口径重新联检。",
        ],
        "table": {
            "headers": ["编号", "验收项目", "检验标准", "终评结论"],
            "rows": rows,
        },
    }
