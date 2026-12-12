`include "waycache_defs.vh"

// 双路标记与状态存储阵列：维护 16 组 x 2 路的标记、有效位与脏位
module tag_array (
    input  wire                  clk,
    input  wire                  rst_n,
    input  wire [`WC_IDX_W-1:0]  rd_set_idx,
    output wire [`WC_TAG_W-1:0]  way0_tag,
    output wire                  way0_valid,
    output wire                  way0_dirty,
    output wire [`WC_TAG_W-1:0]  way1_tag,
    output wire                  way1_valid,
    output wire                  way1_dirty,

    input  wire                  wr_en,
    input  wire [`WC_IDX_W-1:0]  wr_set_idx,
    input  wire                  wr_way_sel,
    input  wire [`WC_TAG_W-1:0]  wr_tag,
    input  wire                  wr_valid,
    input  wire                  wr_dirty,

    input  wire                  dirty_set_en,
    input  wire [`WC_IDX_W-1:0]  dirty_set_idx,
    input  wire                  dirty_way_sel,
    input  wire                  dirty_val,

    input  wire                  inv_line_en,
    input  wire [`WC_IDX_W-1:0]  inv_set_idx,
    input  wire                  inv_way_sel,

    // 全片冲刷口径钩：冲刷落定后按“清空有效位”口径一次性打灭全部 32 行有效位与脏位
    input  wire                  flush_inval_all,

    // 有效位/脏位私有表旁听输出：供双核隔墙页逐组逐路读取核验，各表各记各账
    output wire [`WC_NUM_SETS-1:0] valid_w0_vec,
    output wire [`WC_NUM_SETS-1:0] valid_w1_vec,
    output wire [`WC_NUM_SETS-1:0] dirty_w0_vec,
    output wire [`WC_NUM_SETS-1:0] dirty_w1_vec,
    output wire [`WC_NUM_SETS*`WC_TAG_W-1:0] tag_w0_vec,
    output wire [`WC_NUM_SETS*`WC_TAG_W-1:0] tag_w1_vec
);
    reg [`WC_TAG_W-1:0] tag_w0 [0:`WC_NUM_SETS-1];
    reg [`WC_TAG_W-1:0] tag_w1 [0:`WC_NUM_SETS-1];
    reg [`WC_NUM_SETS-1:0] valid_w0;
    reg [`WC_NUM_SETS-1:0] valid_w1;
    reg [`WC_NUM_SETS-1:0] dirty_w0;
    reg [`WC_NUM_SETS-1:0] dirty_w1;

    assign way0_tag   = tag_w0[rd_set_idx];
    assign way0_valid = valid_w0[rd_set_idx];
    assign way0_dirty = dirty_w0[rd_set_idx];
    assign way1_tag   = tag_w1[rd_set_idx];
    assign way1_valid = valid_w1[rd_set_idx];
    assign way1_dirty = dirty_w1[rd_set_idx];

    assign valid_w0_vec = valid_w0;
    assign valid_w1_vec = valid_w1;
    assign dirty_w0_vec = dirty_w0;
    assign dirty_w1_vec = dirty_w1;

    genvar g;
    generate
        for (g = 0; g < `WC_NUM_SETS; g = g + 1) begin : gen_tag_set
            always @(posedge clk or negedge rst_n) begin
                if (!rst_n) begin
                    tag_w0[g] <= {`WC_TAG_W{1'b0}};
                    tag_w1[g] <= {`WC_TAG_W{1'b0}};
                end else if (wr_en && (wr_set_idx == g[`WC_IDX_W-1:0])) begin
                    if (!wr_way_sel) tag_w0[g] <= wr_tag;
                    else             tag_w1[g] <= wr_tag;
                end
            end
            assign tag_w0_vec[g*`WC_TAG_W +: `WC_TAG_W] = tag_w0[g];
            assign tag_w1_vec[g*`WC_TAG_W +: `WC_TAG_W] = tag_w1[g];
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_w0 <= {`WC_NUM_SETS{1'b0}};
            valid_w1 <= {`WC_NUM_SETS{1'b0}};
            dirty_w0 <= {`WC_NUM_SETS{1'b0}};
            dirty_w1 <= {`WC_NUM_SETS{1'b0}};
        end else if (flush_inval_all) begin
            valid_w0 <= {`WC_NUM_SETS{1'b0}};
            valid_w1 <= {`WC_NUM_SETS{1'b0}};
            dirty_w0 <= {`WC_NUM_SETS{1'b0}};
            dirty_w1 <= {`WC_NUM_SETS{1'b0}};
        end else begin
            if (wr_en) begin
                if (!wr_way_sel) begin
                    valid_w0[wr_set_idx] <= wr_valid;
                    dirty_w0[wr_set_idx] <= wr_dirty;
                end else begin
                    valid_w1[wr_set_idx] <= wr_valid;
                    dirty_w1[wr_set_idx] <= wr_dirty;
                end
            end else if (dirty_set_en) begin
                if (!dirty_way_sel) begin
                    dirty_w0[dirty_set_idx] <= dirty_val;
                end else begin
                    dirty_w1[dirty_set_idx] <= dirty_val;
                end
            end else if (inv_line_en) begin
                if (!inv_way_sel) begin
                    valid_w0[inv_set_idx] <= 1'b0;
                    dirty_w0[inv_set_idx] <= 1'b0;
                end else begin
                    valid_w1[inv_set_idx] <= 1'b0;
                    dirty_w1[inv_set_idx] <= 1'b0;
                end
            end
        end
    end
endmodule
