#!/usr/bin/env python3
"""Summarize a completed N8/K8 DMA physical comparison without rewriting evidence."""

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOPS = {"baseline": "systolic_axi_dual_bank_burst_read_top", "dma": "systolic_axi_dma_top"}


def match(pattern, text):
    result = re.search(pattern, text, re.MULTILINE)
    if not result:
        raise ValueError(f"missing report field: {pattern}")
    return result.group(1)


def paths(file, variant, stage, category):
    result = []
    for block in file.read_text().split("Startpoint: ")[1:]:
        start = block.split()[0]
        end = match(r"^Endpoint: (\S+)", block)
        names = f"{start} {end}"
        if "u_dma" in names or re.search(r"\b(mem_|submit_|[abc]_base)", names):
            logic = "DMA"
        elif "active_bank" in start and "u_core" in end:
            logic = "Wrapper bank select → Core / PE"
        elif "cycle_idx" in start and "u_pe" in end:
            logic = "Core counter → feeder / PE"
        elif "u_core" in names:
            logic = "Core / feeder / PE"
        else:
            logic = "Wrapper"
        result.append(dict(variant=variant, stage=stage, category=category, rank=len(result)+1,
                           startpoint=start, endpoint=end, logic=logic,
                           slack_ns=float(match(r"([-+\d.]+)\s+slack \((?:MET|VIOLATED)\)", block)),
                           report=file.relative_to(ROOT).as_posix()))
    return result


def timing(file):
    data = {}
    report = file.read_text()
    for mode, text in zip(("setup", "hold"), report.split("mode ")[1:]):
        for name, prefix, convert in (
            ("wns_ns", "wns", float), ("tns_ns", "tns", float),
            ("worst_slack_ns", "worst slack", float), ("violating_endpoints", "violating_endpoints", int),
        ):
            data[f"{mode}_{name}"] = convert(match(rf"^{prefix}(?:\s+(?:max|min))?\s+([-+\d.]+)", text))
    if len(data) != 8:
        raise ValueError(f"incomplete timing summary: {file}")
    return data


def structure(run, variant, netlist):
    top = TOPS[variant]
    design = json.loads((run / "frontend/post_proc.json").read_text())["modules"][top]
    ports = design["ports"]
    nets = design["netnames"]
    mapped = netlist.read_text()
    for name, port in ports.items():
        if not re.search(rf"^\s*{port['direction']}\s+(?:\[.*?\]\s+)?{name}\s*;", mapped, re.MULTILINE):
            raise ValueError(f"missing mapped port {name}")
    if variant == "dma":
        expectations = {
            "submit_valid": ("input",1), "submit_ready": ("output",1),
            "a_base": ("input",32), "b_base": ("input",32), "c_base": ("input",32),
            **{name: ("output",1) for name in ("busy","done","error")},
        }
        expected_mem = {
            "araddr": ("output",32), "arlen": ("output",8), "arsize": ("output",3), "arburst": ("output",2),
            "arvalid": ("output",1), "arready": ("input",1), "rdata": ("input",32), "rresp": ("input",2),
            "rlast": ("input",1), "rvalid": ("input",1), "rready": ("output",1),
            "awaddr": ("output",32), "awlen": ("output",8), "awsize": ("output",3), "awburst": ("output",2),
            "awvalid": ("output",1), "awready": ("input",1), "wdata": ("output",32), "wstrb": ("output",4),
            "wlast": ("output",1), "wvalid": ("output",1), "wready": ("input",1),
            "bresp": ("input",2), "bvalid": ("input",1), "bready": ("output",1),
        }
        expectations.update({f"mem_{name}": value for name, value in expected_mem.items()})
        for name, (direction, width) in expectations.items():
            if (ports[name]["direction"], len(ports[name]["bits"])) != (direction,width):
                raise ValueError(f"wrong DMA port {name}")
        if not re.search(r"\bu_dma\.fifo", mapped) or not re.search(r"\bu_dma\.control", mapped):
            raise ValueError("DMA FIFO/control missing in mapped netlist")
    # Flattened elaboration preserves one named accumulator per PE.
    pe_widths = [len(net["bits"]) for name, net in nets.items()
                 if re.search(r"gen_row\[\d+\]\.gen_col\[\d+\]\.u_pe\.psum_out$", name)]
    pe_data_widths = [len(net["bits"]) for name, net in nets.items()
                      if re.search(r"gen_row\[\d+\]\.gen_col\[\d+\]\.u_pe\.[ab]_in$", name)]
    bank_nets = {name: len(net["bits"]) for name, net in nets.items()
                 if re.search(r"\.([ab]_matrix|[ab]_bank|[ab]_written)$", name)}
    if pe_widths != [18]*64 or pe_data_widths != [8]*128:
        raise ValueError("expected 64 PEs with 8-bit A/B inputs and 18-bit results")
    for axis in "ab":
        if not any(name.endswith(f".{axis}_matrix") and width == 512 for name, width in bank_nets.items()):
            raise ValueError(f"unexpected {axis} matrix width")
    packed_nets = [name for name in nets if "packed" in name and name.endswith("packed_hit")]
    if not any(any(isinstance(bit, int) for bit in nets[name]["bits"]) for name in packed_nets):
        raise ValueError("packed decoder absent or constant")
    return dict(N=8, K=8, DATA_W=8, ACC_W=18, pe_results=len(pe_widths), input_matrix_bits=512,
                packed_decoder="live", functional_input_bits=sum(len(p["bits"]) for n,p in ports.items()
                                                               if p["direction"]=="input" and n not in {"clk","rst_n"}),
                output_bits=sum(len(p["bits"]) for p in ports.values() if p["direction"]=="output"))


def parse(batch, variant):
    run = batch / variant
    if (run / "stage").read_text().strip() != "complete":
        raise ValueError(f"{variant} did not complete")
    logs = run / f"work/logs/nangate45/{variant}/base"
    reports = run / f"work/reports/nangate45/{variant}/base"
    netlist = run / f"work/results/nangate45/{variant}/base/1_2_yosys.v"
    stat = (reports / "synth_stat.txt").read_text()
    finish = json.loads((logs / "6_report.json").read_text())
    route = json.loads((logs / "5_2_route.json").read_text())
    data = dict(variant=variant, top=TOPS[variant],
                mapped_area_um2=float(match(r"Chip area for module .*: ([\d.]+)", stat)),
                mapped_cells=int(match(r"^\s*(\d+)\s+\S+\s+\d+\s+\S+\s+cells\s*$", stat)),
                sequential_area_um2=float(match(r"used for sequential elements: ([\d.]+)", stat)),
                sequential_cells=sum(map(int, re.findall(r"^\s*(\d+)\s+\S+\s+\d+\s+\S+\s+(?:S?DFF|DL[HL])\w*\s*$", stat, re.MULTILINE))),
                functional_area_um2=finish["finish__design__instance__area__stdcell"]-finish.get("finish__design__instance__area__class:tap_cell",0),
                functional_cells=finish["finish__design__instance__count__stdcell"]-finish.get("finish__design__instance__count__class:tap_cell",0),
                core_area_um2=finish["finish__design__core__area"], die_area_um2=finish["finish__design__die__area"],
                utilization_pct=100*finish["finish__design__instance__utilization"],
                detailed_route_drc=route["detailedroute__route__drc_errors"],
                antenna_nets=route["detailedroute__antenna__violating__nets"],
                antenna_pins=route["detailedroute__antenna__violating__pins"])
    for metric in ("max_slew","max_cap","max_fanout"):
        data[f"final_{metric}"] = finish[f"finish__timing__drv__{metric}"]
    annotation = (run / "final/sta.log").read_text()
    data["spef_unannotated_drivers"] = int(match(r"Found (\d+) unannotated drivers", annotation))
    data["spef_partially_unannotated_drivers"] = int(match(r"Found (\d+) partially unannotated drivers", annotation))
    data.update(structure(run, variant, netlist))
    for category in ("fifo_capture", "control_capture"):
        evidence = run / "mapped" / f"{category}.rpt"
        count = int(match(r"^matched_pins (\d+)", evidence.read_text())) if variant == "dma" else 0
        if variant == "dma" and count == 0:
            raise ValueError(f"missing mapped DMA sequential evidence: {category}")
        data[f"mapped_{category}_pins"] = count
    all_paths = []
    for stage in ("mapped", "final"):
        audit = run / stage
        scope = (audit / "check_setup.rpt").read_text().strip()
        expected = "Warning: There is 1 input port missing set_input_delay.\n  rst_n"
        data[f"{stage}_functional_coverage"] = "complete" if scope == expected else scope.replace("\n"," | ")
        for key, value in timing(audit / "timing.rpt").items():
            data[f"{stage}_{key}"] = value
        for name in ("setup_top5","hold_top5","dma_capture","dma_launch","fifo_capture","control_capture"):
            file = audit / f"{name}.rpt"
            if file.exists():
                reported = paths(file, variant, stage, name)
                if name in ("setup_top5", "hold_top5"):
                    mode = name.split("_")[0]
                    if len(reported) < 5:
                        raise ValueError(f"fewer than five reported {mode} paths: {file}")
                    worst = min(row["slack_ns"] for row in reported)
                    data[f"{stage}_{mode}_path_slack_ns"] = worst
                    if abs(worst - data[f"{stage}_{mode}_worst_slack_ns"]) > 0.000002:
                        raise ValueError(f"timing summary and path slack disagree: {file}")
                all_paths.extend(reported)
    return data, all_paths


def write_csv(file, rows):
    with file.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def write_summary(out, batch, data, path_rows):
    baseline, dma = data

    def setup(row):
        return next(p for p in path_rows if p["variant"] == row["variant"] and
                    p["stage"] == "final" and p["category"] == "setup_top5")

    def timing_cell(row, stage, mode):
        key = f"{stage}_{mode}"
        wns, tns, count, slack = (row[key + suffix] for suffix in
                                  ("_wns_ns", "_tns_ns", "_violating_endpoints", "_worst_slack_ns"))
        return f"{wns:+.6f} / {tns:.6f} / {count} / {slack:+.6f}"

    def verdict(row):
        return "通过" if not (row["final_setup_violating_endpoints"] or
                              row["final_hold_violating_endpoints"]) else "有时序违例"

    lines = [
        "# N8/K8 C Burst Read 与 DMA 集成物理对照", "",
        f"2.500 ns 布线后 setup/hold 判定为基线 **{verdict(baseline)}**、DMA **{verdict(dma)}**。"
        f"DMA 集成的最终功能面积增量为 **{dma['functional_area_delta_um2']:+,.3f} µm²"
        f"（{dma['functional_area_delta_pct']:+.3f}%）**。"
        f"以可识别端点归类，全局最差 setup 路径在基线属于 {setup(baseline)['logic']}，"
        f"在 DMA 版属于 {setup(dma)['logic']}。", "",
        "| 指标 | C Burst Read 基线 | DMA 集成 |", "|---|---:|---:|",
    ]
    for field, label in [
        ("mapped_area_um2", "映射面积（µm²）"), ("mapped_cells", "映射单元数"),
        ("sequential_area_um2", "映射时序单元面积（µm²）"), ("sequential_cells", "映射时序单元数"),
        ("functional_area_um2", "布线后功能面积（µm²）"), ("functional_cells", "布线后功能单元数"),
        ("core_area_um2", "Core 面积（µm²）"), ("die_area_um2", "Die 面积（µm²）"),
        ("utilization_pct", "最终利用率（%）"),
        ("final_max_slew", "Max slew 违规"), ("final_max_cap", "Max cap 违规"),
        ("final_max_fanout", "Max fanout 违规"), ("detailed_route_drc", "Detailed-route DRC"),
        ("antenna_nets", "OpenROAD antenna nets"), ("antenna_pins", "OpenROAD antenna pins"),
        ("spef_unannotated_drivers", "SPEF 未标注驱动端"),
        ("spef_partially_unannotated_drivers", "SPEF 部分未标注驱动端"),
    ]:
        fmt = ",.3f" if field.endswith(("_um2", "_pct")) else ",d"
        lines.append(f"| {label} | {baseline[field]:{fmt}} | {dma[field]:{fmt}} |")
    lines.extend(["", "WNS / TNS / 违例端点 / 实际最差 slack。时序值单位为 ns。",
                  "WNS 采用工具的负裕量口径。", "",
                  "| 阶段 / 检查 | C Burst Read 基线 | DMA 集成 |", "|---|---|---|"])
    for stage, label in (("mapped","映射后"),("final","布线后")):
        for mode in ("setup","hold"):
            lines.append(f"| {label} {mode} | {timing_cell(baseline,stage,mode)} | {timing_cell(dma,stage,mode)} |")
    lines.extend(["", "## 布线后 setup 路径", "",
                  "| 版本 / 查询 | 起点 → 终点 | 归属 | Slack（ns） |", "|---|---|---|---:|"])
    for p in path_rows:
        if p["stage"] == "final" and (p["category"] == "setup_top5" or p["category"].endswith(("capture","launch"))):
            tag = p["rank"] if p["category"] == "setup_top5" else p["category"]
            lines.append(f"| {p['variant']} / {tag} | {p['startpoint']} → {p['endpoint']} | "
                         f"{p['logic']} | {p['slack_ns']:+.6f} |")
    lines.extend([
        "", "路径归属依据展开后的寄存器和端口名。路径 CSV 保留映射后与布线后的查询摘要和原始文件位置。",
        "功能面积沿用前轮的 ORFS stdcell 指标，扣除 tap。该指标已排除 filler。DMA 的面积增量按集成 Top 计算。",
        "", "## 条件、覆盖与复现", "",
        "两版均从同一输入快照 fresh 综合并完成 floorplan、placement、CTS、global route、"
        "detailed route、寄生提取和 GDS 输出。Nangate45 typical 1.10 V、25°C，"
        "时钟 2.500 ns，uncertainty 0.050 ns，I/O max/min 0.250/0 ns，"
        "input transition 0.050 ns，output load 0.010 pF。目标利用率 50%，长宽比 1，density addon 0.10。"
        "两版共用 Nangate45 的信号路由 metal2–metal10，时钟最低 metal4，"
        "I/O 水平/垂直为 metal5/metal6，并使用相同的默认布局布线策略。",
        "OpenSTA 报告电容单位为 1 fF，SDC 因而将 0.010 pF 写为 10 fF。"
        "早期流程的裸数值 0.010 在此单位下实际更小，本报告只比较本次统一负载的两版。",
        "映射 STA 使用 5K_hvratio_1_1 wire-load 和理想时钟。最终 STA 使用各自同一 run 的 final ODB、SDC、"
        "SPEF 并传播时钟。同步低有效 reset 沿用 active-operation false path，适用于复位稳定的评估。",
        "SPEF 标注行按 OpenSTA 报告原样计数。该计数和功能路径约束覆盖是两个独立检查。",
        f"功能端口和端点覆盖（映射 / 布线）为基线 {baseline['mapped_functional_coverage']} / "
        f"{baseline['final_functional_coverage']}，DMA {dma['mapped_functional_coverage']} / {dma['final_functional_coverage']}。",
        f"基线约束 {baseline['functional_input_bits']} 个功能输入位、{baseline['output_bits']} 个输出位，"
        f"DMA 约束 {dma['functional_input_bits']} 个功能输入位、{dma['output_bits']} 个输出位。"
        "展开核对了两个 512-bit 输入矩阵、64 个 18-bit PE 结果、活跃 packed 译码以及 DMA 端口、FIFO 和控制逻辑。",
        f"映射后查询匹配 {dma['mapped_fifo_capture_pins']} 个 FIFO 数据 D 引脚和 "
        f"{dma['mapped_control_capture_pins']} 个 DMA 状态 D 引脚。",
        "ORFS 为 6101364b2d7909dd797e1e3e7f80695401cfa4e4，"
        "镜像与前轮固定 digest 相同。实测前端 Yosys 0.68+136、映射 Yosys 0.68+post、"
        "OpenROAD 26Q3-1305-gf552262465、OpenSTA 3.1.0，与前轮记录一致。",
        "", "    ORFS_ROOT=/path/to/OpenROAD-flow-scripts OPENROAD_THREADS=8 bash scripts/run_v2_dma_physical.sh",
        f"    bash scripts/run_v2_dma_physical.sh --summarize {batch.relative_to(ROOT).as_posix()}",
        "    bash scripts/run_v2_dma_rtl.sh", "",
        f"实际运行及输入快照位于 {batch.relative_to(ROOT).as_posix()}/。"
        "manifest 记录 ORFS commit、工具版本、镜像和线程。source_sha256.txt 记录快照的哈希。",
        "物理检查包括 DRT 和 OpenROAD antenna。沿用 LEC_CHECK=0。完整 KLayout DRC、LVS、"
        "形式等价和 Fmax 扫描未执行。", "",
    ])
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def main(batch):
    results = [parse(batch, variant) for variant in TOPS]
    data = [item[0] for item in results]
    path_rows = [row for _, items in results for row in items]
    baseline, dma = data
    for row in data:
        for key in ("mapped", "sequential", "functional"):
            base_area = baseline[f"{key}_area_um2"]
            delta = round(row[f"{key}_area_um2"] - base_area, 3)
            row[f"{key}_area_delta_um2"] = delta
            row[f"{key}_area_delta_pct"] = 100*delta/base_area
    out = ROOT / "reports/v2_dma_physical" / batch.name
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "comparison.csv", data)
    write_csv(out / "path_summary.csv", path_rows)
    port_rows = []
    for variant, top in TOPS.items():
        design = json.loads((batch / variant / "frontend/post_proc.json").read_text())["modules"][top]
        for name, port in design["ports"].items():
            policy = {"clk":"clock", "rst_n":"active-operation reset exception"}.get(name)
            if not policy:
                policy = "input delay / transition" if port["direction"]=="input" else "output delay / load"
            port_rows.append(dict(variant=variant, port=name, direction=port["direction"],
                                  width=len(port["bits"]), constraint=policy))
    write_csv(out / "ports.csv", port_rows)
    write_summary(out, batch, data, path_rows)
    print(f"Comparison and paths: {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
