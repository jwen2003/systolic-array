"""Measure native DRAM ports and buffer policies using the pinned simulator."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from extract_results import OPERANDS, integer, single_record, trace_stats, write_records
from run_sweep import INITIAL, REPORTS, validate_environment


SHARED = ((64, 8, 8), ("os", "ws"))
WIDE = ((8, 8, 64), ("os", "ws", "is"))
SQUARE = ((8, 8, 8), ("os", "ws"))
IRREGULAR = ((17, 33, 65), ("os", "ws"))
WIDE_B = ((64, 8, 256), ("os", "ws"))
TALL_A = ((256, 8, 64), ("os", "ws", "is"))
PORT_KEYS = ("IfmapSRAMBankBandwidth", "FilterSRAMBankBandwidth", "Bandwidth")
CAP_KEYS = ("IfmapSramSzkB", "FilterSramSzkB", "OfmapSramSzkB")


@dataclass(frozen=True)
class Case:
    family: str
    point: str
    shape: tuple
    flow: str
    rates: tuple | None
    caps: tuple = (64, 64, 64)

    @property
    def name(self):
        return "_".join((self.family, self.point, self.flow, "x".join(map(str, self.shape))))


def cases():
    for shape, flows in (SHARED, WIDE, SQUARE):
        for flow in flows:
            yield Case("bandwidth", "calc", shape, flow, None)
            for rate in (1, 2, 4, 8, 16, 32):
                yield Case("bandwidth", f"sync{rate}", shape, flow, (rate,) * 3)
    for port in range(3):
        rates = tuple(1 if i == port else 32 for i in range(3))
        for shape, flows in (SHARED, WIDE):
            for flow in flows:
                yield Case("isolate", "abc"[port] + "1", shape, flow, rates)
    for (shape, flows), port, levels in (
        (SHARED, 1, (1, 64)), (WIDE_B, 1, (1, 4, 64)),
        (WIDE, 0, (1, 64)), (TALL_A, 0, (1, 4, 64)), (IRREGULAR, 1, (1, 4, 64)),
    ):
        for size in levels:
            caps = tuple(size if i == port else 64 for i in range(3))
            for flow in flows:
                yield Case("capacity", "abc"[port] + str(size), shape, flow, (32,) * 3, caps)
                if size == 1 and (shape, flows) in (WIDE_B, TALL_A, IRREGULAR):
                    yield Case("capacity_calc", "abc"[port] + str(size), shape, flow, None, caps)
    for size, choices in ((1, (1, 2, 4, 8, 32)), (64, (1, 32))):
        for rate in choices:
            yield Case("drain", f"c{size}_bw{rate}", IRREGULAR[0], "ws", (32, 32, rate), (64, 64, size))


def run_case(source, out, cfg):
    m, k, p = cfg.shape
    path = out / cfg.name
    path.mkdir()
    base = (INITIAL / "configs/os.cfg").read_text()
    replacements = {"Dataflow": cfg.flow, **dict(zip(CAP_KEYS, cfg.caps))}
    if cfg.rates is not None:
        replacements.update(zip(PORT_KEYS, cfg.rates))
        # USER checks divisibility even with layout evaluation disabled.
        replacements.update(IfmapSRAMBankNum=1, FilterSRAMBankNum=1)
    lines = []
    for line in base.splitlines():
        key, sep, _ = line.partition(":")
        if sep and key in replacements:
            line = f"{key}: {replacements[key]}"
        lines.append(line)
    config = "\n".join(lines) + "\n"
    if cfg.rates is not None:
        config = config.replace("InterfaceBandwidth: CALC", "InterfaceBandwidth: USER")
    (path / "config.cfg").write_text(config, encoding="utf-8")
    (path / "topology.csv").write_text(f"Layer,M,N,K,\ngemm,{m},{p},{k},\n", encoding="utf-8")
    shutil.copyfile(source / "layouts/conv_nets/test.csv", path / "layout.csv")
    command = [sys.executable, "-B", "-m", "scalesim.scale", "-c", str(path / "config.cfg"),
               "-t", str(path / "topology.csv"), "-l", str(path / "layout.csv"),
               "-p", str(path), "-i", "gemm", "-s", "Y"]
    (path / "command.sh").write_text(shlex.join(command) + "\n", encoding="utf-8")
    with (path / "stdout.log").open("w") as stdout, (path / "stderr.log").open("w") as stderr:
        try:
            finished = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=90,
                                      env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"})
        except subprocess.TimeoutExpired:
            return path, "timeout_90s"
    return path, "ok" if finished.returncode == 0 else f"exit_{finished.returncode}"


TIMING_FIELDS = ("native_total_cycles", "array_service_cycles", "native_prefetch_span",
                 "native_stall_cycles", "effective_util_pct", "native_mapping_efficiency_pct",
                 "native_compute_util_pct", "output_after_array_cycles", "prefetch_first_valid_cycle",
                 "array_positive_gap_cycles", "array_c_trace_not_strictly_increasing")
ACCESS_FIELDS = ("native_accesses", "trace_accesses", "unique", "expected_unique",
                 "repeated", "amplification", "native_avg_words_per_cycle",
                 "peak_valid_elements_per_cycle", "valid_span_avg_elements_per_cycle",
                 "first_valid_cycle", "last_valid_cycle", "address_range_ok")


def extract(path, cfg, status):
    m, k, p = cfg.shape
    sizes = dict(a=m * k, b=k * p, c=m * p)
    metadata = dict(experiment=path.name, family=cfg.family, point=cfg.point, dataflow=cfg.flow.upper(),
                    M=m, K=k, P=p, useful_macs=m * k * p,
                    mode="CALC" if cfg.rates is None else "USER", status=status)
    row = metadata | dict(zip(("dram_a_rate", "dram_b_rate", "dram_c_rate"), cfg.rates or (None,) * 3))
    for name, kib in zip("abc", cfg.caps):
        row[f"{name}_capacity_kib"] = kib
        row[f"{name}_active_half_words"] = kib * 512
        row[f"{name}_prefetch_or_drain_half_words"] = kib * 512
        row[f"{name}_logical_tensor_elements"] = sizes[name]
    row.update(dict.fromkeys(TIMING_FIELDS))
    for level in ("sram", "dram"):
        for operand in "abc":
            row.update(dict.fromkeys(f"{level}_{operand}_{field}" for field in ACCESS_FIELDS))
    row["diagnostics"] = ""
    if status != "ok":
        row["diagnostics"] = f"See {path.name}/stderr.log"
        return row, [], []
    native = path / "native"
    compute, bw, detail = (single_record(native / name) for name in REPORTS)
    native_total = integer(compute["Total Cycles"])
    flags, operands_rows, gaps = [], [], []
    for memory in ("SRAM", "DRAM"):
        for operand, name, count_field in OPERANDS:
            stats, cycles, _ = trace_stats(native / "layer0" / f"{name}_{memory}_TRACE.csv")
            prefix = f"{memory.lower()}_{operand}"
            count = integer(detail[f"{memory} {count_field}"])
            hits = stats["trace_accesses"]
            unique = stats["unique_addresses"]
            offset = {"a": 0, "b": 10_000_000, "c": 20_000_000}[operand]
            in_range = stats["min_logical_address"] >= offset and stats["max_logical_address"] < offset + sizes[operand]
            record = dict(native_accesses=count, trace_accesses=hits, unique=unique,
                          expected_unique=sizes[operand], repeated=hits - unique,
                          amplification=hits / sizes[operand],
                          native_avg_words_per_cycle=bw[f"Avg {name} {memory} BW"],
                          peak_valid_elements_per_cycle=stats["peak_elements_per_cycle"],
                          valid_span_avg_elements_per_cycle=hits / (
                              stats["last_valid_cycle"] - stats["first_valid_cycle"] + 1),
                          first_valid_cycle=stats["first_valid_cycle"],
                          last_valid_cycle=stats["last_valid_cycle"], address_range_ok=in_range)
            operands_rows.append(metadata | {"memory": memory, "operand": operand.upper()} | record)
            row.update({f"{prefix}_{key}": value for key, value in record.items()})
            if count != hits:
                flags.append(f"{prefix}_native_minus_valid={count-hits}")
            if unique != sizes[operand] or not in_range:
                flags.append(f"{prefix}_footprint_mismatch")
            if prefix == "sram_c":
                if max(cycles) != native_total:
                    raise ValueError(f"Native cycle index disagrees with C trace: {path}")
                row["array_positive_gap_cycles"] = sum(max(0, b - a - 1) for a, b in zip(cycles, cycles[1:]))
                row["array_c_trace_not_strictly_increasing"] = sum(b <= a for a, b in zip(cycles, cycles[1:]))
                gaps = [dict(experiment=path.name, demand_index=i, previous_service_cycle=a,
                             next_service_cycle=b, gap_cycles=b - a - 1)
                        for i, (a, b) in enumerate(zip(cycles, cycles[1:]), 1) if b != a + 1]
    row.update(native_total_cycles=native_total, array_service_cycles=native_total + 1,
               native_prefetch_span=integer(compute["Total Cycles (incl. prefetch)"]),
               native_stall_cycles=integer(compute["Stall Cycles"]),
               effective_util_pct=100 * m * k * p / (64 * (native_total + 1)),
               native_mapping_efficiency_pct=compute["Mapping Efficiency %"],
               native_compute_util_pct=compute["Compute Util %"],
               output_after_array_cycles=row["dram_c_last_valid_cycle"] - native_total,
               prefetch_first_valid_cycle=min(row["dram_a_first_valid_cycle"], row["dram_b_first_valid_cycle"]),
               diagnostics=";".join(flags))
    return row, operands_rows, gaps


def main(source, out):
    validate_environment()
    suite = list(cases())
    if len({item.name for item in suite}) != len(suite):
        raise ValueError("Duplicate resource experiment ID")

    def execute(cfg):
        path, status = run_case(source, out, cfg)
        result = extract(path, cfg, status)
        print(f"{cfg.name}: {status} {result[0]['array_service_cycles']}", flush=True)
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        measured = list(pool.map(execute, suite))
    rows, ports, gaps = zip(*measured)
    for name, groups in (("bandwidth_comparison", ("bandwidth", "isolate")),
                         ("capacity_comparison", ("capacity", "capacity_calc", "drain"))):
        write_records(out / f"{name}.csv", [r for r in rows if r["family"] in groups])
    write_records(out / "residency_comparison.csv", [r for r in rows if r["status"] == "ok" and
                                                     ((r["M"], r["K"], r["P"]) in (SHARED[0], WIDE[0])) and
                                                     (r["point"] in ("calc", "sync1", "sync32", "a1", "b1"))])
    write_records(out / "port_accesses.csv", [r for group in ports for r in group])
    with (out / "sram_c_service_gaps.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("experiment", "demand_index", "previous_service_cycle",
                                                     "next_service_cycle", "gap_cycles"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(r for group in gaps for r in group)
    print(f"Executed {len(rows)} cases: {dict(Counter(r['status'] for r in rows))}")
    if any(r["status"] != "ok" for r in rows):
        raise SystemExit("At least one simulation failed; inspect the saved case logs.")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
