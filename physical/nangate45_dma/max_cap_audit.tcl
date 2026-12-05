set run $::env(VARIANT_DIR)
set out $::env(AUDIT_OUT)
read_liberty /OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib
read_db $run/6_final.odb
read_sdc $run/6_final.sdc
read_spef $run/6_final.spef
set_propagated_clock [all_clocks]
report_units
report_parasitic_annotation
report_check_types -max_capacitance -violators -digits 6 > $out/max_cap.rpt
set f [open $out/connectivity.tsv w]
puts $f "net\tinstance\tcell\tpin\tdirection"
foreach net [[ord::get_db_block] getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set name [$net getName]
    foreach pin [$net getITerms] {
        set inst [$pin getInst]
        puts $f [join [list $name [$inst getName] [[$inst getMaster] getName] [[$pin getMTerm] getName] [$pin getIoType]] "\t"]
    }
    foreach pin [$net getBTerms] {
        puts $f [join [list $name @PORT @PORT [$pin getName] [$pin getIoType]] "\t"]
    }
}
close $f
