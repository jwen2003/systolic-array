"""Extract native reports and independently count valid trace entries."""

import argparse
from collections import Counter
import configparser
import csv
from pathlib import Path


EXPERIMENTS = (
    "exp01_os_single", "exp02_ws_single", "exp03_os_shared_b", "exp04_ws_shared_b",
)
OPERANDS = (("a", "IFMAP", "IFMAP Reads"), ("b", "FILTER", "Filter Reads"),
            ("c", "OFMAP", "OFMAP Writes"))


def single_record(path):
    with path.open(newline="", encoding="utf-8") as stream:
        records = list(csv.DictReader(stream, skipinitialspace=True))
    if len(records) != 1:
        raise ValueError(f"Expected one report record in {path}")
    return {k.strip(): v.strip() for k, v in records[0].items() if k.strip()}


def integer(value):
    number = float(value)
    if not number.is_integer():
        raise ValueError(f"Expected an integer, got {value}")
    return int(number)


def trace_stats(path, block_size=None, offset=0):
    by_address = Counter()
    by_cycle = Counter()
    blocks = {}
    cycles = []
    with path.open(newline="", encoding="utf-8") as stream:
        for record in csv.reader(stream):
            cycle, *addresses = map(integer, record)
            cycles.append(cycle)
            valid = [address for address in addresses if address != -1]
            if any(address < 0 for address in valid):
                raise ValueError(f"Unexpected negative address in {path}")
            if valid:
                by_address.update(valid)
                by_cycle[cycle] += len(valid)
                if block_size is not None:
                    for address in valid:
                        block = (address - offset) // block_size
                        first, last, count = blocks.get(block, (cycle, cycle, 0))
                        blocks[block] = min(first, cycle), max(last, cycle), count + 1
    if not by_address:
        raise ValueError(f"No valid addresses in {path}")
    return {
        "trace_accesses": sum(by_address.values()),
        "unique_addresses": len(by_address),
        "min_logical_address": min(by_address),
        "max_logical_address": max(by_address),
        "max_references_per_address": max(by_address.values()),
        "first_valid_cycle": min(by_cycle),
        "last_valid_cycle": max(by_cycle),
        "peak_elements_per_cycle": max(by_cycle.values()),
    }, cycles, blocks


def extract_case(case):
    config = configparser.ConfigParser()
    with (case / "config.cfg").open(encoding="utf-8") as stream:
        config.read_file(stream)
    arch = config["architecture_presets"]
    with (case / "topology.csv").open(newline="", encoding="utf-8") as stream:
        _, (_, m, p, k, _) = list(csv.reader(stream))
    m, p, k = map(int, (m, p, k))
    report = case / config["general"]["run_name"]
    compute = single_record(report / "COMPUTE_REPORT.csv")
    bw = single_record(report / "BANDWIDTH_REPORT.csv")
    access = single_record(report / "DETAILED_ACCESS_REPORT.csv")
    result = {
        "experiment": case.name,
        "dataflow": arch["Dataflow"].upper(),
        "array_rows": int(arch["ArrayHeight"]), "array_cols": int(arch["ArrayWidth"]),
        "M": m, "K": k, "P": p, "useful_macs": m * k * p,
        "total_cycles_incl_prefetch_native": int(compute["Total Cycles (incl. prefetch)"]),
        "total_cycles_native": int(compute["Total Cycles"]),
        "stall_cycles_native": int(compute["Stall Cycles"]),
        "compute_cycles_native_field": "unsupported",
        "overall_util_pct_native": compute["Overall Util %"],
        "mapping_efficiency_pct_native": compute["Mapping Efficiency %"],
        "compute_util_pct_native": compute["Compute Util %"],
        "native_access_unit": "element (one modeled 1-byte word)",
        "native_bw_unit": "modeled words/cycle",
        "trace_peak_bw_unit": "valid logical elements/cycle",
    }
    offset_keys = {"a": "IfmapOffset", "b": "FilterOffset", "c": "OfmapOffset"}
    windows = []
    for operand, native_name, count_field in OPERANDS:
        for memory in ("SRAM", "DRAM"):
            prefix = f"{memory.lower()}_{operand}"
            offset = int(arch[offset_keys[operand]])
            block_size = int(arch["ArrayHeight"]) * {"a": k, "c": p}.get(operand, 0)
            stats, cycles, blocks = trace_stats(
                report / "layer0" / f"{native_name}_{memory}_TRACE.csv",
                block_size=block_size if memory == "SRAM" and block_size else None,
                offset=offset,
            )
            for block, (first, last, count) in sorted(blocks.items()):
                windows.append(dict(experiment=case.name, operand=operand.upper(), m_group=block,
                                    first_valid_cycle=first, last_valid_cycle=last, accesses=count))
            result[f"{prefix}_accesses_native"] = int(access[f"{memory} {count_field}"])
            result[f"{prefix}_avg_words_per_cycle_native"] = bw[f"Avg {native_name} {memory} BW"]
            result.update({f"{prefix}_{name}": val for name, val in stats.items()})
            if memory == "SRAM" and operand == "c":
                first, last = min(cycles), max(cycles)
                if last != result["total_cycles_native"] or sorted(cycles) != list(range(first, last + 1)):
                    raise ValueError(f"Unexpected output demand timeline in {case}")
                result["compute_window_cycles_inclusive_trace"] = last - first + 1
            if memory == "DRAM":
                if result[f"{prefix}_accesses_native"] != stats["trace_accesses"]:
                    raise ValueError(f"DRAM report/trace count mismatch in {case}, {operand}")
                expected = {"a": m * k, "b": k * p, "c": m * p}[operand]
                if (stats["unique_addresses"], stats["min_logical_address"],
                        stats["max_logical_address"]) != (expected, offset, offset + expected - 1):
                    raise ValueError(f"Unexpected DRAM footprint in {case}, {offset_keys[operand]}")

    for operand, width in (("a", 1), ("b", 1), ("c", 4)):
        result[f"dram_{operand}_payload_bytes_external"] = result[f"dram_{operand}_trace_accesses"] * width
    result["dram_total_payload_bytes_external"] = sum(
        result[f"dram_{operand}_payload_bytes_external"] for operand, _, _ in OPERANDS
    )
    result["pe_to_pe_traffic"] = "unsupported"
    return result, windows


def write_records(path, records):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    results = [extract_case(args.run / experiment) for experiment in EXPERIMENTS]
    output = args.run / "comparison.csv"
    write_records(output, [row for row, _ in results])
    write_records(args.run / "m_stream_windows.csv", [row for _, windows in results for row in windows])
    print(f"Audited {len(results)} native report sets and {6 * len(results)} traces: {output}")


if __name__ == "__main__":
    main()
