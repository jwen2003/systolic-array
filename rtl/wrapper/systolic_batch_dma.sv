`timescale 1ns/1ps

// Fixed two-task packed-input DMA sequencer. Each master lane owns at most
// one descriptor until its last response. C readback and memory writeback
// share only the FIFO, so the Device can release a result before memory B.
module systolic_batch_dma #(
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
    output logic mem_bready,
    output logic [31:0] lite_awaddr,
    output logic [31:0] lite_wdata,
    output logic [31:0] lite_araddr,
    input logic [31:0] lite_rdata,
    output logic [31:0] in_awaddr,
    output logic [31:0] in_wdata,
    output logic [31:0] c_araddr,
    input logic [31:0] c_rdata,
    output logic [3:0] lite_wstrb,
    output logic [3:0] in_wstrb,
    input logic [1:0] lite_bresp,
    input logic [1:0] lite_rresp,
    output logic [1:0] in_awburst,
    input logic [1:0] in_bresp,
    output logic [1:0] c_arburst,
    input logic [1:0] c_rresp,
    output logic [2:0] in_awsize,
    output logic [2:0] c_arsize,
    output logic [7:0] in_awlen,
    output logic [7:0] c_arlen,
    output logic lite_awvalid,
    input logic lite_awready,
    output logic lite_wvalid,
    input logic lite_wready,
    input logic lite_bvalid,
    output logic lite_bready,
    output logic lite_arvalid,
    input logic lite_arready,
    input logic lite_rvalid,
    output logic lite_rready,
    output logic in_awvalid,
    input logic in_awready,
    output logic in_wlast,
    output logic in_wvalid,
    input logic in_wready,
    input logic in_bvalid,
    output logic in_bready,
    output logic c_arvalid,
    input logic c_arready,
    input logic c_rlast,
    input logic c_rvalid,
    output logic c_rready
);
    localparam int PTR_W = FIFO_DEPTH > 1 ? $clog2(FIFO_DEPTH) : 1;
    localparam int COUNT_W = $clog2(FIFO_DEPTH + 1);
    typedef enum logic [2:0] {I_IDLE,I_AR,I_R,I_AW,I_W,I_B,I_END} input_state_t;
    typedef enum logic [3:0] {WAIT_BANK,START_SEND,START_B,POLL_AR,POLL_R,
                              RESULT,ACK_SEND,ACK_B,ALL_ACKED} control_state_t;
    typedef enum logic [1:0] {C_IDLE,C_AR,C_R} c_state_t;
    typedef enum logic [1:0] {M_IDLE,M_AW,M_W,M_B} memory_state_t;
    input_state_t input_state;
    control_state_t control;
    c_state_t c_state;
    memory_state_t mem_state;

    logic [31:0] a, b, c;
    logic [1:0] matrix;
    logic [4:0] input_offset, input_length, input_beat;
    logic [31:0] input_words [0:15];
    logic [31:0] matrix_address, window_address;
    logic [1:0] loaded;
    logic bank, bank0_started, aw_sent, w_sent;
    logic [6:0] c_received;
    logic c_fire, c_tail, c_bad;
    logic [31:0] fifo [0:FIFO_DEPTH-1];
    logic [PTR_W-1:0] head, tail;
    logic [COUNT_W-1:0] used;
    logic push, pop;
    logic [7:0] write_index;
    logic [4:0] write_length, write_left;
    logic launch, bad_layout, fault, ctrl_pending, send_lite;
    logic [32:0] end_a, end_b, end_c;

    initial if (FIFO_DEPTH == 0) $fatal(1, "FIFO_DEPTH must be positive");

    // A and B are each two 64-byte packed matrices. C is two 256-byte
    // matrices. Reject wraparound and output aliases with unread inputs.
    assign end_a = {1'b0,a_base} + 33'd128;
    assign end_b = {1'b0,b_base} + 33'd128;
    assign end_c = {1'b0,c_base} + 33'd512;
    assign bad_layout = |(a_base[1:0] | b_base[1:0] | c_base[1:0]) ||
        end_a > 33'h1_0000_0000 || end_b > 33'h1_0000_0000 ||
        end_c > 33'h1_0000_0000 ||
        ({1'b0,c_base}<end_a && {1'b0,a_base}<end_c) ||
        ({1'b0,c_base}<end_b && {1'b0,b_base}<end_c);

    function automatic logic [4:0] burst_words(input logic [11:2] word_in_page,
                                                input logic [6:0] remaining);
        logic [10:0] page_words;
        page_words = 11'd1024 - {1'b0,word_in_page};
        if (page_words < 11'(remaining) && page_words < 16) return 5'(page_words);
        if (remaining < 16) return 5'(remaining);
        return 5'd16;
    endfunction

    assign submit_ready = rst_n && !busy && !error;
    assign launch = submit_valid && submit_ready;
    assign matrix_address = (matrix[0] ? b : a) + (matrix[1] ? 32'd64 : 32'd0);
    always_comb case (matrix)
        0: window_address = 32'h4000;
        1: window_address = 32'h5000;
        2: window_address = 32'h8000;
        3: window_address = 32'h9000;
        default: window_address = '0;
    endcase

    assign mem_araddr = matrix_address + (32'(input_offset) << 2);
    assign mem_arlen = 8'(input_length) - 8'd1;
    assign mem_arsize = 3'd2;
    assign mem_arburst = 2'b01;
    assign mem_arvalid = input_state==I_AR;
    assign mem_rready = input_state==I_R;
    assign in_awaddr = window_address + (32'(input_offset) << 2);
    assign in_awlen = mem_arlen;
    assign in_awsize = 3'd2;
    assign in_awburst = 2'b01;
    assign in_awvalid = input_state==I_AW;
    assign in_wdata = input_words[input_beat[3:0]];
    assign in_wstrb = 4'hf;
    assign in_wlast = input_beat+5'd1==input_length;
    assign in_wvalid = input_state==I_W;
    assign in_bready = input_state==I_B;

    assign send_lite = control==START_SEND || control==ACK_SEND;
    assign lite_awaddr = control==ACK_SEND ? 32'hc : 32'h4;
    assign lite_wdata = control==ACK_SEND ? 32'd1 : (bank ? 32'd2 : 32'd1);
    assign lite_wstrb = 4'h1;
    assign lite_awvalid = send_lite && !aw_sent;
    assign lite_wvalid = send_lite && !w_sent;
    assign lite_bready = control==START_B || control==ACK_B;
    assign lite_araddr = 32'h8;
    assign lite_arvalid = control==POLL_AR;
    assign lite_rready = control==POLL_R;
    assign ctrl_pending = send_lite || lite_bready || lite_arvalid || lite_rready;

    assign c_araddr = 32'h3000 + (32'(c_received) << 2);
    assign c_arlen = 8'd15;
    assign c_arsize = 3'd2;
    assign c_arburst = 2'b01;
    assign c_arvalid = c_state==C_AR;
    assign c_rready = c_state==C_R && (error || used < COUNT_W'(FIFO_DEPTH));
    assign c_fire = c_rvalid && c_rready;
    assign c_tail = c_received==7'd63;
    assign c_bad = c_rresp!=0 || c_rlast!=(c_received[3:0]==4'hf);
    assign push = c_fire && !error && !c_bad;

    assign mem_awaddr = c + (32'(write_index) << 2);
    assign mem_awlen = 8'(write_length) - 8'd1;
    assign mem_awsize = 3'd2;
    assign mem_awburst = 2'b01;
    assign mem_awvalid = mem_state==M_AW;
    assign mem_wdata = used!=0 ? fifo[head] : 32'd0;
    assign mem_wstrb = used!=0 ? 4'hf : 4'h0;
    assign mem_wlast = write_left==1;
    assign mem_wvalid = mem_state==M_W && (used!=0 || error);
    assign pop = mem_wvalid && mem_wready && used!=0;
    assign mem_bready = mem_state==M_B;

    assign fault = (mem_rvalid && mem_rready &&
                    (mem_rresp!=0 || mem_rlast!=(input_beat+5'd1==input_length))) ||
                   (in_bvalid && in_bready && in_bresp!=0) ||
                   (lite_bvalid && lite_bready && lite_bresp!=0) ||
                   (lite_rvalid && lite_rready && (lite_rresp!=0 || lite_rdata[3])) ||
                   (c_fire && c_bad) || (mem_bvalid && mem_bready && mem_bresp!=0);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            busy <= 0;
            done <= 0;
            error <= 0;
            a <= 0;
            b <= 0;
            c <= 0;
        end else if (launch) begin
            a <= a_base;
            b <= b_base;
            c <= c_base;
            busy <= !bad_layout;
            done <= 0;
            error <= bad_layout;
        end else if (busy) begin
            if (fault) error <= 1;
            if (error && !ctrl_pending && c_state==C_IDLE && mem_state==M_IDLE &&
                (input_state==I_IDLE || input_state==I_END)) busy <= 0;
            if (!error && !fault && control==ALL_ACKED && write_index==128 && mem_state==M_IDLE) begin
                busy <= 0;
                done <= 1;
            end
        end
    end

    // Buffer one input burst before opening its Device AW. A failed source
    // read can therefore be discarded without a partially loaded Device burst.
    always_ff @(posedge clk) begin
        if (!rst_n || launch) begin
            input_state <= I_IDLE;
            matrix <= 0;
            input_offset <= 0;
            input_beat <= 0;
            input_length <= 0;
            loaded <= 0;
        end else case (input_state)
            I_IDLE: if (busy && !error && !fault && (!matrix[1] || bank0_started)) begin
                input_length <= burst_words(mem_araddr[11:2],7'd16-7'(input_offset));
                input_beat <= 0;
                input_state <= I_AR;
            end
            I_AR: if (mem_arready) input_state <= I_R;
            I_R: if (mem_rvalid) begin
                input_words[input_beat[3:0]] <= mem_rdata;
                if (input_beat+5'd1==input_length) begin
                    input_beat <= 0;
                    input_state <= error || fault ? I_END : I_AW;
                end else input_beat <= input_beat + 1'b1;
            end
            I_AW: if (in_awready) input_state <= I_W;
            I_W: if (in_wready) begin
                if (in_wlast) input_state <= I_B;
                else input_beat <= input_beat + 1'b1;
            end
            I_B: if (in_bvalid) begin
                if (error || fault) input_state <= I_END;
                else if (input_offset+input_length==16) begin
                    if (matrix[0]) loaded[matrix[1]] <= 1;
                    input_offset <= 0;
                    matrix <= matrix + 1'b1;
                    input_state <= matrix==3 ? I_END : I_IDLE;
                end else begin
                    input_offset <= input_offset + input_length;
                    input_state <= I_IDLE;
                end
            end
            I_END: ;
            default: input_state <= I_END;
        endcase
    end

    // Keep independently accepted Lite AW/W halves until B. Once an error
    // is latched, only already armed or issued transactions are drained.
    always_ff @(posedge clk) begin
        if (!rst_n || launch) begin
            control <= WAIT_BANK;
            bank <= 0;
            bank0_started <= 0;
            aw_sent <= 0;
            w_sent <= 0;
        end else begin
            if (!send_lite) begin
                aw_sent <= 0;
                w_sent <= 0;
            end else begin
                if (lite_awready) aw_sent <= 1;
                if (lite_wready) w_sent <= 1;
            end
            case (control)
                WAIT_BANK: if (busy && !error && !fault && loaded[bank]) control <= START_SEND;
                START_SEND, ACK_SEND: if ((aw_sent || lite_awready) && (w_sent || lite_wready))
                    control <= control==START_SEND ? START_B : ACK_B;
                START_B: if (lite_bvalid) begin
                    if (!error && !fault) begin
                        bank0_started <= 1;
                        control <= POLL_AR;
                    end else control <= ALL_ACKED;
                end
                POLL_AR: if (lite_arready) control <= POLL_R;
                POLL_R: if (lite_rvalid) begin
                    if (error || fault) control <= ALL_ACKED;
                    else control <= lite_rdata[1] ? RESULT : POLL_AR;
                end
                RESULT: if (c_fire && c_tail && !error && !fault) control <= ACK_SEND;
                ACK_B: if (lite_bvalid) begin
                    if (bank || error || fault) control <= ALL_ACKED;
                    else begin
                        bank <= 1;
                        control <= WAIT_BANK;
                    end
                end
                ALL_ACKED: ;
                default: control <= ALL_ACKED;
            endcase
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n || launch) begin
            c_state <= C_IDLE;
            c_received <= 0;
        end else case (c_state)
            C_IDLE: begin
                if (control!=RESULT) c_received <= 0;
                else if (!error && !fault) c_state <= C_AR;
            end
            C_AR: if (c_arready) c_state <= C_R;
            C_R: if (c_fire) begin
                c_received <= c_received + 1'b1;
                if (c_received[3:0]==4'hf) c_state <= C_IDLE;
            end
            default: c_state <= C_IDLE;
        endcase
    end

    always_ff @(posedge clk) begin
        if (!rst_n || launch) begin
            used <= 0;
            head <= 0;
            tail <= 0;
        end else begin
            case ({push,pop})
                2'b10: used <= used + 1'b1;
                2'b01: used <= used - 1'b1;
                default: ;
            endcase
            if (push) begin
                fifo[tail] <= c_rdata;
                tail <= tail==PTR_W'(FIFO_DEPTH-1) ? '0 : tail+1'b1;
            end
            if (pop) head <= head==PTR_W'(FIFO_DEPTH-1) ? '0 : head+1'b1;
        end
    end

    // Open AW as soon as a word exists. If failure starves an already armed
    // write, finish its advertised beat count with zero byte strobes.
    always_ff @(posedge clk) begin
        if (!rst_n || launch) begin
            mem_state <= M_IDLE;
            write_index <= 0;
            write_length <= 0;
            write_left <= 0;
        end else case (mem_state)
            M_IDLE: if (busy && !error && !fault && used!=0 && write_index<128) begin
                write_length <= burst_words(mem_awaddr[11:2],7'd64-{1'b0,write_index[5:0]});
                mem_state <= M_AW;
            end
            M_AW: if (mem_awready) begin
                write_left <= write_length;
                mem_state <= M_W;
            end
            M_W: if (mem_wvalid && mem_wready) begin
                write_index <= write_index + 1'b1;
                write_left <= write_left - 1'b1;
                if (mem_wlast) mem_state <= M_B;
            end
            M_B: if (mem_bvalid) mem_state <= M_IDLE;
            default: mem_state <= M_IDLE;
        endcase
    end

    // STATUS fields other than DONE and ERROR are informational for this DMA.
    logic unused_status;
    assign unused_status = ^{lite_rdata[31:4],lite_rdata[2],lite_rdata[0]};
endmodule
