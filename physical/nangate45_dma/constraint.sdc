create_clock -name core_clk -period 2.500 [get_ports clk]
set_clock_uncertainty 0.050 [get_clocks core_clk]
set_clock_transition 0.050 [get_clocks core_clk]

# Include every functional input on either Top, including DMA descriptors.
set functional_inputs {}
foreach port [all_inputs] {
    if {[get_full_name $port] ni {clk rst_n}} {
        lappend functional_inputs $port
    }
}
set_input_delay -clock core_clk -max 0.250 $functional_inputs
set_input_delay -clock core_clk -min 0.000 $functional_inputs
set_input_transition 0.050 $functional_inputs
set_output_delay -clock core_clk -max 0.250 [all_outputs]
set_output_delay -clock core_clk -min 0.000 [all_outputs]
# Nangate45 typical uses 1 fF as the command capacitance unit.
set_load 10.000 [all_outputs]

# Synchronous active-low reset is stable in the active-operation experiment.
set_false_path -from [get_ports rst_n]
