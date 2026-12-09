"""Run the fixed non-square GEMM sweep using the pinned SCALE-Sim CLI."""

import argparse
from collections import Counter
import configparser
import csv
from importlib.metadata import version
from math import ceil
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

from extract_results import OPERANDS, integer, single_record, trace_stats, write_records


HERE = Path(__file__).resolve().parent
INITIAL = HERE.parent / "scalesim"
REFERENCE = HERE.parents[2] / "reports/v3_scalesim_initial"
REPORTS = ("COMPUTE_REPORT.csv", "BANDWIDTH_REPORT.csv", "DETAILED_ACCESS_REPORT.csv")
IS_SHAPES = {(8, 8, 8), (1, 8, 8), (64, 8, 8), (8, 64, 8), (8, 8, 64)}
OFFSETS = {"a": "IfmapOffset", "b": "FilterOffset", "c": "OfmapOffset"}
CAPACITIES = {"a": "IfmapSramSzkB", "b": "FilterSramSzkB", "c": "OfmapSramSzkB"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def operands(m, k, p):
    return dict(a=m * k, b=k * p, c=m * p)


def validate_environment():
    require(sys.version_info[:3] == (3, 12, 12), "Use the pinned CPython 3.12.12 environment")
    expected = {"numpy": "1.26.4", "scalesim": "2.0.2", "pandas": "2.2.3"}
    require(all(version(pkg) == pin for pkg, pin in expected.items()), "SCALE-Sim package pin mismatch")
    reference = (INITIAL / "configs/os.cfg").read_text()
    for flow in ("os", "ws"):
        text = (INITIAL / f"configs/{flow}.cfg").read_text()
        require(text == reference.replace("Dataflow: os", f"Dataflow: {flow}"),
                "Initial configurations differ beyond Dataflow")
    config = configparser.ConfigParser()
    config.read_string(reference)
    return {key: config["architecture_presets"].getint(setting) * 1024 // 2
            for key, setting in CAPACITIES.items()}


def run_case(source, root, flow, shape):
    m, k, p = shape
    case = root / f"{flow}_m{m}_k{k}_p{p}"
    case.mkdir()
    config = (INITIAL / "configs/os.cfg").read_text().replace("Dataflow: os", f"Dataflow: {flow}")
    (case / "config.cfg").write_text(config, encoding="utf-8")
    (case / "topology.csv").write_text(f"Layer,M,N,K,\ngemm,{m},{p},{k},\n", encoding="utf-8")
    shutil.copyfile(source / "layouts/conv_nets/test.csv", case / "layout.csv")
    command = [sys.executable, "-B", "-m", "scalesim.scale", "-c", str(case / "config.cfg"),
               "-t", str(case / "topology.csv"), "-l", str(case / "layout.csv"),
               "-p", str(case), "-i", "gemm", "-s", "Y"]
    (case / "command.sh").write_text(shlex.join(command) + "\n", encoding="utf-8")
    with (case / "stdout.log").open("w") as stdout, (case / "stderr.log").open("w") as stderr:
        subprocess.run(command, stdout=stdout, stderr=stderr, check=True)
    return case


def fold_geometry(m, k, p, flow, rows, cols):
    # These are the pinned algorithms' dense OFMAP fold boundaries, checked against the trace.
    row_dim, col_dim, temporal, axes = {
        "os": (m, p, k, "M/P/K"), "ws": (k, p, m, "K/P/M"), "is": (k, m, p, "K/M/P"),
    }[flow]
    row_folds, col_folds = ceil(row_dim / rows), ceil(col_dim / cols)
    overhead = rows + cols - 2 if flow == "os" else 2 * rows + cols - 2
    return axes, row_folds, col_folds, temporal + overhead


def trace_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return [tuple(map(integer, row)) for row in csv.reader(stream)]


def summarize(case, group, flow, shape, active_capacity):
    m, k, p = shape
    native = case / "native"
    checks = []
    compute, bw, access = (single_record(native / file) for file in REPORTS)
    config = configparser.ConfigParser()
    config.read(case / "config.cfg")
    arch = config["architecture_presets"]
    rows, cols = arch.getint("ArrayHeight"), arch.getint("ArrayWidth")
    useful_macs = m * k * p
    counts = operands(m, k, p)
    result = dict(experiment=case.name, group=group, dataflow=flow.upper(), M=m, K=k, P=p,
                  array_rows=rows, array_cols=cols, useful_macs=useful_macs,
                  total_cycles_native=integer(compute["Total Cycles"]),
                  total_cycles_incl_prefetch_native=integer(compute["Total Cycles (incl. prefetch)"]),
                  stall_cycles_native=integer(compute["Stall Cycles"]),
                  mapping_efficiency_pct_native=compute["Mapping Efficiency %"],
                  compute_util_pct_native=compute["Compute Util %"],
                  overall_util_pct_native=compute["Overall Util %"])
    memory_rows, sram_rows = [], {}
    for memory in ("SRAM", "DRAM"):
        for key, name, field in OPERANDS:
            prefix = f"{memory.lower()}_{key}"
            path = native / "layer0" / f"{name}_{memory}_TRACE.csv"
            stats, cycles, _ = trace_stats(path)
            base = arch.getint(OFFSETS[key])
            expected = counts[key]
            footprint_valid = (stats["unique_addresses"], stats["min_logical_address"],
                               stats["max_logical_address"]) == (expected, base, base + expected - 1)
            if not footprint_valid:
                checks.append(f"{prefix}:unique_address_footprint")
            raw = integer(access[f"{memory} {field}"])
            valid = stats["trace_accesses"]
            delta = raw - valid
            if delta:
                checks.append(f"{prefix}:native_minus_trace={delta}")
            if memory == "SRAM":
                sram_rows[key] = trace_rows(path)
            trace_span = stats["last_valid_cycle"] - stats["first_valid_cycle"] + 1
            record = dict(experiment=case.name, group=group, dataflow=flow.upper(), M=m, K=k, P=p,
                          memory=memory, operand=key.upper(), mathematical_unique_elements=expected,
                          native_accesses=raw, native_minus_valid_trace=delta,
                          native_report_avg_words_per_cycle=bw[f"Avg {name} {memory} BW"],
                          repeated_valid_references=valid - stats["unique_addresses"],
                          amplification_over_math_unique=valid / expected,
                          trace_avg_elements_per_valid_span_cycle=valid / trace_span,
                          trace_first_service_cycle=min(cycles), trace_last_service_cycle=max(cycles),
                          logical_active_half_capacity_elements=active_capacity[key],
                          trace_payload_bytes_external=valid * (4 if key == "c" else 1),
                          native_modeled_word_bytes=1, **stats)
            result[f"{prefix}_accesses_native"] = raw
            result[f"{prefix}_trace_accesses"] = valid
            result[f"{prefix}_avg_words_per_cycle_native"] = record["native_report_avg_words_per_cycle"]
            result[f"{prefix}_peak_elements_per_cycle_trace"] = stats["peak_elements_per_cycle"]
            memory_rows.append(record)

    c_cycles = [row[0] for row in sram_rows["c"]]
    span = c_cycles[-1] - c_cycles[0] + 1
    require(c_cycles[-1] == result["total_cycles_native"] and
            c_cycles == list(range(c_cycles[0], c_cycles[-1] + 1)), f"Inconsistent C timeline: {case}")
    axes, row_folds, col_folds, fold_span = fold_geometry(m, k, p, flow, rows, cols)
    fold_count = row_folds * col_folds
    require(fold_count * fold_span == len(c_cycles) and
            all(len(operand_rows) == len(c_cycles) for operand_rows in sram_rows.values()),
            f"Unexpected dense fold structure: {case}")
    planned_os_delta = 16 * fold_count if flow == "os" else 0
    c_delta = result["sram_c_accesses_native"] - result["sram_c_trace_accesses"]
    if planned_os_delta != c_delta:
        checks.append(f"sram_c:source_counter_prediction={planned_os_delta}")
    output_count = result["sram_c_trace_accesses"]
    diagnostics = [r for r in memory_rows if r["memory"] == "DRAM" and
                   r["trace_accesses"] != r["mathematical_unique_elements"]]
    if diagnostics:
        checks.append("DRAM_repeated_references=" + "/".join(r["operand"] for r in diagnostics))
    if flow != "os" and output_count != counts["c"]:
        checks.append("OFMAP_repeated_SRAM_writes")
    result.update(array_service_window_cycles=span,
                  effective_array_utilization_pct=100 * useful_macs / (rows * cols * span),
                  array_window_includes_stationary_operand_load=flow in ("ws", "is"),
                  spatial_row_col_temporal_axes=axes, spatial_row_folds=row_folds,
                  spatial_column_folds=col_folds, modeled_fold_count=fold_count,
                  modeled_cycles_per_fold=fold_span, os_c_native_padding_count=planned_os_delta,
                  native_units="logical modeled words (1 byte); average words/cycle",
                  trace_units="valid logical elements; peak elements/cycle",
                  diagnostics=";".join(checks))

    folds = []
    for index in range(fold_count):
        c_fold, r_fold = divmod(index, row_folds)
        timing = {}
        for key, operand_rows in sram_rows.items():
            lines = operand_rows[index * fold_span:(index + 1) * fold_span]
            occupied = [line for line in lines if any(x != -1 for x in line[1:])]
            require(occupied, f"Empty {key} demand fold: {case}")
            timing.update({f"{key}_first_valid_service": occupied[0][0],
                           f"{key}_last_valid_service": occupied[-1][0],
                           f"{key}_valid_elements": sum(x != -1 for line in occupied for x in line[1:]),
                           f"{key}_all_invalid_rows": fold_span - len(occupied),
                           f"{key}_lanes_with_valid_request": len({lane for line in occupied
                                                                  for lane, x in enumerate(line[1:])
                                                                  if x != -1})})
        folds.append(dict(experiment=case.name, fold=index, row_fold=r_fold, column_fold=c_fold, **timing))
    return result, memory_rows, folds


def check_baselines(root):
    for flow in ("os", "ws"):
        for index, name, m in (((1 if flow == "os" else 2), "single", 8),
                               ((3 if flow == "os" else 4), "shared_b", 64)):
            new = root / f"{flow}_m{m}_k8_p8/native"
            archived = REFERENCE / "native" / f"exp{index:02}_{flow}_{name}"
            require(all((new / f).read_bytes() == (archived / f).read_bytes() for f in REPORTS),
                    f"Baseline native report drift: {new}")


def equal_mac(rows):
    grouped = {}
    for row in rows:
        if row["group"] not in ("M", "K", "P"):
            continue
        shape = row["M"], row["K"], row["P"]
        fields = grouped.setdefault(shape, dict(group=row["group"], M=shape[0], K=shape[1],
                                               P=shape[2], useful_macs=row["useful_macs"]))
        prefix = row["dataflow"].lower()
        fields[f"{prefix}_cycles"] = row["array_service_window_cycles"]
        fields[f"{prefix}_array_utilization_pct"] = row["effective_array_utilization_pct"]
    for row in grouped.values():
        row["native_os_over_ws_window_ratio"] = row["os_cycles"] / row["ws_cycles"]
    return sorted(grouped.values(), key=lambda r: (r["useful_macs"], r["group"]))


def main(source, root):
    active_capacity = validate_environment()
    shapes = []
    with (HERE / "shapes.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            shape = tuple(int(row[dim]) for dim in "MKP")
            require(all(size <= active_capacity[key] for key, size in operands(*shape).items()),
                    f"Shape {shape} exceeds the matching active half-buffer")
            shapes.append((row["group"], shape))
    require(len({shape for _, shape in shapes}) == 16, "Shape matrix must have 16 distinct entries")
    maximum = {key: max(operands(*shape)[key] for _, shape in shapes) for key in OFFSETS}
    print(f"Capacity check, native words in an active half: {active_capacity}; largest matrices: {maximum}")
    rows, memory, folds = [], [], []

    def execute(flow, group, shape):
        case = run_case(source, root, flow, shape)
        row, records, phases = summarize(case, group, flow, shape, active_capacity)
        rows.append(row)
        memory.extend(records)
        folds.extend(phases)
        print(f"{case.name}: {row['array_service_window_cycles']} cycles, {row['diagnostics'] or 'clean'}")

    for group, shape in shapes:
        for flow in ("os", "ws"):
            execute(flow, group, shape)
    check_baselines(root)
    print("OS/WS replay gate passed: all 12 native baseline reports matched byte-for-byte.")
    equal = equal_mac(rows)
    config_source = (source / "scalesim/scale_config.py").read_text()
    layer_source = (source / "scalesim/single_layer_sim.py").read_text()
    require(re.search(r"elif self.dataflow == 'is':", layer_source) and
            re.search(r"valid_df_list.*['\"]is['\"]", config_source),
            "No native IS support found at the pinned revision")
    for group, shape in shapes:
        if shape in IS_SHAPES:
            execute("is", group, shape)
    for name, records in (("comparison", rows), ("memory_access_summary", memory),
                          ("fold_windows", folds), ("equal_mac_comparison", equal)):
        write_records(root / f"{name}.csv", records)
    print(f"Published {len(rows)} case summaries and {len(memory)} operand/layer audits.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    main(args.source, args.root)
