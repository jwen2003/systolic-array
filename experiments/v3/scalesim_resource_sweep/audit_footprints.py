"""Separate trace slots, mathematical footprints and known ambiguous padding."""

from collections import Counter
import csv
from pathlib import Path
import sys

from extract_results import integer, write_records


def audit(root):
    with (root / "capacity_comparison.csv").open(newline="", encoding="utf-8") as stream:
        cases = list(csv.DictReader(stream))
    rows = []
    for case in cases:
        if case["status"] != "ok" or case["family"] == "drain":
            continue
        case_dir = root / case["experiment"] / "native/layer0"
        for port, trace_name, offset in (("a", "IFMAP", 0), ("b", "FILTER", 10_000_000)):
            expected = int(case[f"{port}_logical_tensor_elements"])
            with (case_dir / f"{trace_name}_DRAM_TRACE.csv").open(newline="", encoding="utf-8") as f:
                addresses = Counter(integer(slot) for row in csv.reader(f) for slot in row[1:])
            addresses.pop(-1, None)
            inside = {key for key in addresses if offset <= key < offset + expected}
            outside = set(addresses) - inside
            count = sum(addresses.values())
            assert count == int(case[f"dram_{port}_trace_accesses"])
            assert len(inside) <= expected
            if outside:
                confidence = "out_of_range_address_slots"
            elif len(inside) != expected:
                confidence = "missing_mathematical_addresses"
            elif case["mode"] == "CALC" and count > int(case[f"dram_{port}_native_accesses"]):
                confidence = "ambiguous_positive_padding"
            else:
                confidence = "footprint_matches"
            rows.append(dict(experiment=case["experiment"], mode=case["mode"], port=port.upper(),
                             expected_unique=expected, in_range_unique=len(inside),
                             missing_unique=expected-len(inside),
                             out_of_range_unique=len(outside),
                             out_of_range_slots=sum(addresses[key] for key in outside),
                             out_of_range_ids=";".join(map(str, sorted(outside))),
                             non_minus1_slots=count, occurrences_of_address_1=addresses[1],
                             native_accesses=case[f"dram_{port}_native_accesses"],
                             confidence=confidence))
    write_records(root / "trace_footprint_audit.csv", rows)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
