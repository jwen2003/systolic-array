"""Join the audited STA pins to ODB connectivity and trace local cones."""
import csv
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
if ROOT.name != "max_cap_audit" or ROOT.parent.name != "run.Hj1TtEdX":
    raise SystemExit("Pass the max_cap_audit directory for the archived run.Hj1TtEdX batch")
VARIANTS = ("baseline", "dma")
CLASSES = {
    "baseline": {
        "bank_ready_bitmap": "_65084_",
        "input_write_decode": "_67816_ _65428_ _65672_ _67787_ _67606_ _67761_ _65682_ _65627_ _68384_ _66570_ _65387_",
        "lite_read_decode_or_mux": "_72815_ _74117_ _72846_ _73499_ _72036_ _72806_ _72282_",
        "c_burst_read_select": "_76702_ _76537_ _76400_ _76353_ _77151_ _77122_ _77179_",
        "cycle_idx_feeder": "_60968_",
    },
    "dma": {
        "reset_distribution": "wire2982 load_slew2981 wire2980",
        "c_burst_read_select": "_71962_ _71822_ _71463_",
        "cycle_idx_feeder": "_53631_",
        "input_write_decode": "_64962_",
    },
}


def seq(master):
    return master.startswith(("DFF", "SDFF", "DLH", "DLL"))


class Graph:
    def __init__(self, name):
        self.by_net = defaultdict(list)
        self.by_inst = defaultdict(list)
        self.variant = name
        with (ROOT / name / "connectivity.tsv").open(newline="") as file:
            for item in csv.DictReader(file, delimiter="\t"):
                inst, cell, pin, dir, net = (item[k] for k in ("instance","cell","pin","direction","net"))
                row = (inst, cell, pin, dir, net)
                self.by_net[net].append(row)
                self.by_inst[inst].append(row)

    @staticmethod
    def driver(row):
        return row[3] == ("INPUT" if row[0]=="@PORT" else "OUTPUT")

    def walk(self, net, upstream, max_depth=6):
        todo = deque([(net, 0, [net])])
        seen = {net}
        results = {}
        while todo:
            current, depth, path = todo.popleft()
            for row in self.by_net[current]:
                inst, cell, pin, _, _ = row
                if self.driver(row) != upstream:
                    continue
                label = (pin if inst=="@PORT" else inst+"/"+pin)
                if inst=="@PORT" or seq(cell):
                    results.setdefault(label, (depth, " → ".join(path + [label])))
                    continue
                if depth == max_depth:
                    continue
                for related in self.by_inst[inst]:
                    if self.driver(related) != upstream and related[-1] not in seen:
                        seen.add(related[-1])
                        todo.append((related[-1],depth+1,path+[f"{label}({cell})",related[-1]]))
        return sorted((depth, label, path) for label,(depth,path) in results.items())

    def path_hit(self, pin, net):
        found = []
        for kind, file in (("setup","setup_top5"),("hold","hold_top5"),
                           *((s,s) for s in ("dma_capture","dma_launch","fifo_capture","control_capture"))):
            p = ROOT.parent/self.variant/"final"/f"{file}.rpt"
            if not p.exists():
                continue
            for rank, block in enumerate(p.read_text().split("Startpoint: ")[1:],1):
                if re.search(rf"(?<!\S){re.escape(pin)}\s+\(", block) or re.search(rf"(?<!\S){re.escape(net)}\s+\(net\)",block):
                    found.append(f"{kind}#{rank}")
        return "; ".join(found)


def extract(name):
    g = Graph(name)
    report=(ROOT/name/"max_cap.rpt").read_text()
    rows = []
    traces = []
    original=(ROOT.parent/name/"final/electrical.rpt").read_text()
    parsed=re.findall(r"^\s*(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)", report, re.M)
    assert {x[0] for x in parsed} == set(re.findall(r"^\s*(\S+)\s+[\d.]+\s+[\d.]+\s+-[\d.]+ \(VIOLATED\)", original,re.M))
    assert len(parsed) == (27 if name=="baseline" else 8)
    for fullpin,lim,cap,slack in parsed:
        inst,pin=fullpin.rsplit("/",1)
        (_,cell,_,_,net), = [r for r in g.by_inst[inst] if r[2]==pin and g.driver(r)]
        sinks = [r for r in g.by_net[net] if not g.driver(r)]
        sources = g.walk(net, True)
        endpoints = g.walk(net, False)
        if not endpoints:
            endpoints = g.walk(net, False, max_depth=12)
        short = lambda entries: "; ".join(x[1] for x in entries[:8]) or "unavailable"
        cls = next((name_ for name_, values in CLASSES[name].items() if inst in values.split()), "unknown")
        excess=-float(slack)
        rows.append(dict(variant=name, driver_instance=inst, driver_pin=pin, driver_cell=cell,
                         net=net, sinks=len(sinks), load_ff=float(cap), limit_ff=float(lim),
                         excess_ff=excess, excess_pct=100*excess/float(lim),
                         logic_class=cls,
                         timing_path=g.path_hit(fullpin,net) or "none in audited paths",
                         direct_sink_sample="; ".join(f"{r[0]}/{r[2]}:{r[1]}" for r in sinks[:8]),
                         upstream_anchors=short(sources), downstream_anchors=short(endpoints)))
        traces.append((inst, net, sources, endpoints, sinks, g.by_inst[inst]))
    rows.sort(key=lambda row:row["excess_pct"],reverse=True)
    return rows,traces


def main():
    all_rows=[]
    for variant in VARIANTS:
        rows,traces=extract(variant)
        all_rows.extend(rows)
        with (ROOT/variant/"cones.txt").open("w",encoding="utf-8") as file:
            by_inst={item[0]:item[1:] for item in traces}
            for row in rows:
                inst=row["driver_instance"]
                net,src,dst,sinks,pins=by_inst[inst]
                print(f"{inst} {net} {row['excess_pct']:.3f}% {row['timing_path']}",file=file)
                print("Pins:", "; ".join(f"{r[2]}={r[-1]}" for r in pins),file=file)
                print("Sink cells:",Counter(r[1] for r in sinks),file=file)
                for title, entries in (("UP",src),("DOWN",dst)):
                    print(title,len(entries),file=file)
                    for depth,label,path in entries[:24]:
                        print(f"  {depth}: {path}",file=file)
    target=Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/"max_cap_violations.csv"
    with target.open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=all_rows[0],lineterminator="\n")
        writer.writeheader()
        for row in all_rows:
            for key in ("load_ff","limit_ff","excess_ff","excess_pct"):
                row[key]=f"{row[key]:.6f}"
            writer.writerow(row)


if __name__=="__main__":
    main()
