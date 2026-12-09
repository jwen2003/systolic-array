"""Independent checks for arithmetic, schedules and finite state ownership."""

from collections import Counter
from itertools import product
import unittest

from cycle_model import Scenario, Simulation
from run_experiments import banking, comparison, scenarios


class CycleModelTests(unittest.TestCase):
    def test_signed_patterns_and_mac_count(self):
        for n, pattern, flow, overlap in product(
            (1, 2, 4, 8), ("zero", "one", "alternating", "max", "min", "random"),
            ("os", "ws"), (False, True),
        ):
            with self.subTest(n=n, pattern=pattern, flow=flow, overlap=overlap):
                sim = Simulation(Scenario("patterns", flow, overlap, n=n, tasks=2,
                                          pattern=pattern)).run()
                self.assertEqual(len(sim.results), 2 * n ** 2)
                self.assertEqual([len(macs) for macs in sim.array.macs], [n ** 3] * 2)
                if n == 8 and pattern == "min":
                    self.assertEqual({r["value"] for r in sim.results}, {-131072})
                elif pattern in ("zero", "one"):
                    self.assertEqual({r["value"] for r in sim.results}, {0 if pattern == "zero" else n})

    def test_ideal_cycles_and_output(self):
        windows = {("os", False): 176, ("os", True): 78,
                   ("ws", False): 184, ("ws", True): 86}
        batch_profiles = {}
        for (flow, overlap), expected in windows.items():
            sim = Simulation(Scenario("batch", flow, overlap)).run()
            self.assertEqual(len(sim.cycles), expected)
            one = Simulation(Scenario("single", flow, overlap, tasks=1)).run()
            counts = [c["result_produced_count"] for c in one.cycles[one.tasks[0]["core_start"]:]]
            self.assertEqual(counts, [0] * 7 + list(range(1, 9)) + list(range(7, 0, -1)))
            self.assertEqual(comparison(sim)["task_ii_mean"], 8 if overlap else 22)
            batch_profiles.setdefault(overlap, []).append(
                [c["result_produced_count"] for c in sim.cycles[sim.tasks[0]["core_start"]:]])
            producers = {(r["producing_pe_row"], r["producing_pe_column"]) for r in sim.results}
            self.assertEqual(len(producers), 64 if flow == "os" else 8)
            self.assertEqual({row for row, _ in producers}, set(range(8)) if flow == "os" else {7})
        for os_profile, ws_profile in batch_profiles.values():
            self.assertEqual(os_profile, ws_profile)

    def test_weight_epochs_and_traffic(self):
        for n, (weights, expected_loads) in product((2, 8), (
            ("SHARED_THEN_SWITCH", 2), ("DISTINCT_B", 3),
        )):
            with self.subTest(n=n, weights=weights):
                sim = Simulation(Scenario("epoch", "ws", True, n=n, tasks=3, weights=weights)).run()
                self.assertEqual(len(sim.weight_trace), expected_loads * n)
                self.assertEqual(sim.array.traffic["ws_weight_load_hop"],
                                 expected_loads * n * n * (n - 1) // 2)
                for task in sim.tasks[1:]:
                    if task["weight_load_begin"] is not None:
                        self.assertGreater(task["weight_load_begin"],
                                           sim.tasks[task["task_id"] - 1]["last_mac"])
        for flow, vertical, boundary in (("os", "os_weight_hop", 512), ("ws", "ws_psum_hop", 64)):
            sim = Simulation(Scenario("traffic", flow, True)).run()
            self.assertEqual(sim.array.traffic[vertical], 3584)
            self.assertEqual(sim.array.traffic["activation_hop"], 3584)
            self.assertEqual(sim.array.traffic["b_boundary"], boundary)

    def test_banking_counts_from_actual_requests(self):
        for flow in ("os", "ws"):
            sim = Simulation(Scenario("banking", flow, True)).run()
            summary, detail = banking(sim)
            self.assertEqual(sum(row["requests"] for row in detail), 512 * 12)
            for row in summary:
                if row["banks"] == 8:
                    self.assertEqual(row["excess_requests"], 0)
                else:
                    self.assertGreater(row["excess_requests"], 0)

    def test_directed_tail_and_error(self):
        selected = [cfg for cfg in scenarios() if cfg.name.startswith(("tail_", "write_error_"))]
        for cfg in selected:
            with self.subTest(scenario=cfg.name):
                sim = Simulation(cfg).run()
                if cfg.pressure == "tail":
                    first, second = sim.tasks
                    blocked = [c["cycle"] for c in sim.cycles
                               if "directed_tail_receiver" in c["stall_reason"]]
                    self.assertEqual(len(blocked), 4)
                    self.assertLess(max(blocked), first["result_handoff"])
                    self.assertEqual(first["ack"], first["result_handoff"] + 1)
                    self.assertGreater(second["core_start"], first["ack"])
                    self.assertLess(second["core_start"], first["writeback_done"])
                    self.assertEqual(sim.batch_status, "success")
                else:
                    failed = sim.tasks[cfg.error_task]
                    self.assertEqual(failed["writeback_done"], failed["error"])
                    self.assertIsNone(failed["completion"])
                    self.assertEqual(sim.batch_status, "error")
                    self.assertFalse(any(e["event"] == "batch_success" for e in sim.events))

    def test_finite_capacity_and_seed_reproducibility(self):
        for flow in ("os", "ws"):
            cfg = next(c for c in scenarios() if c.name == f"random_{flow}")
            first, second = Simulation(cfg).run(), Simulation(cfg).run()
            for name in ("cycles", "tasks", "results", "events"):
                self.assertEqual(getattr(first, name), getattr(second, name))
            self.assertGreater(first.stalls["random_receiver"], 0)
            self.assertGreater(first.stalls["dma_fifo_full"], 0)
            self.assertGreater(first.stalls["result_capacity"], 0)
            self.assertLessEqual(max(c["result_buffer_reserved"] for c in first.cycles), 128)
            self.assertLessEqual(max(c["dma_occupancy"] for c in first.cycles), 8)
            self.assertEqual(Counter(r["task_id"] for r in first.results), dict.fromkeys(range(8), 64))
