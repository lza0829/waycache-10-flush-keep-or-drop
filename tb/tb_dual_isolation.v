`timescale 1ns/1ps
`include "waycache_defs.vh"

// 双通道隔离并跑验证激励：通道甲与通道乙访问同组号不同数据时互不污染
module tb_dual_isolation;
    reg clk;
    reg rst_n;

    reg a_req_valid, b_req_valid;
    wire a_req_ready, b_req_ready;
    reg [1:0] a_req_op, b_req_op;
    reg [13:0] a_req_addr, b_req_addr;
    reg [31:0] a_req_wdata, b_req_wdata;
    reg [3:0]  a_req_wstrb, b_req_wstrb;
    wire a_rsp_valid, b_rsp_valid;
    wire [31:0] a_rsp_rdata, b_rsp_rdata;
    wire a_rsp_hit, b_rsp_hit, a_rsp_err, b_rsp_err;

    wire a_mem_req_valid, a_mem_req_write, b_mem_req_valid, b_mem_req_write;
    wire [13:0] a_mem_req_addr, b_mem_req_addr;
    wire [31:0] a_mem_req_wdata, b_mem_req_wdata;
    reg a_mem_req_ready, a_mem_rsp_valid, b_mem_req_ready, b_mem_rsp_valid;
    reg [31:0] a_mem_rsp_rdata, b_mem_rsp_rdata;
    wire [15:0] a_cnt_miss, a_cnt_wb, b_cnt_miss, b_cnt_wb;
    reg  a_flush_drop_valid, b_flush_drop_valid;
    wire a_flush_done, b_flush_done;
    wire [31:0] a_valid_table, a_dirty_table, b_valid_table, b_dirty_table;
    reg  [31:0] a_valid_before, b_valid_before;

    reg [31:0] mem_a [0:1023];
    reg [31:0] mem_b [0:1023];
    integer i;
    integer errors;

    dual_bank_guard dut (
        .clk             (clk),
        .rst_n           (rst_n),
        .a_req_valid     (a_req_valid),
        .a_req_ready     (a_req_ready),
        .a_req_op        (a_req_op),
        .a_req_addr      (a_req_addr),
        .a_req_wdata     (a_req_wdata),
        .a_req_wstrb     (a_req_wstrb),
        .a_rsp_valid     (a_rsp_valid),
        .a_rsp_rdata     (a_rsp_rdata),
        .a_rsp_hit       (a_rsp_hit),
        .a_rsp_err       (a_rsp_err),
        .a_mem_req_valid (a_mem_req_valid),
        .a_mem_req_write (a_mem_req_write),
        .a_mem_req_addr  (a_mem_req_addr),
        .a_mem_req_wdata (a_mem_req_wdata),
        .a_mem_req_ready (a_mem_req_ready),
        .a_mem_rsp_valid (a_mem_rsp_valid),
        .a_mem_rsp_rdata (a_mem_rsp_rdata),
        .a_mem_rsp_err   (1'b0),
        .a_cnt_miss      (a_cnt_miss),
        .a_cnt_wb        (a_cnt_wb),
        .b_req_valid     (b_req_valid),
        .b_req_ready     (b_req_ready),
        .b_req_op        (b_req_op),
        .b_req_addr      (b_req_addr),
        .b_req_wdata     (b_req_wdata),
        .b_req_wstrb     (b_req_wstrb),
        .b_rsp_valid     (b_rsp_valid),
        .b_rsp_rdata     (b_rsp_rdata),
        .b_rsp_hit       (b_rsp_hit),
        .b_rsp_err       (b_rsp_err),
        .b_mem_req_valid (b_mem_req_valid),
        .b_mem_req_write (b_mem_req_write),
        .b_mem_req_addr  (b_mem_req_addr),
        .b_mem_req_wdata (b_mem_req_wdata),
        .b_mem_req_ready (b_mem_req_ready),
        .b_mem_rsp_valid (b_mem_rsp_valid),
        .b_mem_rsp_rdata (b_mem_rsp_rdata),
        .b_mem_rsp_err   (1'b0),
        .b_cnt_miss      (b_cnt_miss),
        .b_cnt_wb        (b_cnt_wb),
        .a_flush_drop_valid (a_flush_drop_valid),
        .a_flush_done    (a_flush_done),
        .a_valid_table   (a_valid_table),
        .a_dirty_table   (a_dirty_table),
        .b_flush_drop_valid (b_flush_drop_valid),
        .b_flush_done    (b_flush_done),
        .b_valid_table   (b_valid_table),
        .b_dirty_table   (b_dirty_table)
    );

    initial clk = 1'b0;
    always #5 clk = ~clk;

    // 独立 1 拍响应慢存甲与乙
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a_mem_req_ready <= 1'b1;
            a_mem_rsp_valid <= 1'b0;
            a_mem_rsp_rdata <= 32'd0;
            b_mem_req_ready <= 1'b1;
            b_mem_rsp_valid <= 1'b0;
            b_mem_rsp_rdata <= 32'd0;
        end else begin
            a_mem_rsp_valid <= 1'b0;
            if (a_mem_req_valid && a_mem_req_ready) begin
                a_mem_rsp_valid <= 1'b1;
                if (a_mem_req_write) mem_a[a_mem_req_addr[9:0]] <= a_mem_req_wdata;
                else a_mem_rsp_rdata <= mem_a[a_mem_req_addr[9:0]];
            end
            b_mem_rsp_valid <= 1'b0;
            if (b_mem_req_valid && b_mem_req_ready) begin
                b_mem_rsp_valid <= 1'b1;
                if (b_mem_req_write) mem_b[b_mem_req_addr[9:0]] <= b_mem_req_wdata;
                else b_mem_rsp_rdata <= mem_b[b_mem_req_addr[9:0]];
            end
        end
    end

    task automatic run_a(input [1:0] op, input [13:0] addr, input [31:0] wdata);
        begin
            @(negedge clk); while (!a_req_ready) @(negedge clk);
            a_req_valid = 1'b1; a_req_op = op; a_req_addr = addr; a_req_wdata = wdata; a_req_wstrb = 4'b1111;
            @(negedge clk); a_req_valid = 1'b0;
            while (!a_rsp_valid) @(posedge clk);
            $display("BANK_A op=%0d addr=0x%04x hit=%0d rdata=0x%08x", op, addr, a_rsp_hit, a_rsp_rdata);
        end
    endtask

    task automatic run_b(input [1:0] op, input [13:0] addr, input [31:0] wdata);
        begin
            @(negedge clk); while (!b_req_ready) @(negedge clk);
            b_req_valid = 1'b1; b_req_op = op; b_req_addr = addr; b_req_wdata = wdata; b_req_wstrb = 4'b1111;
            @(negedge clk); b_req_valid = 1'b0;
            while (!b_rsp_valid) @(posedge clk);
            $display("BANK_B op=%0d addr=0x%04x hit=%0d rdata=0x%08x", op, addr, b_rsp_hit, b_rsp_rdata);
        end
    endtask

    // 双线程并行核验：甲线程反复读甲表，乙线程反复读乙表，每拍同时采样并各记各账
    // 甲表期望 a_exp，乙表期望 b_exp；任一线程读到对方位图或期望外位图即判串账
    task automatic parallel_table_watch(input [31:0] a_exp, input [31:0] b_exp, input integer rounds);
        integer k;
        begin
            fork
                begin : watcher_a
                    for (k = 0; k < rounds; k = k + 1) begin
                        @(posedge clk);
                        #1;
                        if (a_valid_table !== a_exp) begin
                            $display("FAIL_A_TABLE round=%0d got=0x%08x exp=0x%08x", k, a_valid_table, a_exp);
                            errors = errors + 1;
                        end
                        if (a_valid_table === b_exp && a_exp !== b_exp) begin
                            $display("FAIL_A_LEAK round=%0d a_table=0x%08x equals b_exp", k, a_valid_table);
                            errors = errors + 1;
                        end
                    end
                end
                begin : watcher_b
                    for (k = 0; k < rounds; k = k + 1) begin
                        @(posedge clk);
                        #1;
                        if (b_valid_table !== b_exp) begin
                            $display("FAIL_B_TABLE round=%0d got=0x%08x exp=0x%08x", k, b_valid_table, b_exp);
                            errors = errors + 1;
                        end
                        if (b_valid_table === a_exp && a_exp !== b_exp) begin
                            $display("FAIL_B_LEAK round=%0d b_table=0x%08x equals a_exp", k, b_valid_table);
                            errors = errors + 1;
                        end
                    end
                end
            join
            $display("DUAL_TABLE a_valid=0x%08x a_dirty=0x%08x b_valid=0x%08x b_dirty=0x%08x rounds=%0d",
                     a_valid_table, a_dirty_table, b_valid_table, b_dirty_table, rounds);
        end
    endtask

    initial begin
        errors = 0;
        a_req_valid = 1'b0; b_req_valid = 1'b0;
        a_req_op = 2'd0; b_req_op = 2'd0;
        a_req_addr = 14'd0; b_req_addr = 14'd0;
        a_req_wdata = 32'd0; b_req_wdata = 32'd0;
        a_req_wstrb = 4'b1111; b_req_wstrb = 4'b1111;
        a_flush_drop_valid = 1'b0; b_flush_drop_valid = 1'b0;
        a_valid_before = 32'd0; b_valid_before = 32'd0;
        for (i = 0; i < 1024; i = i + 1) begin
            mem_a[i] = 32'hAA00_0000 | i;
            mem_b[i] = 32'hBB00_0000 | i;
        end

        rst_n = 1'b0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;
        repeat (2) @(posedge clk);

        // 甲乙同时访问相同字地址 0x0010（组 4），写入截然不同的数据
        run_a(`WC_OP_WRITE, 14'h0010, 32'hA1A1_0010);
        run_b(`WC_OP_WRITE, 14'h0010, 32'hB2B2_0010);

        // 甲触发组 4 三路冲突替换写回，不应影响乙的命中与数据
        run_a(`WC_OP_WRITE, 14'h0050, 32'hA1A1_0050);
        run_a(`WC_OP_WRITE, 14'h0090, 32'hA1A1_0090);

        run_b(`WC_OP_READ,  14'h0010, 32'd0);
        if (!b_rsp_hit || b_rsp_rdata !== 32'hB2B2_0010 || b_cnt_wb !== 16'd0) errors = errors + 1;

        run_a(`WC_OP_READ,  14'h0010, 32'd0);
        if (a_rsp_rdata !== 32'hA1A1_0010 || a_cnt_wb < 16'd1) errors = errors + 1;

        // 冲刷隔离：甲乙各持一份驻留，仅甲下达全片冲刷（全灭口径），乙表不得被串改
        run_b(`WC_OP_WRITE, 14'h0020, 32'hB2B2_0020);
        run_a(`WC_OP_WRITE, 14'h0024, 32'hA1A1_0024);
        a_flush_drop_valid = 1'b1;
        b_flush_drop_valid = 1'b0;
        @(negedge clk);
        // 冲刷前采样两表：甲乙各自的私有位图均非空
        a_valid_before = a_valid_table;
        b_valid_before = b_valid_table;
        $display("PRE_FLUSH a_valid=0x%08x b_valid=0x%08x", a_valid_before, b_valid_before);
        if (a_valid_before === 32'h0000_0000 || b_valid_before === 32'h0000_0000) begin
            $display("FAIL_PRE_EMPTY a=0x%08x b=0x%08x", a_valid_before, b_valid_before);
            errors = errors + 1;
        end
        run_a(`WC_OP_FLUSH_ALL, 14'd0, 32'd0);
        if (!a_flush_done) begin
            $display("FAIL_A_DONE a_flush_done=%0d", a_flush_done);
            errors = errors + 1;
        end
        // 甲已全灭、乙保持原样：两表必须各记各账，不得互相串改
        $display("POST_FLUSH a_valid=0x%08x a_dirty=0x%08x b_valid=0x%08x b_dirty=0x%08x",
                 a_valid_table, a_dirty_table, b_valid_table, b_dirty_table);
        if (a_valid_table !== 32'h0000_0000) begin
            $display("FAIL_A_DROP a_valid=0x%08x expect=0x00000000", a_valid_table);
            errors = errors + 1;
        end
        if (b_valid_table !== b_valid_before) begin
            $display("FAIL_B_CHANGED b_valid=0x%08x expect=0x%08x", b_valid_table, b_valid_before);
            errors = errors + 1;
        end
        // 双线程并行反复核验：甲表恒零、乙表恒为其私有位图
        parallel_table_watch(32'h0000_0000, b_valid_before, 16);

        // 乙核仍可直接命中冲刷前驻留地址，甲核必须重走缺失
        run_b(`WC_OP_READ, 14'h0020, 32'd0);
        if (!b_rsp_hit || b_rsp_rdata !== 32'hB2B2_0020) errors = errors + 1;
        run_a(`WC_OP_READ, 14'h0024, 32'd0);
        if (a_rsp_hit || a_rsp_rdata !== 32'hA1A1_0024) errors = errors + 1;

        $display("SUMMARY a_miss=%0d a_wb=%0d b_miss=%0d b_wb=%0d errors=%0d",
                 a_cnt_miss, a_cnt_wb, b_cnt_miss, b_cnt_wb, errors);
        if (errors == 0) begin
            $display("SIM_PASS dual_isolation");
        end else begin
            $display("SIM_FAIL dual_isolation errors=%0d", errors);
            $fatal(1);
        end
        $finish;
    end
endmodule
