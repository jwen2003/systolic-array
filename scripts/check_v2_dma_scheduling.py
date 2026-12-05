"""Check cycle and ownership invariants in the DMA scheduling experiment."""

import csv
import sys
from itertools import zip_longest
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def check_run(directory, words=1024):
    summary, = rows(directory / "writeback_summary.csv")
    trace = rows(directory / "writeback_events.csv")
    rtl = rows(directory / "events.csv")
    by_event = {}
    for row in trace + rtl:
        by_event.setdefault(row["event"], []).append(row)

    def cycles(event):
        return [int(row["cycle"]) for row in by_event.get(event, [])]

    starts, acks, ack_bs = map(cycles, ("START_ACCEPT", "ACK_ACCEPT", "ACK_B"))
    lasts = cycles("RESULT_LAST_RESPONSE")
    require(len(starts) == len(acks) == len(lasts) == len(ack_bs) == 20,
            f"{directory.name}: incomplete Device transaction sequence")
    pushes = by_event["C_FIFO_PUSH"]
    require(len(pushes) == 20 * words, f"{directory.name}: wrong C count")
    for op, (start, last, ack, ack_b) in enumerate(zip(starts, lasts, acks, ack_bs)):
        require(start < last < ack < ack_b, f"{directory.name}: early ACK for {op}")
        last_push = pushes[words * (op + 1) - 1]
        require(int(last_push["cycle"]) == last and int(last_push["index"]) == words-1,
                f"{directory.name}: wrong operation tail")
        if op < 19:
            require(ack_b + int(summary["wait"]) < starts[op+1],
                    f"{directory.name}: START did not wait for ACK B/gap")
            require(cycles("INPUT_COMPLETE")[op+1] < starts[op+1],
                    f"{directory.name}: START before bank ready")

    depth, period, delay, extra = (int(summary[key]) for key in
                                   ("fifo_depth", "w_period", "b_delay", "final_extra"))
    require(max(int(row["fifo"]) for row in trace) == int(summary["fifo_peak"]) <= depth,
            f"{directory.name}: FIFO overflow")
    require(len(cycles("C_FIFO_BLOCK")) == int(summary["r_blocked"]),
            f"{directory.name}: incorrect stall count")
    require(all(int(row["fifo"]) == depth for row in by_event.get("C_FIFO_BLOCK", [])),
            f"{directory.name}: blocked without a full FIFO")
    aws, ws, bs = map(cycles, ("MEM_AW", "MEM_W", "MEM_B"))
    burst_count = 20 * ((words + 15) // 16)
    require(len(aws) == len(bs) == burst_count and len(ws) == 20*words,
            f"{directory.name}: incomplete writeback")
    offset = 0
    for tx, (aw, b) in enumerate(zip(aws, bs)):
        count = min(16, words - offset % words)
        beats = ws[offset:offset+count]
        offset += count
        require(int(by_event["MEM_AW"][tx]["count"]) == count, f"{directory.name}: wrong AW length")
        expect_delay = delay + (extra if tx == burst_count-1 else 0)
        require(aw < beats[0] and beats[-1] + expect_delay == b and
                all(edge % period == 0 for edge in beats) and
                all(left < right for left, right in zip(beats, beats[1:])) and
                (tx == 0 or bs[tx-1] < aw), f"{directory.name}: incorrect memory timing")

    responses = [int(row["resp"]) for row in by_event["MEM_B"]]
    submit, = cycles("BATCH_SUBMIT")
    if summary["status"] == "PASS":
        require(responses == [0]*burst_count and cycles("BATCH_COMPLETE") == [max(bs[-1], ack_bs[-1])]
                and int(summary["total_cycles"]) == bs[-1]-submit,
                f"{directory.name}: early or incorrect batch completion")
    else:
        require(summary["status"] == "SLVERR" and responses == [0]*(burst_count-1) + [2] and
                cycles("BATCH_FAILED") == [bs[-1]] and not cycles("BATCH_COMPLETE") and
                not summary["final_b"] and not summary["total_cycles"],
                f"{directory.name}: failed batch incorrectly reported success")
    return summary, by_event


def check_baseline(root, n=32, k=32, expected=24434):
    base = root / "baseline"
    summary, = rows(base / "summary.csv")
    baseline = int(summary["first_aw_to_last_ack"])
    baseline_events = rows(base / "events.csv")
    first_aw = next(int(row["cycle"]) for row in baseline_events if row["event"] == "BURST_AW_ACCEPT")
    acks = [int(row["cycle"]) for row in baseline_events if row["event"] == "ACK_ACCEPT"]
    require(len(acks) == 20 and acks[-1] - first_aw + 1 == baseline, "incorrect legacy boundary")
    require((int(summary["N"]), int(summary["K"])) == (n,k), "incorrect baseline shape")
    if baseline != expected:
        historical = (Path(__file__).resolve().parents[1] / "build/v2_dual_bank_c_burst_read" /
                      f"n{n}_k{k}/burst_read")
        for name in ("events.csv", "c_burst_events.csv"):
            if (historical / name).exists():
                for old, new in zip_longest(rows(historical / name), rows(base / name)):
                    if old != new:
                        print(f"{name} first differing event: historical={old} current={new}")
                        break
            else:
                print(f"Historical {name} unavailable for first-event comparison")
        print(f"Historical baseline {expected}, current baseline {baseline}")
    else:
        print(f"Legacy N{n}/K{k} replay: golden PASS and {baseline} cycles")


def check_zero_gap(root):
    for period in (1, 2):
        for name in ("events.csv", "c_burst_events.csv", "writeback_events.csv", "tasks.csv"):
            require((root / f"p{period}_dma" / name).read_bytes() ==
                    (root / f"p{period}_host0" / name).read_bytes(),
                    f"period {period}: host0 and DMA diverged in {name}")
        dma, = rows(root / f"p{period}_dma" / "writeback_summary.csv")
        host, = rows(root / f"p{period}_host0" / "writeback_summary.csv")
        require(dma["total_cycles"] == host["total_cycles"], f"period {period}: different total cycles")


def main(root):
    check_baseline(root)

    names = [f"p{p}_{mode}" for p in (1, 2) for mode in ("dma", "host0", "host8", "host32")]
    names += ["tail_full", "tail_buffered", "final_delayed", "final_slverr"]
    runs = {name: check_run(root / name) for name in names}
    check_zero_gap(root)
    require(int(runs["p2_dma"][0]["r_blocked"]) > 0, "period 2 scan never backpressured C")

    full = runs["tail_full"][1]
    buffered = runs["tail_buffered"][1]
    last0 = int(full["RESULT_LAST_RESPONSE"][0]["cycle"])
    blocks = [int(row["cycle"]) for row in full["C_FIFO_BLOCK"]
              if row["operation"] == "0" and row["index"] == "1023"]
    require(blocks and blocks[-1] < last0 < int(full["ACK_ACCEPT"][0]["cycle"]) <
            int(full["START_ACCEPT"][1]["cycle"]), "full FIFO did not hold the operation tail")
    require(not any(row["operation"] == "0" and row["index"] == "1023"
                    for row in buffered.get("C_FIFO_BLOCK", [])) and
            int(buffered["START_ACCEPT"][1]["cycle"]) < int(buffered["MEM_B"][63]["cycle"]),
            "buffered case did not hand off while memory writeback was pending")
    normal = runs["p1_dma"][1]
    delayed = runs["final_delayed"][1]
    require(delayed["START_ACCEPT"] == normal["START_ACCEPT"] and
            delayed["ACK_B"] == normal["ACK_B"] and
            int(delayed["BATCH_COMPLETE"][0]["cycle"]) - int(normal["MEM_B"][-1]["cycle"]) == 37,
            "final B delay did not move only batch completion")

    with (root / "comparison.csv").open("w", newline="") as stream:
        fields = ["scenario", *runs[names[0]][0], "dma_cycles_saved"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for name, (result, _) in runs.items():
            saved = ""
            if name in names[:8]:
                saved = int(result["total_cycles"]) - int(runs[name[:2]+"_dma"][0]["total_cycles"])
            writer.writerow(dict(scenario=name, **result, dma_cycles_saved=saved))
    print("PASS: zero-gap equivalence, FIFO tail ownership, delayed final B, and injected SLVERR")


def op_cycle(events, op, event):
    return int(events[event][op]["cycle"])


def task_trace(directory, events):
    tasks = rows(directory / "tasks.csv")
    input_responses = {}
    for row in events["BURST_B_CONSUME"]:
        input_responses[int(row["operation_id"])] = int(row["cycle"])
    memory_responses = {}
    for row in events["MEM_B"]:
        memory_responses[int(row["operation"])] = int(row["cycle"])
    for op, task in enumerate(tasks):
        for name in ("ACK_B", "START_QUEUED", "START_ISSUE", "START_AW", "START_W"):
            task[name.lower()] = op_cycle(events, op, name)
        task["final_input_b"] = input_responses[op]
        task["final_memory_b"] = memory_responses[op]
    return tasks


def handoffs(directory, tasks, delay):
    records = []
    for previous, task in zip(tasks, tasks[1:]):
        ack_b = previous["ack_b"]
        bank_ready = int(task["input_complete"])
        input_b = task["final_input_b"]
        host_ready = ack_b + delay
        eligible = max(bank_ready, host_ready)
        remaining = max(0, bank_ready - ack_b)
        queue, issue = task["start_queued"], task["start_issue"]
        aw, w = task["start_aw"], task["start_w"]
        accepted = int(task["start"])
        # READY is the bitmap's data-safe edge. The Lite write port is
        # separately held through input B and becomes available on the next edge.
        require(bank_ready < input_b < min(aw, w), f"{directory.name}: input B ownership")
        require(eligible <= queue and issue == queue + 2 and issue <= min(aw,w) and
                max(aw,w) < accepted, f"{directory.name}: START timing")
        first_port_edge = max(issue, input_b + 1)
        require(first_port_edge <= min(aw,w), f"{directory.name}: incorrect port release")
        records.append(dict(next_op=int(task["operation"]), ack_b=ack_b, bank_ready=bank_ready,
                            final_input_b=input_b, host_ready=host_ready, eligible=eligible,
                            L=remaining, covered=min(delay, remaining),
                            uncovered=max(0, delay-remaining), start_queue=queue,
                            start_issue=issue, start_aw=aw, start_w=w, start_accept=accepted,
                            start_interval=accepted-int(previous["start"]),
                            control_queue_wait=queue-eligible, dispatch=issue-queue,
                            input_write_port_wait=first_port_edge-issue,
                            lite_channel_wait=max(aw,w)-first_port_edge,
                            device_accept_wait=accepted-max(aw,w)))
    return records


def write_rows(path, data):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=data[0])
        writer.writeheader()
        writer.writerows(data)


def n16k64(root, extra=None):
    names = [f"p{p}_{mode}" for p in (1, 2) for mode in ("dma", "host0", "host8", "host32")]
    if extra:
        names += [f"p{extra[0]}_host{gap}" for gap in (extra[1]-1, extra[1])]
    results = {}
    traces = {}
    check_zero_gap(root)
    for name in names:
        directory = root / name
        result, events = check_run(directory, words=256)
        require(result["status"] == "PASS", f"{name}: missing successful result")
        tasks = task_trace(directory, events)
        submit = int(result["batch_submit"])
        first_start, last_start = int(tasks[0]["start"]), int(tasks[-1]["start"])
        final_b = tasks[-1]["final_memory_b"]
        require(first_start-submit == int(result["first_start_latency"]) and
                final_b-last_start == int(result["last_start_to_final_b"]),
                f"{name}: incorrect START or tail boundary")
        trace = handoffs(directory, tasks, int(result["wait"]))
        require(sum(row["covered"] for row in trace) == int(result["hidden_wait"]),
                f"{name}: coverage mismatch")
        traces[name] = trace
        results[name] = result
        write_rows(directory / "writeback_tasks.csv", tasks)
        write_rows(directory / "handoffs.csv", trace)
    if not extra:
        # Choose the rate with the most covered delay and exceed every measured L.
        period = max((1, 2), key=lambda p: sum(row["covered"] for row in traces[f"p{p}_host32"]))
        longest = max(row["L"] for row in traces[f"p{period}_dma"])
        print(period, max(33, longest + 1))
        return

    check_baseline(root, 16, 64, 12009)
    summary = []
    for name, result in results.items():
        base_name = name[:2]+"_dma"
        base = results[base_name]
        trace = traces[name]
        first = int(result["first_start_latency"])-int(base["first_start_latency"])
        intervals = sum(row["start_interval"]-ref["start_interval"]
                        for row, ref in zip(trace, traces[base_name]))
        tail = int(result["last_start_to_final_b"])-int(base["last_start_to_final_b"])
        total = int(result["total_cycles"])-int(base["total_cycles"])
        require(first+intervals+tail == total, f"{name}: batch decomposition mismatch")
        summary.append(dict(scenario=name, N=16, K=64, **result,
                            L_min=min(row["L"] for row in trace), L_max=max(row["L"] for row in trace),
                            covered=sum(row["covered"] for row in trace),
                            uncovered=sum(row["uncovered"] for row in trace),
                            first_start_delta=first, start_intervals_delta=intervals,
                            tail_delta=tail, batch_delta=total))
    extra_trace = traces[names[-1]]
    require(all(row["uncovered"] == 0 for row in traces[names[-2]]) and
            summary[-2]["start_intervals_delta"] == 0, "at-threshold delay changed START timing")
    require(any(row["uncovered"] for row in extra_trace) and summary[-1]["start_intervals_delta"]>0,
            "extra delay did not postpone START")
    write_rows(root / "comparison.csv", summary)
    print("PASS: both zero-gap traces, 19 handoffs per configuration, batch decomposition and delay threshold")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2:] == ["--select-gap"]:
        n16k64(root)
    elif len(sys.argv) == 5 and sys.argv[2] == "--n16k64":
        n16k64(root, (int(sys.argv[3]), int(sys.argv[4])))
    elif len(sys.argv) == 2:
        main(root)
    else:
        raise SystemExit("usage: check_v2_dma_scheduling.py RUN_DIR [--select-gap | --n16k64 PERIOD GAP]")
