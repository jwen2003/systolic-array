`timescale 1ns/1ps

// Experimental two-task DMA integration with the existing Device and Core.
module systolic_axi_dma_top #(
    parameter int unsigned FIFO_DEPTH = 4
) (
    input logic clk, rst_n,
    input logic submit_valid,
    output logic submit_ready,
    input logic [31:0] a_base, b_base, c_base,
    output logic busy, done, error,
    output logic [31:0] mem_araddr,
    output logic [7:0] mem_arlen,
    output logic [2:0] mem_arsize,
    output logic [1:0] mem_arburst,
    output logic mem_arvalid,
    input logic mem_arready,
    input logic [31:0] mem_rdata,
    input logic [1:0] mem_rresp,
    input logic mem_rlast, mem_rvalid,
    output logic mem_rready,
    output logic [31:0] mem_awaddr,
    output logic [7:0] mem_awlen,
    output logic [2:0] mem_awsize,
    output logic [1:0] mem_awburst,
    output logic mem_awvalid,
    input logic mem_awready,
    output logic [31:0] mem_wdata,
    output logic [3:0] mem_wstrb,
    output logic mem_wlast, mem_wvalid,
    input logic mem_wready,
    input logic [1:0] mem_bresp,
    input logic mem_bvalid,
    output logic mem_bready
);
    logic [31:0] lite_awaddr, lite_wdata, lite_araddr, lite_rdata, in_awaddr, in_wdata, c_araddr, c_rdata;
    logic [3:0] lite_wstrb, in_wstrb;
    logic [1:0] lite_bresp, lite_rresp, in_awburst, in_bresp, c_arburst, c_rresp;
    logic [2:0] in_awsize, c_arsize;
    logic [7:0] in_awlen, c_arlen;
    logic lite_awvalid, lite_awready, lite_wvalid, lite_wready, lite_bvalid, lite_bready, lite_arvalid, lite_arready, lite_rvalid, lite_rready, in_awvalid, in_awready, in_wlast, in_wvalid, in_wready, in_bvalid, in_bready, c_arvalid, c_arready, c_rlast, c_rvalid, c_rready;

    systolic_batch_dma #(.FIFO_DEPTH(FIFO_DEPTH)) u_dma (.*);
    systolic_axi_dual_bank_burst_read_top #(
        .N(8), .K(8), .DATA_W(8), .ACC_W(18), .PACKED_ENABLE(1'b1)
    ) u_device (
        .clk(clk), .rst_n(rst_n), .s_axi_awprot(3'b0), .s_axi_arprot(3'b0),
        .s_axi_awaddr(lite_awaddr),
        .s_axi_wdata(lite_wdata),
        .s_axi_araddr(lite_araddr),
        .s_axi_rdata(lite_rdata),
        .s_burst_awaddr(in_awaddr),
        .s_burst_wdata(in_wdata),
        .s_c_araddr(c_araddr),
        .s_c_rdata(c_rdata),
        .s_axi_wstrb(lite_wstrb),
        .s_burst_wstrb(in_wstrb),
        .s_axi_bresp(lite_bresp),
        .s_axi_rresp(lite_rresp),
        .s_burst_awburst(in_awburst),
        .s_burst_bresp(in_bresp),
        .s_c_arburst(c_arburst),
        .s_c_rresp(c_rresp),
        .s_burst_awsize(in_awsize),
        .s_c_arsize(c_arsize),
        .s_burst_awlen(in_awlen),
        .s_c_arlen(c_arlen),
        .s_axi_awvalid(lite_awvalid),
        .s_axi_awready(lite_awready),
        .s_axi_wvalid(lite_wvalid),
        .s_axi_wready(lite_wready),
        .s_axi_bvalid(lite_bvalid),
        .s_axi_bready(lite_bready),
        .s_axi_arvalid(lite_arvalid),
        .s_axi_arready(lite_arready),
        .s_axi_rvalid(lite_rvalid),
        .s_axi_rready(lite_rready),
        .s_burst_awvalid(in_awvalid),
        .s_burst_awready(in_awready),
        .s_burst_wlast(in_wlast),
        .s_burst_wvalid(in_wvalid),
        .s_burst_wready(in_wready),
        .s_burst_bvalid(in_bvalid),
        .s_burst_bready(in_bready),
        .s_c_arvalid(c_arvalid),
        .s_c_arready(c_arready),
        .s_c_rlast(c_rlast),
        .s_c_rvalid(c_rvalid),
        .s_c_rready(c_rready)
    );
endmodule
