"""Synchronous, tagged OS and WS arrays and a reverse-shift WS loader."""

from collections import Counter
from dataclasses import dataclass


WIDTH = 18


def signed_wrap(value):
    sign = 1 << (WIDTH - 1)
    return ((value + sign) & ((sign << 1) - 1)) - sign


@dataclass(frozen=True)
class Job:
    a: tuple
    b: tuple
    epoch: int


@dataclass(frozen=True)
class Token:
    task: int
    epoch: int
    row: int
    col: int
    k: int
    value: int


def grid(n):
    return [[None] * n for _ in range(n)]


class Array:
    def __init__(self, n, jobs, flow):
        self.n, self.jobs, self.flow = n, jobs, flow
        self.east, self.south, self.weights, self.acc = (grid(n) for _ in range(4))
        self.traffic = Counter()
        self.macs = [set() for _ in jobs]
        self.resident_epoch = None

    def count(self, cycle_traffic, name):
        self.traffic[name] += 1
        cycle_traffic[name] += 1

    def load_step(self, task, row):
        """Read the old weight grid; each existing word moves at most one row."""
        n, job = self.n, self.jobs[task]
        assert not any(self.east[r][c] or self.south[r][c] for r in range(n) for c in range(n))
        moved = Counter()
        if row == n - 1:
            self.resident_epoch = None
            self.weights = grid(n)
        new = grid(n)
        for col in range(n):
            new[0][col] = Token(task, job.epoch, -1, col, row, job.b[row][col])
            self.count(moved, "b_boundary")
        for r in range(1, n):
            for col in range(n):
                new[r][col] = self.weights[r - 1][col]
                if new[r][col] is not None:
                    self.count(moved, "ws_weight_load_hop")
        self.weights = new
        if row == 0:
            for r in range(n):
                for col in range(n):
                    weight = new[r][col]
                    assert (weight.epoch, weight.k, weight.col, weight.value) == (
                        job.epoch, r, col, job.b[r][col])
            self.resident_epoch = job.epoch
        return moved

    def inject_a(self, cycle, row, starts):
        for task, start in starts.items():
            index = cycle - start - row
            if 0 <= index < self.n:
                job = self.jobs[task]
                i, k = (row, index) if self.flow == "os" else (index, row)
                yield Token(task, job.epoch, i, -1, k, job.a[i][k])

    def inject_b(self, cycle, col, starts):
        for task, start in starts.items():
            k = cycle - start - col
            if 0 <= k < self.n:
                job = self.jobs[task]
                yield Token(task, job.epoch, -1, col, k, job.b[k][col])

    def step(self, cycle, starts, clear=False):
        n = self.n
        if clear:
            assert self.flow == "os" and len(starts) == 1
            self.acc = grid(n)
        east, south = grid(n), grid(n)
        moved, active, results = Counter(), Counter(), []
        for row in range(n):
            for col in range(n):
                if col == 0:
                    pending = list(self.inject_a(cycle, row, starts))
                    assert len(pending) <= 1, "A input collision"
                    a = pending[0] if pending else None
                    if a is not None:
                        self.count(moved, "a_boundary")
                else:
                    a = self.east[row][col - 1]
                if self.flow == "os" and row == 0:
                    pending = list(self.inject_b(cycle, col, starts))
                    assert len(pending) <= 1, "B input collision"
                    b = pending[0] if pending else None
                    if b is not None:
                        self.count(moved, "b_boundary")
                else:
                    b = self.south[row - 1][col] if row else None
                if a is not None and col < n - 1:
                    east[row][col] = a
                    self.count(moved, "activation_hop")
                if self.flow == "os" and b is not None and row < n - 1:
                    south[row][col] = b
                    self.count(moved, "os_weight_hop")

                if a is None:
                    assert b is None, "Unpaired vertical operand"
                    continue
                task, epoch, i, k = a.task, a.epoch, a.row, a.k
                job = self.jobs[task]
                assert epoch == job.epoch and a.value == job.a[i][k]
                assert cycle == starts[task] + i + col + k
                if self.flow == "os":
                    assert row == i and b is not None
                    assert (b.task, b.epoch, b.col, b.k, b.value) == (
                        task, epoch, col, k, job.b[k][col]), "OS A/B pairing"
                    if k == 0:
                        assert self.acc[row][col] is None, "Old accumulator still owned"
                        prior = 0
                    else:
                        old = self.acc[row][col]
                        assert old is not None and (old.task, old.epoch, old.k) == (task, epoch, k - 1)
                        prior = old.value
                    value = signed_wrap(prior + a.value * b.value)
                    self.acc[row][col] = None if k == n - 1 else Token(task, epoch, i, col, k, value)
                else:
                    assert row == k and self.resident_epoch == epoch
                    weight = self.weights[row][col]
                    assert (weight.epoch, weight.k, weight.col, weight.value) == (
                        epoch, k, col, job.b[k][col])
                    if row == 0:
                        assert b is None
                        prior = 0
                    else:
                        assert b is not None and (b.task, b.epoch, b.row, b.col, b.k) == (
                            task, epoch, i, col, k - 1), "WS A/psum pairing"
                        prior = b.value
                    value = signed_wrap(prior + a.value * weight.value)
                    if row < n - 1:
                        south[row][col] = Token(task, epoch, i, col, k, value)
                        self.count(moved, "ws_psum_hop")

                identity = (i, col, k)
                assert identity not in self.macs[task], "Duplicate MAC"
                self.macs[task].add(identity)
                active[task] += 1
                if k == n - 1:
                    results.append((task, i, col, row, col, value))
        self.east, self.south = east, south
        return active, results, moved
