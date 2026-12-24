"""Audit every saved board replay against source bytes and export reproducible results."""
import csv
import hashlib
import json
from pathlib import Path
import statistics
from edge_transport import parse_record

OUT = Path("results/board")


def results():
    runs = []
    for audit in sorted(OUT.glob("replay_*/audit.json")):
        folder = audit.parent
        record = json.loads(audit.read_text())
        summary = json.loads(next(folder.glob("stream_*.json")).read_text())
        source = Path(record["source"]).read_bytes()[:4*summary["samples"]]
        if hashlib.sha256(source).hexdigest()!=record["sha256"]:
            raise ValueError(f"Source changed for {folder}")
        with next(folder.glob("stream_*timing.csv")).open() as f:
            timing = [int(r["latency_us"]) for r in csv.DictReader(f)]
        device = record.get("device","esp32s3")
        for r in record["records"]:
            file = OUT / "inbox" / device / f"{r['sequence']:010}.rbx"
            meta, wave = parse_record(file.read_bytes())
            i = meta["id"]
            if meta != r or wave != source[4*(i-256):4*(i+768)]:
                raise ValueError(f"Record mismatch in {file}")
        note = folder / "build.json"
        version = json.loads(note.read_text()) if note.exists() else {}
        runs.append(dict(run=folder.name,build=version.get("build","Unmarked"),
            sha256=version.get("sha256",""),load=summary["nominal_load"],
            samples=summary["samples"],blocks=summary["blocks_sent"],
            acknowledged=summary["blocks_acknowledged"],missing=record["delta"]["missing_samples"],
            events=len(record["records"]),median_ms=statistics.median(timing)/1000 if timing else None,
            max_ms=max(timing)/1000 if timing else None,reset=record["reset_after_commit"],
            passed=all(record["checks"].values()),device=device,
            ids=[r["sequence"] for r in record["records"]]))
    return runs


if __name__ == "__main__":
    runs = results()
    if not runs:
        raise SystemExit("No audited hardware replays found")
    with (OUT / "load_results.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=runs[0])
        writer.writeheader()
        writer.writerows(runs)
    for r in runs:
        print(r["run"],r["build"],r["load"],r["missing"],r["median_ms"],r["max_ms"],r["passed"])
