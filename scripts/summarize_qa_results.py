"""Convert pytest JUnit XML into honest execution metrics and per-case results."""

import argparse
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml")
    parser.add_argument("--out", default="qa-results")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cases = []
    for case in ET.parse(args.xml).getroot().iter("testcase"):
        status = "passed"
        reason = ""
        for tag in ("failure", "error", "skipped"):
            node = case.find(tag)
            if node is not None:
                status = {"failure": "failed", "error": "error", "skipped": "blocked/not-run"}[tag]
                reason = node.get("message", "")
                break
        properties = {
            node.get("name"): node.get("value") for node in case.findall("./properties/property")
        }
        cases.append(
            {
                "test": case.get("name"),
                "status": status,
                "seconds": float(case.get("time", "0")),
                "reason": reason,
                "builder_status": properties.get("builder_status", "not-run"),
                "builder_iterations_reported": properties.get("builder_iterations_reported", ""),
                "builder_tokens_reported": properties.get("builder_tokens_reported", ""),
                "builder_seconds_reported": properties.get("builder_seconds_reported", ""),
            }
        )

    counts = {
        status: sum(c["status"] == status for c in cases)
        for status in ("passed", "failed", "error", "blocked/not-run")
    }
    executed = counts["passed"] + counts["failed"] + counts["error"]
    metrics = {
        "total_test_instances": len(cases),
        "executed": executed,
        **counts,
        "pass_rate_among_executed_percent": round(100 * counts["passed"] / executed, 2)
        if executed
        else None,
        "execution_rate_percent": round(100 * executed / len(cases), 2) if cases else None,
        "summed_test_seconds": round(sum(c["seconds"] for c in cases), 3),
        "scope": (
            "Builder acceptance test instances; inspect per-test skips and opt-in "
            "live/NP-101 results. Not model quality or ticket-success rate."
        ),
    }
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    with (out / "test-results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            lineterminator="\n",
            fieldnames=[
                "test",
                "status",
                "seconds",
                "reason",
                "builder_status",
                "builder_iterations_reported",
                "builder_tokens_reported",
                "builder_seconds_reported",
            ],
        )
        writer.writeheader()
        writer.writerows(cases)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
