"""Run the tagged array with tile reservations and an optional DMA consumer."""

from collections import Counter, deque
from dataclasses import dataclass, field
import random

from array_model import Array, Job, WIDTH

if not __debug__:
    raise RuntimeError("The model requires enabled Python assertions")


@dataclass(frozen=True)
class Scenario:
    name: str
    flow: str
    overlap: bool
    n: int = 8
    tasks: int = 8
    weights: str = "SHARED_B"
    submission: str = "continuous_stream"
    tiles: int | None = None
    receive_rate: int = 8
    write_rate: int = 8
    fifo_depth: int = 16
    write_response_delay: int = 2
    pressure: str = "none"
    seed: int = 37
    error_task: int | None = None
    pattern: str = "random"


@dataclass
class Slot:
    task: int
    state: str = "RESERVED_FILLING"
    words: dict = field(default_factory=dict)
    sent: int = 0


def workload(cfg):
    rng = random.Random(cfg.seed)
    n = cfg.n
    epochs = {"SHARED_B": [0] * cfg.tasks, "DISTINCT_B": list(range(cfg.tasks)),
              "SHARED_THEN_SWITCH": [0, 0, 1]}
    selected = epochs[cfg.weights]
    assert len(selected) == cfg.tasks

    def matrix():
        def element(i, j):
            if cfg.pattern == "random":
                return rng.randrange(-128, 128)
            if cfg.pattern == "alternating":
                return 127 if (i + j) % 2 == 0 else -128
            return {"zero": 0, "one": 1, "max": 127, "min": -128}[cfg.pattern]

        return tuple(tuple(element(i, j) for j in range(n)) for i in range(n))

    weights = {epoch: matrix() for epoch in sorted(set(selected))}
    return [Job(matrix(), weights[epoch], epoch) for epoch in selected]


def golden(job, n):
    reference = {}
    for i in range(n):
        for j in range(n):
            exact = sum(a * b for a, b in zip(job.a[i], (row[j] for row in job.b)))
            residue = exact % 262144
            reference[i, j] = residue if residue < 131072 else residue - 262144
    return reference


class Simulation:
    def __init__(self, cfg):
        assert cfg.n in (1, 2, 4, 8) and cfg.tasks > 0
        assert cfg.flow in ("os", "ws")
        assert cfg.submission in ("continuous_stream", "v2_independent",
                                  "candidate_overlap_contract")
        assert cfg.submission != "v2_independent" or (cfg.tiles == 1 and not cfg.overlap)
        assert cfg.tiles is None or cfg.tiles > 0
        assert min(cfg.receive_rate, cfg.write_rate, cfg.fifo_depth, cfg.write_response_delay) > 0
        assert cfg.pressure in ("none", "periodic", "random", "tail")
        self.cfg = cfg
        self.jobs = workload(cfg)
        self.reference = [golden(job, cfg.n) for job in self.jobs]
        self.array = Array(cfg.n, self.jobs, cfg.flow)
        self.last_mac_seen = [None] * cfg.tasks
        self.capacity = cfg.tasks if cfg.tiles is None else cfg.tiles
        self.words = cfg.n ** 2
        self.slots, self.active = {}, {}
        self.results, self.cycles, self.events, self.weight_trace = [], [], [], []
        event_fields = ("command_accept", "weight_load_begin", "weight_load_end", "core_start",
                        "first_mac", "last_mac", "first_result", "last_result", "core_done",
                        "result_handoff", "ack", "writeback_done", "completion", "error")
        self.tasks = [dict(task_id=i, weight_epoch=job.epoch,
                           **dict.fromkeys(event_fields))
                      for i, job in enumerate(self.jobs)]
        self.next_task, self.loading = 0, None
        self.batch_status = "not_applicable"
        self.fifo = deque()
        self.memory = [{} for _ in self.jobs]
        self.provisional = {}
        self.write_task, self.response = None, None
        self.ack_pending = None
        self.tail_blocked = Counter()
        self.rng = random.Random(cfg.seed)
        self.stalls = Counter()

    def event(self, cycle, task, name):
        assert self.tasks[task][name] is None
        self.tasks[task][name] = cycle
        self.events.append(dict(cycle=cycle, task_id=task, event=name))

    def start_reason(self, cycle):
        cfg = self.cfg
        if cfg.submission == "v2_independent" and self.slots:
            return "v2_owner_busy"
        if len(self.slots) == self.capacity:
            return "result_capacity"
        if not cfg.overlap and self.active:
            return "core_busy"
        if self.next_task:
            if cycle - self.tasks[self.next_task - 1]["core_start"] < cfg.n:
                return "injection_interval"
        return ""

    def issue(self, cycle):
        cfg = self.cfg
        empty = Counter()
        if self.next_task == cfg.tasks:
            return False, empty, "", None
        task = self.next_task
        if self.loading is None:
            reason = self.start_reason(cycle)
            if reason:
                return False, empty, reason, None
            if cfg.flow == "ws" and self.array.resident_epoch != self.jobs[task].epoch:
                if self.active:
                    return False, empty, "weight_epoch_busy", None
                self.event(cycle, task, "weight_load_begin")
                self.loading = cfg.n - 1
        if self.loading is not None:
            row = self.loading
            moved = self.array.load_step(task, row)
            self.weight_trace.append(dict(cycle=cycle, task_id=task, epoch=self.jobs[task].epoch,
                                          injected_target_row=row, injected=moved["b_boundary"],
                                          valid_hops=moved["ws_weight_load_hop"]))
            if row == 0:
                self.event(cycle, task, "weight_load_end")
                self.loading = None
            else:
                self.loading -= 1
            return False, moved, "weight_load", row
        self.next_task += 1
        self.slots[task] = Slot(task)
        self.active[task] = cycle
        if cfg.submission != "continuous_stream":
            self.event(cycle, task, "command_accept")
        self.event(cycle, task, "core_start")
        return True, empty, "", None

    def store_results(self, cycle, generated):
        for task, i, j, pe_row, pe_col, value in generated:
            slot = self.slots[task]
            assert slot.state == "RESERVED_FILLING" and (i, j) not in slot.words
            assert value == self.reference[task][i, j], "Golden mismatch"
            if not slot.words:
                self.event(cycle, task, "first_result")
            record = dict(task_id=task, weight_epoch=self.jobs[task].epoch, row=i, column=j,
                          producing_pe_row=pe_row, producing_pe_column=pe_col, value=value,
                          result_width_bits=WIDTH, host_container_bits=32, produced_cycle=cycle,
                          accepted_cycle=cycle, dma_accepted_cycle=None)
            slot.words[i, j] = record
            self.results.append(record)
            if len(slot.words) == self.words:
                slot.state = "COMPLETE"
                assert len(self.array.macs[task]) == self.cfg.n ** 3
                for name in ("last_result", "last_mac", "core_done"):
                    self.event(cycle, task, name)
                del self.active[task]

    def dma_step(self, cycle, fifo_credit, ready_slot):
        cfg = self.cfg
        reasons = []
        # Use an absolute-cycle readiness calendar, independent of DUT activity.
        random_blocked = cfg.pressure == "random" and self.rng.random() < 0.45 and cycle % 7 != 0
        write_count = 0
        if self.response is not None:
            task, due = self.response
            if cycle == due:
                self.event(cycle, task, "writeback_done")
                assert self.tasks[task]["ack"] is not None
                if cfg.error_task == task:
                    self.event(cycle, task, "error")
                else:
                    assert self.provisional == self.reference[task]
                    self.memory[task] = self.provisional
                    self.event(cycle, task, "completion")
                self.response, self.write_task, self.provisional = None, None, {}
            elif self.fifo:
                reasons.append("write_response_pending")
        elif self.fifo:
            task = self.fifo[0]["task_id"]
            assert self.write_task in (None, task)
            self.write_task = task
            while self.fifo and self.fifo[0]["task_id"] == task and write_count < cfg.write_rate:
                row = self.fifo.popleft()
                coord = row["row"], row["column"]
                assert coord not in self.provisional
                self.provisional[coord] = row["value"]
                write_count += 1
            if len(self.provisional) == self.words:
                self.response = task, cycle + cfg.write_response_delay

        if ready_slot is None:
            return 0, write_count, reasons
        slot = ready_slot
        if fifo_credit == 0:
            reasons.append("dma_fifo_full")
        if cfg.pressure == "periodic" and cycle % 5 in (2, 3):
            reasons.append("periodic_receiver")
            return 0, write_count, reasons
        if random_blocked:
            reasons.append("random_receiver")
            return 0, write_count, reasons
        remaining = self.words - slot.sent
        count = min(cfg.receive_rate, remaining, fifo_credit)
        if cfg.pressure == "tail" and slot.task == 0 and count == remaining:
            if remaining > 1:
                count -= 1
            elif self.tail_blocked[slot.task] < 4:
                self.tail_blocked[slot.task] += 1
                reasons.append("directed_tail_receiver")
                return 0, write_count, reasons
        for index in range(slot.sent, slot.sent + count):
            record = slot.words[divmod(index, cfg.n)]
            assert record["dma_accepted_cycle"] is None and cycle > record["accepted_cycle"]
            record["dma_accepted_cycle"] = cycle
            self.fifo.append(record)
        if count:
            slot.state = "HANDOFF_IN_PROGRESS"
        slot.sent += count
        if slot.sent == self.words:
            assert self.ack_pending is None
            slot.state = "HANDOFF_COMPLETE"
            self.event(cycle, slot.task, "result_handoff")
            self.ack_pending = slot.task
        return count, write_count, reasons

    def run(self):
        cfg = self.cfg
        for cycle in range(20_000):
            # Only pre-edge completed tiles and FIFO credits can feed DMA.
            ready_slot = next((slot for slot in self.slots.values()
                               if slot.state in ("COMPLETE", "HANDOFF_IN_PROGRESS")), None)
            ack = self.ack_pending
            self.ack_pending = None
            credit = cfg.fifo_depth - len(self.fifo)
            issued, moved, reason, load = self.issue(cycle)
            if reason:
                self.stalls[reason] += 1
            if ack is not None:
                assert self.slots[ack].state == "HANDOFF_COMPLETE"
                self.event(cycle, ack, "ack")
                del self.slots[ack]
            active, generated = Counter(), []
            if load is None:
                active, generated, moved = self.array.step(
                    cycle, self.active, clear=issued and not cfg.overlap and cfg.flow == "os")
            for task in active:
                self.last_mac_seen[task] = cycle
                if self.tasks[task]["first_mac"] is None:
                    self.event(cycle, task, "first_mac")
            self.store_results(cycle, generated)
            occupied = sum(len(slot.words) for slot in self.slots.values())
            unread = sum(len(slot.words) - slot.sent for slot in self.slots.values())
            reserved = len(self.slots) * self.words
            assert 0 <= unread <= occupied <= reserved <= self.capacity * self.words
            if cfg.tiles is None:
                self.slots = {task: slot for task, slot in self.slots.items()
                              if slot.state != "COMPLETE"}
                received, written, dma_reasons = 0, 0, []
            else:
                received, written, dma_reasons = self.dma_step(cycle, credit, ready_slot)
                self.stalls.update(dma_reasons)
            assert len(self.fifo) <= cfg.fifo_depth
            mac_count = sum(active.values())
            assert mac_count <= self.words
            self.cycles.append(dict(
                cycle=cycle, active_pe_count=mac_count, mac_count=mac_count,
                weight_load_count=moved["b_boundary"] if load is not None else 0,
                weight_load_target_row=load, activation_hops=moved["activation_hop"],
                os_weight_hops=moved["os_weight_hop"], ws_psum_hops=moved["ws_psum_hop"],
                ws_weight_load_hops=moved["ws_weight_load_hop"],
                a_boundary_elements=moved["a_boundary"], b_boundary_elements=moved["b_boundary"],
                result_produced_count=len(generated), result_accepted_count=len(generated),
                dma_received=received, memory_written=written,
                result_buffer_occupancy=occupied, result_buffer_unread=unread,
                result_buffer_reserved=reserved,
                end_result_buffer_occupancy=sum(len(s.words) for s in self.slots.values()),
                end_result_buffer_unread=sum(len(s.words) - s.sent for s in self.slots.values()),
                end_result_buffer_reserved=len(self.slots) * self.words,
                dma_occupancy=len(self.fifo),
                buffer_states=";".join(f"{i}:{s.state}" for i, s in self.slots.items()),
                stall_reason=";".join(filter(None, [reason, *dma_reasons])),
            ))
            if self.next_task == cfg.tasks and not self.active and not self.slots and not self.fifo:
                if self.response is None and self.write_task is None:
                    break
        else:
            raise TimeoutError(f"Simulation did not drain: {cfg.name}")
        self.audit()
        if cfg.tiles is not None:
            self.batch_status = "error" if any(t["error"] is not None for t in self.tasks) else "success"
            self.events.append(dict(cycle=self.cycles[-1]["cycle"], task_id=None,
                                    event=f"batch_{self.batch_status}"))
        return self

    def audit(self):
        cfg = self.cfg
        assert len(self.results) == cfg.tasks * self.words
        assert all(len(macs) == cfg.n ** 3 for macs in self.array.macs)
        for task, record in enumerate(self.tasks):
            assert record["last_mac"] == self.last_mac_seen[task]
            if cfg.tiles is None:
                assert record["completion"] is None and record["result_handoff"] is None
                continue
            assert record["last_mac"] < record["result_handoff"] < record["ack"] <= record["writeback_done"]
            if cfg.submission == "v2_independent" and task:
                assert self.tasks[task - 1]["ack"] < record["command_accept"]
            if task == cfg.error_task:
                assert record["error"] is not None and record["completion"] is None and not self.memory[task]
            else:
                assert self.memory[task] == self.reference[task] and record["completion"] is not None
