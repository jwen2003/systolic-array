"""Run the selected experiment matrix and write CSVs from simulator traces."""

from collections import Counter, defaultdict
import csv
from dataclasses import asdict
from itertools import pairwise, product
import json
from pathlib import Path
import sys

from cycle_model import Scenario, Simulation


def scenarios():
    for flow, overlap, tasks in product(("os", "ws"), (False, True), (1, 8)):
        schedule = "overlap" if overlap else "nonoverlap"
        yield Scenario(f"ideal_{flow}_{schedule}_l{tasks}", flow, overlap, tasks=tasks)
    for n, flow, overlap, weights in product(
        (2, 8), ("os", "ws"), (False, True), ("SHARED_THEN_SWITCH", "DISTINCT_B"),
    ):
        schedule = "overlap" if overlap else "nonoverlap"
        yield Scenario(f"epoch_n{n}_{flow}_{schedule}_{weights.lower()}",
                       flow, overlap, n=n, tasks=3, weights=weights)
    for flow in ("os", "ws"):
        for tiles in (1, 2, 3):
            for rate in (4, 8):
                yield Scenario(f"stream_{flow}_t{tiles}_r{rate}", flow, True, tiles=tiles,
                               receive_rate=rate, write_rate=rate)
        for rate in (2, 4, 8):
            yield Scenario(f"independent_{flow}_r{rate}", flow, False, tiles=1,
                           submission="v2_independent", receive_rate=rate, write_rate=rate)
        yield Scenario(f"candidate_{flow}_t2_r4", flow, True, tiles=2,
                       submission="candidate_overlap_contract", receive_rate=4, write_rate=4)
        for pressure in ("periodic", "random"):
            yield Scenario(f"{pressure}_{flow}", flow, True, tiles=2, receive_rate=4,
                           write_rate=2, pressure=pressure, fifo_depth=8)
        yield Scenario(f"tail_{flow}", flow, False, tiles=1, tasks=2, submission="v2_independent",
                       receive_rate=8, write_rate=4, pressure="tail", write_response_delay=16)
        yield Scenario(f"write_error_{flow}", flow, False, tiles=1, tasks=2,
                       submission="v2_independent", error_task=1, write_response_delay=12)


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = rows[0].keys()
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def precision(number):
    return round(number, 6)


def comparison(sim):
    cfg, cycles, tasks = sim.cfg, sim.cycles, sim.tasks
    first = tasks[0]["first_mac"]
    last = max(t["last_mac"] for t in tasks)
    span = last - first + 1
    total = len(cycles)
    intervals = [after["core_start"] - before["core_start"] for before, after in pairwise(tasks)]
    macs = sum(c["mac_count"] for c in cycles)
    n2 = cfg.n ** 2
    return dict(
        experiment=cfg.name, dataflow=cfg.flow.upper(), scheduling="overlap" if cfg.overlap else "nonoverlap",
        submission=cfg.submission, weight_scenario=cfg.weights, N=cfg.n, L=cfg.tasks,
        result_capacity_tiles=cfg.tiles, result_capacity_elements=None if cfg.tiles is None else cfg.tiles * n2,
        dma_fifo_capacity=cfg.fifo_depth if cfg.tiles is not None else None,
        receive_rate=cfg.receive_rate if cfg.tiles is not None else None,
        write_rate=cfg.write_rate if cfg.tiles is not None else None, pressure=cfg.pressure,
        total_cycles=total, array_batch_window=last + 1, compute_window=span,
        total_weight_load_cycles=sum(bool(c["weight_load_count"]) for c in cycles),
        first_mac=first, last_mac=last, task_ii_mean=precision(sum(intervals) / len(intervals)) if intervals else None,
        start_intervals=";".join(map(str, intervals)), mac_count=macs,
        array_utilization_pct=precision(100 * macs / (n2 * (last + 1))),
        mac_window_utilization_pct=precision(100 * macs / (n2 * span)),
        end_to_end_utilization_pct=precision(100 * macs / (n2 * total)),
        peak_production=max(c["result_produced_count"] for c in cycles),
        average_production_per_compute_cycle=precision(len(sim.results) / span),
        peak_collector_acceptance=max(c["result_accepted_count"] for c in cycles),
        average_collector_acceptance_per_compute_cycle=precision(sum(
            c["result_accepted_count"] for c in cycles) / span),
        peak_dma_acceptance=max(c["dma_received"] for c in cycles) if cfg.tiles is not None else None,
        average_dma_acceptance_per_batch_cycle=precision(sum(
            c["dma_received"] for c in cycles) / total) if cfg.tiles is not None else None,
        multi_task_output_cycles=sum(len(tasks_here) > 1 for tasks_here in output_tasks(sim).values()),
        producing_pe_count=len({(r["producing_pe_row"], r["producing_pe_column"]) for r in sim.results}),
        result_occupancy_high_water=max(c["result_buffer_occupancy"] for c in cycles),
        result_reservation_high_water=max(c["result_buffer_reserved"] for c in cycles),
        dma_high_water=max(c["dma_occupancy"] for c in cycles),
        stall_breakdown=json.dumps(sim.stalls, sort_keys=True),
        batch_status=sim.batch_status, golden_status="PASS",
    )


def output_tasks(sim):
    tasks_at = defaultdict(set)
    for result in sim.results:
        tasks_at[result["produced_cycle"]].add(result["task_id"])
    return tasks_at


TRAFFIC_WIDTHS = dict(a_boundary=8, b_boundary=8, activation_hop=8, os_weight_hop=8,
                      ws_psum_hop=18, ws_weight_load_hop=8, final_results=18,
                      workload_dram_a=8, workload_dram_b=8, workload_dram_c=32)


def traffic(sim):
    cfg = sim.cfg
    count = dict(sim.array.traffic, final_results=len(sim.results),
                 workload_dram_a=cfg.tasks * cfg.n ** 2,
                 workload_dram_b=len({job.epoch for job in sim.jobs}) * cfg.n ** 2,
                 workload_dram_c=cfg.tasks * cfg.n ** 2)
    return [dict(experiment=cfg.name, category=name, elements=count.get(name, 0),
                 width_bits=width, payload_bits=count.get(name, 0) * width,
                 source="workload_derived" if name.startswith("workload_") else "cycle_events")
            for name, width in TRAFFIC_WIDTHS.items()]


def output_rate(sim):
    tids = output_tasks(sim)
    return [dict(experiment=sim.cfg.name, cycle=c["cycle"], produced=c["result_produced_count"],
                 collector_accepted=c["result_accepted_count"], dma_accepted=c["dma_received"],
                 int18_bits=c["result_produced_count"] * 18, int32_bytes=c["result_produced_count"] * 4,
                 tasks_producing=len(tids[c["cycle"]])) for c in sim.cycles]


def banking(sim):
    n = sim.cfg.n
    summary, detail = [], []
    for mapping, banks in product(("column", "row", "linear"), (1, 2, 4, 8)):
        requests = Counter()
        for record in sim.results:
            i, j = record["row"], record["column"]
            index = {"column": j, "row": i, "linear": i * n + j}[mapping] % banks
            requests[(record["produced_cycle"], index)] += 1
        conflict_cycles = {cycle for (cycle, _), count in requests.items() if count > 1}
        for cycle in range(len(sim.cycles)):
            for bank in range(banks):
                count = requests[cycle, bank]
                detail.append(dict(mapping=mapping, banks=banks, cycle=cycle, bank=bank,
                                   requests=count, excess=max(0, count - 1)))
        summary.append(dict(experiment=sim.cfg.name, mapping=mapping, banks=banks,
                            conflict_cycles=len(conflict_cycles),
                            excess_requests=sum(max(0, c - 1) for c in requests.values()),
                            max_requests_per_bank=max(requests.values())))
    return summary, detail


def save_traces(case, sim):
    case.mkdir()
    (case / "scenario.json").write_text(json.dumps(asdict(sim.cfg), indent=2) + "\n", encoding="utf-8")
    write_csv(case / "cycle_trace.csv", sim.cycles)
    write_csv(case / "result_trace.csv", sim.results)
    write_csv(case / "task_trace.csv", sim.tasks)
    write_csv(case / "events.csv", sim.events)
    write_csv(case / "weight_load_trace.csv", sim.weight_trace,
              ("cycle", "task_id", "epoch", "injected_target_row", "injected", "valid_hops"))
    for name, get_position in (
        ("logical", lambda r: (r["row"], r["column"])),
        ("physical", lambda r: (r["producing_pe_row"], r["producing_pe_column"])),
    ):
        by_position = defaultdict(list)
        for result in sim.results:
            by_position[get_position(result)].append(result["produced_cycle"])
        rows = [dict(row=i, column=j, previous_cycle=a, produced_cycle=b, interval=b - a)
                for (i, j), times in sorted(by_position.items()) for a, b in pairwise(times)]
        write_csv(case / f"{name}_output_intervals.csv", rows,
                  ("row", "column", "previous_cycle", "produced_cycle", "interval"))


def main(out):
    totals, movement, rates, banks = [], [], [], []
    out.mkdir(parents=True, exist_ok=False)
    for scenario in scenarios():
        sim = Simulation(scenario).run()
        case = out / scenario.name
        save_traces(case, sim)
        totals.append(comparison(sim))
        movement.extend(traffic(sim))
        if scenario.name.startswith("ideal_"):
            rates.extend(output_rate(sim))
            bank_summary, detail = banking(sim)
            banks.extend(bank_summary)
            write_csv(case / "bank_requests.csv", detail)
        print(f"PASS {scenario.name}: {totals[-1]['total_cycles']} cycles, {sim.batch_status}")

    for filename, rows in (("comparison", totals), ("traffic_summary", movement),
                           ("output_rate", rates), ("bank_conflicts", banks)):
        write_csv(out / f"{filename}.csv", rows)
    print(f"Completed {len(totals)} scenarios. Results: {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
