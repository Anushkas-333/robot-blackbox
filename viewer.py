"""Generate an offline incident viewer from verified records or the host fixture."""
from pathlib import Path
import argparse,json,struct
from edge_transport import parse_record
from board_results import results
OUT=Path("results/board")
def data_records(demo):
    if demo:
        fixture=Path("results/trial_validation/board_fixture")
        saved=set(map(int,(fixture/"expected_ids.txt").read_text().split()))
        raw=(fixture/"raw_clips.f32").read_bytes()
        for _,id_,score,truth in (map(int,s.split()) for s in (fixture/"replay.txt").read_text().splitlines()):
            if id_ in saved:
                yield dict(sequence=id_,id=id_,tick_ms=None,source="torque",sample_rate=1000,missing=0,score=score,
                           waveform=list(struct.unpack_from("<1024f",raw,4096*id_)),dataset="KUKA held-out host fixture",known_label="collision" if truth else "other")
    else:
        for file in sorted((OUT/"inbox").glob("*/*.rbx")):
            meta,b=parse_record(file.read_bytes())
            yield dict(**meta,waveform=list(struct.unpack("<1024f",b)),dataset=file.parent.name)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--demo",action="store_true");args=p.parse_args()
    records=list(data_records(args.demo))
    data=json.dumps(records,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    template=Path("docs/viewer.html").read_text(encoding="utf8")
    html=template.replace("__INCIDENT_DATA__",data).replace("__SOURCE_LABEL__","Host replay fixture" if args.demo else "Verified incident inbox")
    runs=[] if args.demo else results()
    html=html.replace("__RUNS__",json.dumps(runs,allow_nan=False).replace("<",r"\u003c"))
    OUT.mkdir(exist_ok=True,parents=True)
    path=OUT/("demo_dashboard.html" if args.demo else "dashboard.html")
    path.write_text(html,encoding="utf8")
    print(f"{len(records)} verified records. Open {path.resolve()}")
if __name__=="__main__":main()
