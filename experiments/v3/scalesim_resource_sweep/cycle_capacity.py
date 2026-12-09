"""Replay the existing result-buffer model and extend only its tile capacity."""

import csv
from itertools import pairwise
from pathlib import Path
import sys

from cycle_model import Scenario, Simulation
from run_experiments import comparison, save_traces, write_csv


def main(out):
    path = Path("reports/v3_cycle_model/comparison.csv")
    with path.open(newline="", encoding="utf-8") as stream:
        baseline = {r["experiment"]: r for r in csv.DictReader(stream)}
    rows, ownership = [], []
    for flow in ("os", "ws"):
        for tiles in (1, 2, 3, 4, 5):
            name = f"stream_{flow}_t{tiles}_r8"
            cfg = Scenario(name, flow, True, tiles=tiles, receive_rate=8, write_rate=8)
            sim = Simulation(cfg).run()
            row = comparison(sim)
            if tiles <= 3:
                assert all(str(value) == baseline[name][key] for key, value in row.items()
                           if value is not None), f"Baseline drift for {name}"
            starts = [t["core_start"] for t in sim.tasks]
            intervals = [b - a for a, b in pairwise(starts)]
            row.update(
                provenance="baseline_replay" if tiles <= 3 else "capacity_extension",
                max_start_interval=max(intervals), all_intervals_ii8=all(n == 8 for n in intervals),
                start_cycles=";".join(map(str, starts)), device_int18_capacity_bits=tiles * 64 * 18,
                device_int32_capacity_bits=tiles * 64 * 32, dma_int32_fifo_bits=cfg.fifo_depth * 32,
                max_ownership_cycles=max(t["ack"] - t["core_start"] + 1 for t in sim.tasks),
                max_simultaneously_owned=max(sum(t["core_start"] <= c["cycle"] <= t["ack"]
                                                  for t in sim.tasks) for c in sim.cycles),
            )
            assert row["max_simultaneously_owned"] <= tiles
            assert row["batch_status"] == "success" and row["mac_count"] == 4096
            for task in sim.tasks:
                t = task["core_start"]
                complete, handoff, ack = (task[k] for k in ("core_done", "result_handoff", "ack"))
                assert t <= complete < handoff < ack <= task["writeback_done"]
                ownership.append(dict(experiment=name, dataflow=flow.upper(), tiles=tiles,
                                      task=task["task_id"], reserved_at=t, core_done=complete,
                                      result_handoff=handoff, ack=ack, reusable_at=ack+1,
                                      writeback_done=task["writeback_done"],
                                      ownership_cycles=ack-t+1, completion_to_handoff=handoff-complete))
            rows.append(row)
            save_traces(out / name, sim)
            print(f"{name}: total={row['total_cycles']} intervals={intervals}")
    write_csv(out / "comparison.csv", rows)
    write_csv(out / "ownership_timeline.csv", ownership)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
