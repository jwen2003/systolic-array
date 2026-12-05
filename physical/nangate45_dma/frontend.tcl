set top $::env(SYNTH_TOP)
set out $::env(FRONTEND_OUT_DIR)
set handle [open $::env(SYNTH_FILELIST) r]
set files [split [string trim [read $handle]] "\n"]
close $handle
set params {}
if {$top eq "systolic_axi_dual_bank_burst_read_top"} {
    set params {-G N=8 -G K=8 -G DATA_W=8 -G ACC_W=18 -G PACKED_ENABLE=1}
}
yosys read_slang --top $top {*}$params {*}$files
yosys hierarchy -check -top $top
yosys check -assert
yosys proc
yosys opt
yosys check -assert
yosys write_verilog -noattr $out/post_proc.v
yosys write_json $out/post_proc.json
