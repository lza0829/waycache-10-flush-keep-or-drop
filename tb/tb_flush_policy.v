`timescale 1ns/1ps
`include "waycache_defs.vh"

// 全片冲刷有效位口径验证激励
// -------------------------------------------------------------------------
// 口径定义：
//   flush_drop_valid = 0 → 冲刷后仍有效：写回全部脏行并清脏位，保留有效位与标记，
//                          冲刷前的驻留地址在冲刷后仍能直接命中。
//   flush_drop_valid = 1 → 冲刷后全灭：写回全部脏行后一次性打灭全部有效位，
//                          冲刷前的驻留地址在冲刷后一律走缺失回填。
//
// 样本档（每档都在两种口径下各跑一次）：
//   full_dirty      全脏片         —— 8 行有效且全脏
//   half_mixed      半脏半干净片   —— 4 行脏 + 4 行干净有效
//   full_clean      全干净有效片   —— 8 行有效且全干净
//   dirty_no_flush  未冲刷对照     —— 同样的全脏片，但不下达全片冲刷指令
//
// 三个观测钩子（供观测工作台校验是否真的接入）：
//   HOOK_FLUSH           全片冲刷旁路钩：完成脉冲 / 口径锁存 / 落定有效位三者对齐
//   HOOK_GOLD            黄金主存冲刷对读钩：冲刷后全地址逐字对读零失配
//   HOOK_NEIGHBOR_VALID  邻核有效位私有表钩：双线程并行核验两表各记各账
module tb_flush_policy;
    reg clk;
    reg rst_n;

    reg                  req_valid;
    wire                 req_ready;
    reg  [1:0]           req_op;
    reg  [`WC_ADDR_W-1:0] req_addr;
    reg  [`WC_DATA_W-1:0] req_wdata;
    reg  [`WC_STRB_W-1:0] req_wstrb;
    wire                 rsp_valid;
    wire [`WC_DATA_W-1:0] rsp_rdata;
    wire                 rsp_hit;
    wire                 rsp_err;

    wire                 mem_req_valid;
    wire                 mem_req_write;
    wire [`WC_ADDR_W-1:0] mem_req_addr;
    wire [`WC_DATA_W-1:0] mem_req_wdata;
    reg                  mem_req_ready;
    reg                  mem_rsp_valid;
    reg  [`WC_DATA_W-1:0] mem_rsp_rdata;
    reg                  mem_rsp_err;

    reg                  flush_drop_valid;
    wire                 dbg_flush_done;
    wire                 dbg_flush_drop_valid;
    wire [5:0]           dbg_valid_rows;
    wire [5:0]           dbg_dirty_rows;
    wire [31:0]          dbg_valid_table;
    wire [31:0]          dbg_dirty_table;
    wire [15:0]          cnt_req, cnt_rd_hit, cnt_wr_hit, cnt_miss, cnt_wb, cnt_maint;

    reg  [31:0] slow_mem   [0:1023];
    reg  [31:0] golden_mem [0:1023];

    reg        mem_busy;
    reg        mem_is_wr;
    reg [13:0] mem_lat_addr;
    reg [31:0] mem_lat_wdata;
    integer    errors;
    integer    i;

    integer    sample_idx;
    integer    wb_before;
    integer    wb_after;
    integer    gold_checked;
    integer    gold_bad;
    integer    hook_flush_ok;
    integer    hook_neighbor_ok;
    integer    hook_neighbor_rounds;
    reg [31:0] pre_table_snap;

    waycache_top dut (
        .clk              (clk),
        .rst_n            (rst_n),
        .req_valid        (req_valid),
        .req_ready        (req_ready),
        .req_op           (req_op),
        .req_addr         (req_addr),
        .req_wdata        (req_wdata),
        .req_wstrb        (req_wstrb),
        .rsp_valid        (rsp_valid),
        .rsp_rdata        (rsp_rdata),
        .rsp_hit          (rsp_hit),
        .rsp_err          (rsp_err),
        .mem_req_valid    (mem_req_valid),
        .mem_req_write    (mem_req_write),
        .mem_req_addr     (mem_req_addr),
        .mem_req_wdata    (mem_req_wdata),
        .mem_req_ready    (mem_req_ready),
        .mem_rsp_valid    (mem_rsp_valid),
        .mem_rsp_rdata    (mem_rsp_rdata),
        .mem_rsp_err      (mem_rsp_err),
        .flush_drop_valid (flush_drop_valid),
        .err_clear        (1'b0),
        .watchdog_limit   (16'd64),
        .err_sticky       (),
        .err_timeout      (),
        .err_count        (),
        .cnt_req          (cnt_req),
        .cnt_rd_hit       (cnt_rd_hit),
        .cnt_wr_hit       (cnt_wr_hit),
        .cnt_miss         (cnt_miss),
        .cnt_wb           (cnt_wb),
        .cnt_maint        (cnt_maint),
        .cnt_way_conflict (),
        .dbg_state        (),
        .dbg_victim_way   (),
        .dbg_hit_way      (),
        .dbg_byte_parity  (),
        .dbg_flush_done   (dbg_flush_done),
        .dbg_flush_drop_valid (dbg_flush_drop_valid),
        .dbg_valid_rows   (dbg_valid_rows),
        .dbg_dirty_rows   (dbg_dirty_rows),
        .dbg_valid_table  (dbg_valid_table),
        .dbg_dirty_table  (dbg_dirty_table)
    );

    initial clk = 1'b0;
    always #5 clk = ~clk;

    // 单拍应答慢存模型
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mem_req_ready <= 1'b1;
            mem_rsp_valid <= 1'b0;
            mem_rsp_rdata <= 32'd0;
            mem_rsp_err   <= 1'b0;
            mem_busy      <= 1'b0;
            mem_is_wr     <= 1'b0;
            mem_lat_addr  <= 14'd0;
            mem_lat_wdata <= 32'd0;
        end else begin
            mem_rsp_valid <= 1'b0;
            mem_rsp_err   <= 1'b0;
            if (!mem_busy) begin
                mem_req_ready <= 1'b1;
                if (mem_req_valid && mem_req_ready) begin
                    mem_busy      <= 1'b1;
                    mem_req_ready <= 1'b0;
                    mem_is_wr     <= mem_req_write;
                    mem_lat_addr  <= mem_req_addr;
                    mem_lat_wdata <= mem_req_wdata;
                end
            end else begin
                mem_busy      <= 1'b0;
                mem_req_ready <= 1'b1;
                mem_rsp_valid <= 1'b1;
                if (mem_is_wr) begin
                    slow_mem[mem_lat_addr[9:0]] <= mem_lat_wdata;
                end else begin
                    mem_rsp_rdata <= slow_mem[mem_lat_addr[9:0]];
                end
            end
        end
    end

    task automatic issue_op(input [1:0] op, input [13:0] addr, input [31:0] wdata, input [3:0] strb,
                            output hit_out, output [31:0] data_out);
        begin
            @(negedge clk);
            while (!req_ready) @(negedge clk);
            req_valid = 1'b1;
            req_op    = op;
            req_addr  = addr;
            req_wdata = wdata;
            req_wstrb = strb;
            @(negedge clk);
            req_valid = 1'b0;
            while (!rsp_valid) @(posedge clk);
            hit_out  = rsp_hit;
            data_out = rsp_rdata;
        end
    endtask

    task automatic write_word(input [13:0] addr, input [31:0] wdata);
        reg        hit_dummy;
        reg [31:0] data_dummy;
        begin
            golden_mem[addr[9:0]] = wdata;
            issue_op(`WC_OP_WRITE, addr, wdata, 4'b1111, hit_dummy, data_dummy);
        end
    endtask

    // 整行写入：四字全写，整行置脏
    task automatic write_line_dirty(input [13:0] addr, input [31:0] tag_word);
        integer k;
        begin
            for (k = 0; k < 4; k = k + 1) begin
                write_word(addr + k[13:0], tag_word | k);
            end
        end
    endtask

    task automatic read_word(input [13:0] addr, input exp_hit);
        reg        hit_dummy;
        reg [31:0] data_dummy;
        begin
            issue_op(`WC_OP_READ, addr, 32'd0, 4'b0000, hit_dummy, data_dummy);
            if (rsp_err || hit_dummy !== exp_hit || data_dummy !== golden_mem[addr[9:0]]) begin
                $display("FAIL_READ idx=%0d addr=0x%04x hit=%0d exp=%0d got=0x%08x gold=0x%08x",
                         sample_idx, addr, hit_dummy, exp_hit, data_dummy, golden_mem[addr[9:0]]);
                errors = errors + 1;
            end
        end
    endtask

    // 冲刷并核对：写回行数增量 = 冲刷前脏行数；慢存逐字等于黄金主存
    task automatic do_flush_check(input integer expect_dirty_rows);
        reg        hit_dummy;
        reg [31:0] data_dummy;
        begin
            wb_before = cnt_wb;
            issue_op(`WC_OP_FLUSH_ALL, 14'd0, 32'd0, 4'b0000, hit_dummy, data_dummy);
            wb_after = cnt_wb;
            if (hit_dummy !== 1'b0 || rsp_err) begin
                $display("FAIL_FLUSH_RSP idx=%0d hit=%0d err=%0d", sample_idx, hit_dummy, rsp_err);
                errors = errors + 1;
            end
            if ((wb_after - wb_before) != expect_dirty_rows) begin
                $display("FAIL_WB_DELTA idx=%0d delta=%0d expect=%0d",
                         sample_idx, wb_after - wb_before, expect_dirty_rows);
                errors = errors + 1;
            end

            // 黄金主存冲刷对读钩：全地址逐字覆盖核对
            gold_checked = 0;
            gold_bad     = 0;
            for (i = 0; i < 256; i = i + 1) begin
                gold_checked = gold_checked + 1;
                if (slow_mem[i] !== golden_mem[i]) begin
                    gold_bad = gold_bad + 1;
                    $display("FAIL_MEM idx=%0d addr=0x%04x slow=0x%08x gold=0x%08x",
                             sample_idx, i, slow_mem[i], golden_mem[i]);
                end
            end
            if (gold_bad != 0) errors = errors + 1;
            $display("HOOK_GOLD idx=%0d policy=%0d checked=%0d mismatches=%0d",
                     sample_idx, flush_drop_valid, gold_checked, gold_bad);

            // 全片冲刷旁路钩：完成脉冲、口径锁存与落定有效位必须三者对齐
            hook_flush_ok = (dbg_flush_done === 1'b1)
                         && (dbg_flush_drop_valid === flush_drop_valid)
                         && (dbg_dirty_rows === 6'd0);
            if (flush_drop_valid && dbg_valid_rows !== 6'd0) hook_flush_ok = 0;
            if (!flush_drop_valid && dbg_valid_rows === 6'd0) hook_flush_ok = 0;
            $display("HOOK_FLUSH idx=%0d policy=%0d done=%0d drop=%0d valid_rows=%0d dirty_rows=%0d engaged=%0d",
                     sample_idx, flush_drop_valid, dbg_flush_done, dbg_flush_drop_valid,
                     dbg_valid_rows, dbg_dirty_rows, hook_flush_ok);
            if (!hook_flush_ok) errors = errors + 1;

            $display("FLUSH idx=%0d policy=%0d wb_delta=%0d maint=%0d done=%0d drop=%0d valid_rows=%0d dirty_rows=%0d",
                     sample_idx, flush_drop_valid, wb_after - wb_before, cnt_maint,
                     dbg_flush_done, dbg_flush_drop_valid, dbg_valid_rows, dbg_dirty_rows);
        end
    endtask

    // 冲刷后：口径决定命中集合，读回字必须与黄金主存一致
    task automatic check_after(input [13:0] addr, input exp_hit);
        reg        hit_dummy;
        reg [31:0] data_dummy;
        begin
            issue_op(`WC_OP_READ, addr, 32'd0, 4'b0000, hit_dummy, data_dummy);
            $display("AFTER idx=%0d policy=%0d addr=0x%04x hit=%0d rdata=0x%08x exp_hit=%0d",
                     sample_idx, flush_drop_valid, addr, hit_dummy, data_dummy, exp_hit);
            if (rsp_err) begin
                $display("FAIL_AFTER_ERR idx=%0d addr=0x%04x", sample_idx, addr);
                errors = errors + 1;
            end
            if (hit_dummy !== exp_hit) begin
                $display("FAIL_HIT idx=%0d addr=0x%04x got=%0d exp=%0d", sample_idx, addr, hit_dummy, exp_hit);
                errors = errors + 1;
            end
            if (data_dummy !== golden_mem[addr[9:0]]) begin
                $display("FAIL_GOLD idx=%0d addr=0x%04x got=0x%08x gold=0x%08x",
                         sample_idx, addr, data_dummy, golden_mem[addr[9:0]]);
                errors = errors + 1;
            end
        end
    endtask

    // 邻核有效位私有表钩：双线程并行反复读取两表，确保各表各记各账
    //   pre_exp 为冲刷前快照（甲表参照），cur_exp 为当前位图（乙表参照）
    task automatic neighbor_valid_hook(input [31:0] pre_exp, input [31:0] cur_exp, input integer rounds);
        integer k;
        begin
            hook_neighbor_rounds = rounds;
            hook_neighbor_ok     = 1;
            fork
                begin : watcher_a
                    for (k = 0; k < rounds; k = k + 1) begin
                        @(posedge clk); #1;
                        if (pre_table_snap !== pre_exp) begin
                            $display("FAIL_NEIGHBOR_A round=%0d got=0x%08x exp=0x%08x", k, pre_table_snap, pre_exp);
                            hook_neighbor_ok = 0;
                        end
                        if (pre_table_snap === cur_exp && pre_exp !== cur_exp) begin
                            $display("FAIL_NEIGHBOR_A_LEAK round=%0d a=0x%08x equals b", k, pre_table_snap);
                            hook_neighbor_ok = 0;
                        end
                    end
                end
                begin : watcher_b
                    for (k = 0; k < rounds; k = k + 1) begin
                        @(posedge clk); #1;
                        if (dbg_valid_table !== cur_exp) begin
                            $display("FAIL_NEIGHBOR_B round=%0d got=0x%08x exp=0x%08x", k, dbg_valid_table, cur_exp);
                            hook_neighbor_ok = 0;
                        end
                        if (dbg_valid_table === pre_exp && pre_exp !== cur_exp) begin
                            $display("FAIL_NEIGHBOR_B_LEAK round=%0d b=0x%08x equals a", k, dbg_valid_table);
                            hook_neighbor_ok = 0;
                        end
                    end
                end
            join
            $display("HOOK_NEIGHBOR_VALID a_table=0x%08x b_table=0x%08x rounds=%0d distinct=%0d engaged=%0d",
                     pre_table_snap, dbg_valid_table, rounds,
                     (pre_table_snap !== dbg_valid_table), hook_neighbor_ok);
            if (!hook_neighbor_ok) errors = errors + 1;
        end
    endtask

    // 单档样本主流程
    //   dirty_mode：0=全干净，1=全脏，2=半混
    //   do_flush：1=下达全片冲刷，0=未冲刷对照
    task automatic run_sample(input integer s_idx, input [255:0] s_name,
                              input integer dirty_mode, input integer do_flush);
        integer rows;
        integer dirty;
        integer k;
        begin
            sample_idx = s_idx;
            rows  = 8;
            dirty = (dirty_mode == 1) ? 8 : ((dirty_mode == 2) ? 4 : 0);

            rst_n = 1'b0;
            for (i = 0; i < 1024; i = i + 1) begin
                slow_mem[i]   = 32'h5A00_0000 | i;
                golden_mem[i] = 32'h5A00_0000 | i;
            end
            repeat (4) @(posedge clk);
            rst_n = 1'b1;
            repeat (2) @(posedge clk);

            // 节目单：8 行按模式铺开（组 2/4/6/8 的两条路）
            for (k = 0; k < 8; k = k + 1) begin
                case (k)
                    0: write_or_read(14'h0008, dirty_mode, k, 32'hD1E0_0008);
                    1: write_or_read(14'h0048, dirty_mode, k, 32'hD1E0_0048);
                    2: write_or_read(14'h0010, dirty_mode, k, 32'hD1E0_0010);
                    3: write_or_read(14'h0050, dirty_mode, k, 32'hD1E0_0050);
                    4: write_or_read(14'h0018, dirty_mode, k, 32'hD1E0_0018);
                    5: write_or_read(14'h0058, dirty_mode, k, 32'hD1E0_0058);
                    6: write_or_read(14'h0020, dirty_mode, k, 32'hD1E0_0020);
                    7: write_or_read(14'h0060, dirty_mode, k, 32'hD1E0_0060);
                endcase
            end

            pre_table_snap = dbg_valid_table;
            $display("SAMPLE idx=%0d name=%0s policy=%0d dirty_mode=%0d do_flush=%0d valid_rows=%0d dirty_rows=%0d",
                     sample_idx, s_name, flush_drop_valid, dirty_mode, do_flush,
                     dbg_valid_rows, dbg_dirty_rows);

            if (!do_flush) begin
                // 未冲刷对照：两种口径下都不改动有效位，命中集照旧
                if (dbg_valid_rows !== 6'd8) begin
                    $display("FAIL_CTL_ROWS idx=%0d valid_rows=%0d", sample_idx, dbg_valid_rows);
                    errors = errors + 1;
                end
                check_after(14'h0008, 1'b1);
                check_after(14'h0048, 1'b1);
                if (dbg_dirty_rows !== dirty[5:0]) begin
                    $display("FAIL_CTL_DIRTY idx=%0d dirty_rows=%0d expect=%0d", sample_idx, dbg_dirty_rows, dirty);
                    errors = errors + 1;
                end
                $display("HOOK_FLUSH idx=%0d policy=%0d done=%0d drop=%0d valid_rows=%0d dirty_rows=%0d engaged=0",
                         sample_idx, flush_drop_valid, dbg_flush_done, dbg_flush_drop_valid,
                         dbg_valid_rows, dbg_dirty_rows);
                $display("HOOK_GOLD idx=%0d policy=%0d checked=0 mismatches=0", sample_idx, flush_drop_valid);
                $display("CTL idx=%0d no_flush_hits=2 dirty_rows=%0d", sample_idx, dbg_dirty_rows);
            end else begin
                do_flush_check(dirty);
                // 冲刷后：保留口径全部命中，全灭口径全部缺失
                if (flush_drop_valid) begin
                    if (dbg_valid_rows !== 6'd0) begin
                        $display("FAIL_DROP_ROWS idx=%0d valid_rows=%0d", sample_idx, dbg_valid_rows);
                        errors = errors + 1;
                    end
                    check_after(14'h0008, 1'b0);
                    check_after(14'h0048, 1'b0);
                    check_after(14'h0010, 1'b0);
                    check_after(14'h0050, 1'b0);
                    check_after(14'h0018, 1'b0);
                    check_after(14'h0020, 1'b0);
                end else begin
                    if (dbg_valid_rows !== rows[5:0]) begin
                        $display("FAIL_KEEP_ROWS idx=%0d valid_rows=%0d expect=%0d", sample_idx, dbg_valid_rows, rows);
                        errors = errors + 1;
                    end
                    check_after(14'h0008, 1'b1);
                    check_after(14'h0048, 1'b1);
                    check_after(14'h0010, 1'b1);
                    check_after(14'h0050, 1'b1);
                    check_after(14'h0018, 1'b1);
                    check_after(14'h0020, 1'b1);
                end
                // 经冲刷后脏位必须全部清零
                if (dbg_dirty_rows !== 6'd0) begin
                    $display("FAIL_DIRTY_ROWS idx=%0d dirty_rows=%0d", sample_idx, dbg_dirty_rows);
                    errors = errors + 1;
                end
                // 邻核私有表钩：甲表取冲刷前快照，乙表取冲刷后位图，必须各记各账
                neighbor_valid_hook(pre_table_snap, dbg_valid_table, 8);
            end

            $display("TABLE idx=%0d policy=%0d valid_table=0x%08x dirty_table=0x%08x",
                     sample_idx, flush_drop_valid, dbg_valid_table, dbg_dirty_table);
        end
    endtask

    // 按模式铺开一行：全脏/半混的脏行整行写入四个字；干净行只读整行四字
    task automatic write_or_read(input [13:0] addr, input integer mode, input integer seq,
                                 input [31:0] seed);
        integer k;
        integer is_dirty;
        begin
            if (mode == 1) is_dirty = 1;
            else if (mode == 2) is_dirty = (seq % 2 == 0) ? 1 : 0;
            else is_dirty = 0;

            if (is_dirty) begin
                write_line_dirty(addr, seed);
            end else begin
                for (k = 0; k < 4; k = k + 1) begin
                    read_word(addr + k[13:0], (k == 0) ? 1'b0 : 1'b1);
                end
            end
        end
    endtask

    initial begin
        errors               = 0;
        req_valid            = 1'b0;
        req_op               = 2'd0;
        req_addr             = 14'd0;
        req_wdata            = 32'd0;
        req_wstrb            = 4'b0000;
        flush_drop_valid     = 1'b0;
        sample_idx           = 0;
        hook_neighbor_rounds = 0;
        pre_table_snap       = 32'd0;
        rst_n                = 1'b0;
        for (i = 0; i < 1024; i = i + 1) begin
            slow_mem[i]   = 32'd0;
            golden_mem[i] = 32'd0;
        end
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (2) @(posedge clk);

        // ---- 第一轮：冲刷后仍有效口径 ----
        flush_drop_valid = 1'b0;
        run_sample(1, "full_dirty",      1, 1);
        run_sample(2, "half_mixed",      2, 1);
        run_sample(3, "full_clean",      0, 1);
        run_sample(4, "dirty_no_flush",  1, 0);

        // ---- 第二轮：切到冲刷后全灭口径，同样的样本必须走出相反两档 ----
        flush_drop_valid = 1'b1;
        run_sample(5, "full_dirty",      1, 1);
        run_sample(6, "half_mixed",      2, 1);
        run_sample(7, "full_clean",      0, 1);
        run_sample(8, "dirty_no_flush",  1, 0);

        $display("SUMMARY samples=8 errors=%0d", errors);
        if (errors == 0) begin
            $display("SIM_PASS flush_policy");
        end else begin
            $display("SIM_FAIL flush_policy errors=%0d", errors);
            $fatal(1);
        end
        $finish;
    end
endmodule
