"""Inspect local MinerU Kit 4.5.6 output without widening the 3.x production adapter.

Use "calibration" to make the synthetic PDF, then "check" on its middle JSON.
Use "score" on the 12-page Dolg fixture parsed with the same tier.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pdf2md.tables import html_rows

CAPTION = "Table 1. Temperature and pressure of the calibration samples."
NOTE = "Note: Pressure readings are absolute."
GRID = [
    ["Sample", "Temperature (K)", "Pressure (kPa)"],
    ["Alpha", "298.15", "101.3"],
    ["Beta", "310.20", "99.4"],
    ["Gamma", "321.55", "98.2"],
]


def calibration(output):
    import matplotlib.pyplot as plt

    with plt.rc_context({"pdf.fonttype": 42}):
        fig = plt.figure(figsize=(8.5, 11))
        fig.text(.1, .9, "Calibration measurements", fontsize=22, weight="bold")
        fig.text(.1, .84, "Measurements are shown for three calibration samples.", fontsize=12)
        fig.text(.1, .75, CAPTION, fontsize=13, weight="bold")
        ax = fig.add_axes([.1, .58, .80, .15])
        ax.axis("off")
        table = ax.table(cellText=GRID[1:], colLabels=GRID[0], loc="center", bbox=[0, 0, 1, 1])
        table.auto_set_font_size(False)
        table.set_fontsize(12)
        fig.text(.1, .55, NOTE, fontsize=10, style="italic")
        fig.text(.1, .45, "Calibration was repeated three times for each sample.", fontsize=12)
        fig.savefig(output, metadata={"CreationDate": None})
        plt.close(fig)


def pages(data, count):
    if (data["schema"], data["schema_version"]) != ("docvortex.middle", "2.1"):
        raise ValueError("expected DocVortex middle JSON 2.1")
    if not data["is_full_document"] or [p["page_idx"] for p in data["pages"]] != list(range(count)):
        raise ValueError("missing, reordered or truncated pages")
    return data["pages"]


def check(data):
    page, = pages(data, 1)
    group, = [block for block in page["blocks"] if block["type"] == "table"]
    body, = [part for part in group["content"] if part["type"] == "table_body"]
    caption, = [part for part in group["content"] if part["type"] == "table_caption"]
    notes = [part for part in group["content"] if part["type"] == "table_footnote"]
    texts = [b["content"][0]["content"] for b in page["blocks"] if b["type"] == "text"]
    if (html_rows(body["content"])[0] != GRID or caption["content"][0]["content"] != CAPTION
            or (texts + [n["content"][0]["content"] for n in notes]).count(NOTE) != 1
            or "Calibration was repeated three times for each sample." not in texts):
        raise ValueError("calibration content changed")
    # The table axes in calibration() have bottom-left origin and cover
    # [0.10, 0.58, 0.80, 0.15]. MinerU uses normalized top-left corners.
    if max(abs(x - y) for x, y in zip(body["bbox"], [.1, .27, .9, .42], strict=True)) > .005:
        raise ValueError("body differs from known table boundary by over 0.5%")
    if group["bbox"][1] >= body["bbox"][1] or caption["bbox"][3] >= body["bbox"][1]:
        raise ValueError("caption and body no longer separable")
    return {"tier": data["extensions"]["mineru"]["tier"], "group": group["bbox"],
            "body": body["bbox"], "note": "nested" if notes else "standalone"}


def score(data):
    from eval_scan_degradation import _GROUND_TRUTH, score_table_rows

    truth = json.loads(_GROUND_TRUTH.read_text())
    results = []
    for page in pages(data, 12):
        rows = [(str(b["index"]), i, row) for b in page["blocks"] if b["type"] == "table"
                for part in b["content"] if part["type"] == "table_body"
                for i, row in enumerate(html_rows(part["content"])[0])]
        results.append(score_table_rows(rows, truth)["counts"])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["calibration", "check", "score"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "calibration":
        calibration(args.path)
    else:
        action = check if args.action == "check" else score
        print(json.dumps(action(json.loads(args.path.read_text()))))
