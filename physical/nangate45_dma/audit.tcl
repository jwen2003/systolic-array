set out $::env(AUDIT_DIR)
read_liberty /OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib
if {$::env(AUDIT_STAGE) eq "mapped"} {
    read_verilog $::env(MAPPED_NETLIST)
    link_design $::env(SYNTH_TOP)
    read_sdc $::env(STA_SDC)
    set_wire_load_model -name 5K_hvratio_1_1
} else {
    read_db $::env(FINAL_ODB)
    read_sdc $::env(FINAL_SDC)
    read_spef $::env(FINAL_SPEF)
    set_propagated_clock [all_clocks]
    report_parasitic_annotation
}

proc save_report {path command} {
    sta::redirect_file_begin $path
    uplevel 1 $command
    sta::redirect_file_end
}
set fields {slew cap input_pin net fanout}
save_report $out/check_setup.rpt {
    check_setup -verbose -unconstrained_endpoints -no_input_delay -no_output_delay -loops
}
save_report $out/timing.rpt {
    report_units
    foreach mode {max min} {
        puts "mode $mode"
        report_wns -$mode -digits 6
        report_tns -$mode -digits 6
        report_worst_slack -$mode -digits 6
        puts "violating_endpoints [sta::endpoint_violation_count $mode]"
    }
}
save_report $out/setup_top5.rpt {report_checks -path_delay max -format full_clock_expanded -fields $fields -group_path_count 5 -endpoint_path_count 1 -digits 6}
save_report $out/hold_top5.rpt {report_checks -path_delay min -format full_clock_expanded -fields $fields -group_path_count 5 -endpoint_path_count 1 -digits 6}
save_report $out/electrical.rpt {report_check_types -max_slew -max_capacitance -max_fanout -violators}
if {$::env(SYNTH_TOP) eq "systolic_axi_dma_top"} {
    set dma [get_pins -quiet -hierarchical {u_dma*/D}]
    set fifo [get_pins -quiet -hierarchical {u_dma.fifo*/D}]
    set ctrl [get_pins -quiet -hierarchical {u_dma.control*/D u_dma.mem_state*/D u_dma.c_state*/D u_dma.input_state*/D}]
    set from_dma [get_pins -quiet -hierarchical {u_dma*/Q u_dma*/QN}]
    foreach {name pins} [list dma_capture $dma fifo_capture $fifo control_capture $ctrl] {
        save_report $out/${name}.rpt {
            puts "matched_pins [llength $pins]"
            if {[llength $pins]} {
                report_checks -to $pins -path_delay max -format full_clock_expanded -fields $fields -digits 6
            }
        }
    }
    save_report $out/dma_launch.rpt {
        puts "matched_pins [llength $from_dma]"
        if {[llength $from_dma]} {
            report_checks -from $from_dma -path_delay max -format full_clock_expanded -fields $fields -digits 6
        }
    }
}
