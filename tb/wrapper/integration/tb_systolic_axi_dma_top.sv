`timescale 1ns/1ps

module tb_systolic_axi_dma_top;
    localparam logic [31:0] A = 32'h00000ff4, B = 32'h00001400, C = 32'h00001ff0;
    logic clk=0, rst_n=0;
    always #5 clk <= ~clk;
    logic submit_valid;
    logic submit_ready;
    logic [31:0] a_base, b_base, c_base;
    logic busy, done, error;
    logic [31:0] mem_araddr;
    logic [7:0] mem_arlen;
    logic [2:0] mem_arsize;
    logic [1:0] mem_arburst;
    logic mem_arvalid;
    logic mem_arready;
    logic [31:0] mem_rdata;
    logic [1:0] mem_rresp;
    logic mem_rlast, mem_rvalid;
    logic mem_rready;
    logic [31:0] mem_awaddr;
    logic [7:0] mem_awlen;
    logic [2:0] mem_awsize;
    logic [1:0] mem_awburst;
    logic mem_awvalid;
    logic mem_awready;
    logic [31:0] mem_wdata;
    logic [3:0] mem_wstrb;
    logic mem_wlast, mem_wvalid;
    logic mem_wready;
    logic [1:0] mem_bresp;
    logic mem_bvalid;
    logic mem_bready;

    systolic_axi_dma_top dut (.*);

    int scenario=0, cycle=0, read_left=0, write_left=0, delay_b=0;
    int input_reads=0, write_words=0, c_count=0, starts=0, acks=0, b_count=0;
    int first_tail=0, last_tail=0, ack0=0, ack1=0, ack0_b=0, ack1_b=0, start1=0, b0=0, b1=0;
    int stall_tail=0, overlap=0;
    logic [31:0] read_addr=0, write_addr=0, lite_write_address=0;
    logic error_response=0;
    logic [31:0] result_memory [0:127];
    int events;

    // Host memory is prepacked by linear row-major element index. The
    // independent calculation below walks matrix coordinates instead.
    function automatic int matrix_value(input int task_id, side, index);
        // Task 0 C[0][0] sums to +131072 before wrapping to signed INT18.
        if (task_id==0 && ((side==0 && index<8) || (side==1 && index%8==0))) return -128;
        return ((index*(side==0 ? 19 : 71)+task_id*47+side*83+7) % 251) - 125;
    endfunction
    function automatic logic [31:0] packed_word(input logic [31:0] address);
        int side, relative_addr;
        logic [31:0] value;
        side = address >= B ? 1 : 0;
        relative_addr = int'(address - (side==1 ? B : A));
        for (int lane=0; lane<4; lane++)
            value[8*lane+:8] = 8'(matrix_value(relative_addr/64, side, relative_addr%64+lane));
        return value;
    endfunction
    function automatic logic [31:0] expected(input int index);
        int task_id, row, col, result;
        logic signed [17:0] wrapped;
        task_id=index/64; row=(index%64)/8; col=index%8; result=0;
        for (int k=0; k<8; k++)
            result += matrix_value(task_id,0,row*8+k)*matrix_value(task_id,1,k*8+col);
        wrapped=18'(result);
        return {{14{wrapped[17]}},wrapped};
    endfunction

    function automatic logic descriptor_ok(input logic [11:0] offset,
                                            input logic [7:0] len,
                                            input logic [2:0] size, input logic [1:0] burst_kind);
        return offset[1:0]==0 && size==2 && burst_kind==1 && len<=15 &&
               int'(offset)+4*(int'(len)+1)<=4096;
    endfunction

    assign mem_arready = rst_n && read_left==0 && cycle%3!=0;
    assign mem_rvalid = rst_n && read_left!=0;
    assign mem_rdata = packed_word(read_addr);
    assign mem_rlast = read_left==1;
    assign mem_rresp = 0;
    assign mem_awready = rst_n && write_left==0 && delay_b==0 && !mem_bvalid && cycle%3!=1;
    // With 59 writes consumed, a 4-word FIFO fills at C word 63. Hold W
    // until the monitor has seen five blocked cycles of the whole-task tail.
    assign mem_wready = rst_n && write_left!=0 &&
                        !(scenario==1 && write_words==59 && stall_tail<5);
    assign mem_bresp = error_response ? 2'b10 : 2'b00;

    assert property (@(posedge clk) disable iff (!rst_n)
        mem_arvalid && !mem_arready |=> mem_arvalid &&
        $stable({mem_araddr,mem_arlen,mem_arsize,mem_arburst}));
    assert property (@(posedge clk) disable iff (!rst_n)
        mem_awvalid && !mem_awready |=> mem_awvalid &&
        $stable({mem_awaddr,mem_awlen,mem_awsize,mem_awburst}));
    assert property (@(posedge clk) disable iff (!rst_n)
        mem_wvalid && !mem_wready |=> mem_wvalid && $stable({mem_wdata,mem_wstrb,mem_wlast}));
    assert property (@(posedge clk) disable iff (!rst_n)
        dut.c_rvalid && !dut.c_rready |=> dut.c_rvalid &&
        $stable({dut.c_rdata,dut.c_rresp,dut.c_rlast}));
    assert property (@(posedge clk) disable iff (!rst_n) !(done && error));

    task automatic log_event(input string name);
        $fdisplay(events,"%0d,%0d,%s",scenario,cycle,name);
    endtask

    always @(posedge clk) begin
        if (!rst_n) begin
            cycle<=0; read_left<=0; write_left<=0; delay_b<=0;
            mem_bvalid<=0; error_response<=0;
            read_addr<=0; write_addr<=0; lite_write_address<=0;
            input_reads<=0; write_words<=0; c_count<=0; starts<=0; acks<=0; b_count<=0;
            first_tail<=0; last_tail<=0; ack0<=0; ack1<=0; ack0_b<=0; ack1_b<=0; start1<=0; b0<=0; b1<=0;
            stall_tail<=0; overlap<=0;
        end else begin
            cycle<=cycle+1;
            if (mem_arvalid && mem_arready) begin
                if (!descriptor_ok(mem_araddr[11:0],mem_arlen,mem_arsize,mem_arburst) ||
                    !((mem_araddr>=A && mem_araddr+4*(32'(mem_arlen)+1)<=A+128) ||
                      (mem_araddr>=B && mem_araddr+4*(32'(mem_arlen)+1)<=B+128)))
                    $fatal(1,"illegal memory AR: %h",mem_araddr);
                read_addr<=mem_araddr;
                read_left<=int'(mem_arlen)+1;
                log_event("MEM_AR");
            end
            if (mem_rvalid && mem_rready) begin
                read_left<=read_left-1;
                read_addr<=read_addr+4;
                input_reads<=input_reads+1;
            end
            if (mem_awvalid && mem_awready) begin
                if (!descriptor_ok(mem_awaddr[11:0],mem_awlen,mem_awsize,mem_awburst) ||
                    mem_awaddr!=C+4*write_words ||
                    write_words%64+int'(mem_awlen)+1>64)
                    $fatal(1,"illegal memory AW: %h",mem_awaddr);
                write_addr<=mem_awaddr;
                write_left<=int'(mem_awlen)+1;
                log_event("MEM_AW");
            end
            if (mem_wvalid && mem_wready) begin
                if (mem_wlast!=(write_left==1) || write_addr!=C+4*write_words || write_words>=128)
                    $fatal(1,"illegal memory W sequence");
                if (mem_wstrb==4'hf) begin
                    if (mem_wdata!==expected(write_words)) $fatal(1,"wrong C word %0d",write_words);
                    result_memory[(write_addr-C)>>2]<=mem_wdata;
                end else if (!(error && mem_wstrb==0)) $fatal(1,"unexpected memory WSTRB");
                write_addr<=write_addr+4;
                write_words<=write_words+1;
                write_left<=write_left-1;
                if (mem_wlast) begin
                    error_response<=scenario==2 && b_count==0;
                    if (scenario==1 && write_words==63) delay_b<=64;
                    else if (scenario==1 && write_words==127) delay_b<=23;
                    else delay_b<=2;
                end
            end
            if (delay_b>0) begin
                delay_b<=delay_b-1;
                if (delay_b==1) mem_bvalid<=1;
            end
            if (mem_bvalid && mem_bready) begin
                mem_bvalid<=0;
                b_count<=b_count+1;
                if (mem_bresp!=0) log_event("MEM_B_SLVERR");
                if (write_words==64) begin b0<=cycle; log_event("BANK0_FINAL_MEM_B"); end
                if (write_words==128) begin b1<=cycle; log_event("BANK1_FINAL_MEM_B"); end
            end
            if (dut.u_device.u_device.start0) begin
                if (starts!=0) $fatal(1,"duplicate START0");
                starts<=starts+1;
                log_event("START0");
            end
            if (dut.u_device.u_device.start1) begin
                if (starts!=1 || acks!=1 || ack0_b==0) $fatal(1,"early START1");
                starts<=starts+1;
                start1<=cycle;
                log_event("START1");
            end
            if (dut.in_wvalid && dut.in_wready && dut.in_awaddr>=32'h8000 &&
                starts==1 && acks==0 && (dut.u_device.core_busy || dut.u_device.result_available)) begin
                overlap<=overlap+1;
                if (overlap==0) log_event("BANK1_PRELOAD_OVERLAP");
            end
            if (dut.c_rvalid && dut.c_rready) begin
                c_count<=c_count+1;
                if (c_count==63) begin first_tail<=cycle; log_event("BANK0_LAST_C_R"); end
                if (c_count==127) begin last_tail<=cycle; log_event("BANK1_LAST_C_R"); end
            end
            if (scenario==1 && c_count==63 && dut.c_rvalid && !dut.c_rready) begin
                if (!dut.c_rlast || acks!=0 || starts!=1 || dut.u_dma.used!=4)
                    $fatal(1,"unexpected ownership during tail stall");
                stall_tail<=stall_tail+1;
                if (stall_tail==0) log_event("BANK0_TAIL_STALL");
            end
            if (dut.u_device.u_device.ack) begin
                if (acks==0 && first_tail!=0) begin ack0<=cycle; log_event("ACK0"); end
                else if (acks==1 && last_tail!=0) begin ack1<=cycle; log_event("ACK1"); end
                else $fatal(1,"early or extra Device ACK");
                acks<=acks+1;
            end
            if (dut.lite_awvalid && dut.lite_awready) begin
                lite_write_address<=dut.lite_awaddr;
                if (dut.lite_awaddr==32'hc && c_count!=64*(acks+1))
                    $fatal(1,"ACK was issued before the whole result was accepted");
            end
            if (dut.lite_bvalid && dut.lite_bready && lite_write_address==32'hc) begin
                if (dut.lite_bresp!=0) $fatal(1,"unexpected Device ACK response");
                if (acks==1) begin ack0_b<=cycle; log_event("ACK0_B"); end
                else if (acks==2) begin ack1_b<=cycle; log_event("ACK1_B"); end
                else $fatal(1,"unexpected Device ACK B");
            end
            if (done && (b1==0 || ack1_b==0 || write_words!=128)) $fatal(1,"premature completion");
        end
    end

    task automatic run_case(input int which_case);
        @(negedge clk);
        scenario=which_case; rst_n=0; submit_valid=0;
        for (int i=0; i<128; i++) result_memory[i]='1;
        repeat(3) @(negedge clk);
        a_base=A; b_base=B; c_base=C; rst_n=1; submit_valid=1;
        @(posedge clk);
        if (!submit_ready) $fatal(1,"DMA rejected submission");
        @(negedge clk);
        submit_valid=0;
        for (int guard=0; guard<3000; guard++) begin
            @(negedge clk);
            if (!busy) begin
                if (which_case==2) begin
                    if (!error || done || b_count!=1 || submit_ready ||
                        read_left!=0 || write_left!=0 || mem_bvalid ||
                        dut.c_rvalid || dut.in_bvalid || dut.lite_bvalid || dut.lite_rvalid)
                        $fatal(1,"failed batch did not drain");
                    log_event("BATCH_ERROR_DRAINED");
                    $display("PASS scenario 2: SLVERR latched, outstanding channels drained");
                end else begin
                    if (!done || error || starts!=2 || acks!=2 || b_count!=9 ||
                        c_count!=128 || input_reads!=64 || overlap==0)
                        $fatal(1,"incomplete tasks: status=%b%b starts=%0d acks=%0d B=%0d C=%0d input=%0d overlap=%0d",
                               done,error,starts,acks,b_count,c_count,input_reads,overlap);
                    for (int i=0; i<128; i++)
                        if (result_memory[i]!==expected(i)) $fatal(1,"memory golden mismatch %0d",i);
                    if (!(first_tail<ack0 && ack0<ack0_b && ack0_b<start1 &&
                          last_tail<ack1 && ack1<ack1_b && ack1_b<cycle && b1<cycle))
                        $fatal(1,"incorrect event order");
                    if (which_case==1 && !(stall_tail>=5 && start1<b0))
                        $fatal(1,"tail stall or delayed writeback not exercised");
                    log_event("BATCH_DONE");
                    $display("PASS scenario %0d: 128 C words; overlap=%0d; tail0=%0d ACK0=%0d START1=%0d B0=%0d B1=%0d done=%0d stall=%0d",
                             which_case,overlap,first_tail,ack0,start1,b0,b1,cycle,stall_tail);
                end
                return;
            end
            if (which_case==2 && done) $fatal(1,"success during failed batch");
        end
        $fatal(1,"scenario %0d timed out",which_case);
    endtask

    initial begin
        submit_valid=0; a_base=0; b_base=0; c_base=0;
        events=$fopen("events.csv","w");
        if (events==0) $fatal(1,"cannot open events.csv");
        $fdisplay(events,"scenario,cycle,event");
        run_case(0);
        run_case(1);
        run_case(2);
        $fclose(events);
        $finish;
    end
    initial begin
        #100000;
        $fatal(1,"global timeout");
    end
endmodule
