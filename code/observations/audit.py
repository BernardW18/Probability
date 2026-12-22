"""逐人复算跟踪历时，分别按格首和格末快照核对点单队人数。"""
from itertools import pairwise
from statistics import mean, median

from observations import data as field

OUTPUT = field.RESULTS / "audit"
LIMIT = 240


def track_times(tracks):
    """按同一行的三个时刻独立计算全程，检验加法、原填时长与乘法规律。"""
    for r in tracks:
        a, b, h = (r[k + "_s"] for k in ("joined", "ordered", "picked_up"))
        w, s, t = b - a, h - b, h - a
        yield dict(track_row=r["source_row"], day=r["day"], window=r["window"],
                   A=r["joined"], B=r["ordered"], H=r["picked_up"], ahead=r["ahead"],
                   W=w, S=s, T=t, W_gt240=w > LIMIT, S_gt240=s > LIMIT, T_gt240=t > LIMIT,
                   crosses=w <= LIMIT < t, T_minus_W_S=t-w-s, W_minus_reported=w-r["reported_W"],
                   S_minus_reported=s-r["reported_S"], W_minus_product=w-r["ahead"]*s)


def slot_balance(counts):
    """同日相邻快照给出两端队长。缺少任一端时，保留本格流量并留空合计。"""
    for day in field.DAYS:
        rows = [r for r in counts if r["day"] == day]
        for label, snapshots in (("格首", rows + [None]), ("格末", [None] + rows)):
            for flow, (first, last) in zip(rows, pairwise(snapshots), strict=True):
                q0 = first["q_total"] if first else None
                q1 = last["q_total"] if last else None
                total = None if q0 is None or q1 is None else q0 + flow["joins"] - q1
                yield dict(alignment=label, day=day, slot=flow["slot"], start=flow["start"], end=flow["end"],
                           flow_row=flow["source_row"], q_start_row=first and first["source_row"],
                           q_end_row=last and last["source_row"], Q_start=q0, Q_end=q1,
                           J=flow["joins"], N_plus_R=total)


def audit(counts, tracks):
    times = list(track_times(tracks))
    slots = list(slot_balance(counts))
    summary = {"threshold_s": LIMIT, "tracks": {}}
    for k in "WST":
        values = [r[k] for r in times]
        summary["tracks"][k] = dict(n=len(values), sum_s=sum(values), mean_s=mean(values),
                                    median_s=median(values), gt240=sum(v > LIMIT for v in values))
    summary["crossing_track_rows"] = [r["track_row"] for r in times if r["crosses"]]
    summary["zero_residuals"] = {k: sum(r[k] == 0 for r in times)
                                 for k in ("T_minus_W_S", "W_minus_reported", "S_minus_reported", "W_minus_product")}
    totals = [r["N_plus_R"] for r in slots if r["N_plus_R"] is not None]
    summary["intervals_with_both_snapshots"] = len(totals)
    summary["negative_balances"] = sum(v < 0 for v in totals)
    return dict(track_times=times, slot_balance=slots), summary


def export_audit(output=OUTPUT):
    counts, tracks, _ = field.load_field90()
    tables, summary = audit(counts, tracks)
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        field._csv(output / f"{name}.csv", rows)
    field._json(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    export_audit()
    print(OUTPUT)
