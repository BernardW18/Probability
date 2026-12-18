"""第二轮阶段 2。读取三张输入表，只向 results/audit 写入本阶段表格和摘要。"""
from itertools import groupby, pairwise, permutations
from statistics import mean, median

import field90_data as field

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


def adjacent(rows, group):
    """同日或同批、同窗，按点单开始时刻排序。中间可能有其他未观测订单。"""
    def key(r):
        return r[group], r["window"]

    ordered = sorted(rows, key=lambda r: (key(r), r["ordered_s"]))
    for _, block in groupby(ordered, key):
        for a, b in pairwise(block):
            yield dict(sheet=a["source_sheet"], day=a["day"], batch=a.get("batch"), window=a["window"],
                       row_1=a["source_row"], row_2=b["source_row"],
                       B1=a["ordered"], H1=a["picked_up"], B2=b["ordered"], H2=b["picked_up"],
                       B2_minus_B1=b["ordered_s"]-a["ordered_s"],
                       B2_minus_H1=b["ordered_s"]-a["picked_up_s"])


def cross_tables(tracks, services):
    """只在假定两表同日时比较同窗 [B,H)，相接的端点无正时长交集。"""
    batches = sorted({r["batch"] for r in services})
    matrix, pairs, assignments = [], [], []
    for day in field.DAYS:
        row = {"day": day}
        for batch in batches:
            before = len(pairs)
            for a in tracks:
                if a["day"] != day:
                    continue
                for b in services:
                    if b["batch"] != batch or a["window"] != b["window"]:
                        continue
                    seconds = min(a["picked_up_s"], b["picked_up_s"]) - max(a["ordered_s"], b["ordered_s"])
                    if seconds > 0:
                        pairs.append(dict(day=day, batch=batch, window=a["window"], overlap_s=seconds,
                                          track_row=a["source_row"], service_row=b["source_row"],
                                          track_B=a["ordered"], track_H=a["picked_up"],
                                          service_B=b["ordered"], service_H=b["picked_up"]))
            row[f"batch_{batch}"] = len(pairs) - before
        matrix.append(row)
    for order in permutations(batches):
        mapping = dict(zip(field.DAYS, order, strict=True))
        n = sum(r[f"batch_{mapping[r['day']]}"] for r in matrix)
        assignments.append(mapping | {"overlap_pairs": n})
    return matrix, pairs, assignments


def balance(first, last, flows, day_leaves):
    """每端快照取值一致时，守恒只给出 N+R。两个 R 上限均为条件假设。"""
    q0 = first["q_total"] if first else None
    q1 = last["q_total"] if last else None
    joins = sum(r["joins"] for r in flows)
    leaves = sum(r["leaves"] for r in flows)
    total = None if q0 is None or q1 is None else q0 + joins - q1
    valid = total is not None and total >= 0
    return dict(day=flows[0]["day"], start=flows[0]["start"], end=flows[-1]["end"],
                flow_first_row=flows[0]["source_row"], flow_last_row=flows[-1]["source_row"],
                q_start_row=first and first["source_row"], q_end_row=last and last["source_row"],
                Q_start=q0, Q_end=q1, J=joins, D_interval=leaves, D_day=day_leaves,
                N_plus_R=total, N_max=total if valid else None,
                N_min_if_day_cap=max(0, total-day_leaves) if valid else None,
                N_min_if_interval_cap=max(0, total-leaves) if valid else None)


def queue_tables(counts, services):
    slots, aligned, bounds, capacities = [], [], [], []
    minima = {}
    for w in field.WINDOWS:
        sample = [r for r in services if r["window"] == w]
        smallest = min(r["S"] for r in sample)
        if smallest <= 0:
            raise ValueError(f"{w} 无法由非正历时求串行上界")
        minima[w] = smallest, [r["source_row"] for r in sample if r["S"] == smallest]
    for day in field.DAYS:
        rows = [r for r in counts if r["day"] == day]
        day_leaves = sum(r["leaves"] for r in rows)
        for offset, label in enumerate(("格首", "格末")):
            snapshots = [None] + rows if offset else rows + [None]
            for i, flow in enumerate(rows):
                result = balance(snapshots[i], snapshots[i+1], [flow], day_leaves)
                slots.append(dict(alignment=label, slot=flow["slot"]) | result)
            for i, j in ((0, len(rows)-1), (3, 12)):
                result = balance(rows[i], rows[j], rows[i+offset:j+offset], day_leaves)
                aligned.append(dict(alignment=label, from_slot=i+1, to_slot=j+1) | result)

        # 格内时点未知。第 4、13 格之间只计完整的第 5–12 格，时间跨度放宽到 50 分钟。
        first, last = rows[3], rows[12]
        inside = rows[4:12]
        joins = sum(r["joins"] for r in inside)
        span = last["end_s"] - first["start_s"]
        lower = max(0, first["q_total"] + joins - day_leaves - last["q_total"])
        upper = 0
        for w, (smallest, refs) in minima.items():
            cap = 1 + span // smallest
            capacities.append(dict(day=day, window=w, span_max_s=span, min_S=smallest,
                                   service_rows=" ".join(map(str, refs)), serial_N_max=cap))
            upper += cap
        bounds.append(dict(day=day, day_first_row=rows[0]["source_row"], day_last_row=rows[-1]["source_row"],
                           q4_row=first["source_row"], q13_row=last["source_row"],
                           flow_first_row=inside[0]["source_row"], flow_last_row=inside[-1]["source_row"],
                           Q4=first["q_total"], J5_12=joins, D_day=day_leaves, Q13=last["q_total"],
                           span_max_s=span, L=lower, serial_U=upper, L_minus_U=lower-upper))
    return slots, aligned, bounds, capacities


def audit(counts, tracks, services):
    times = list(track_times(tracks))
    gaps = [*adjacent(tracks, "day"), *adjacent(services, "batch")]
    matrix, pairs, orders = cross_tables(tracks, services)
    slots, aligned, bounds, capacities = queue_tables(counts, services)
    tables = dict(track_times=times, adjacent_observations=gaps, overlap_matrix=matrix,
                  overlap_pairs=pairs, conditional_matches=orders, slot_balance=slots,
                  aligned_balance=aligned, bounds=bounds, serial_capacity=capacities)

    summary = {"threshold_s": LIMIT, "tracks": {}, "service_spacing": [], "adjacent_observations": {}}
    for k in "WST":
        values = [r[k] for r in times]
        summary["tracks"][k] = dict(n=len(values), sum_s=sum(values), mean_s=mean(values),
                                    median_s=median(values), gt240=sum(v > LIMIT for v in values))
    summary["crossing_track_rows"] = [r["track_row"] for r in times if r["crosses"]]
    summary["zero_residuals"] = {k: sum(r[k] == 0 for r in times)
                                 for k in ("T_minus_W_S", "W_minus_reported", "S_minus_reported", "W_minus_product")}
    for batch, block in groupby(services, key=lambda r: r["batch"]):
        rows = list(block)
        steps = [b["ordered_s"]-a["ordered_s"] for a, b in pairwise(rows)]
        summary["service_spacing"].append(dict(batch=batch, first_row=rows[0]["source_row"],
            last_row=rows[-1]["source_row"], first_B=rows[0]["ordered"], last_B=rows[-1]["ordered"],
            n_gaps=len(steps), distinct_gaps_s=sorted(set(steps))))
    for sheet in (field.TRACK, field.SERVICE):
        group = [r for r in gaps if r["sheet"] == sheet]
        summary["adjacent_observations"][sheet] = dict(n=len(group),
            B2_before_H1=sum(r["B2_minus_H1"] < 0 for r in group),
            distinct_B_gaps_s=sorted({r["B2_minus_B1"] for r in group}))
    summary["conditional_overlap_counts"] = [r["overlap_pairs"] for r in orders]
    summary["intervals_with_both_snapshots"] = sum(r["N_plus_R"] is not None for r in slots)
    summary["negative_balances"] = sum(r["N_plus_R"] < 0 for r in slots if r["N_plus_R"] is not None)
    summary["conditional_bounds"] = bounds
    return tables, summary


def export_audit(output=OUTPUT):
    tables, summary = audit(*field.load_field90())
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        # 即使零交叠，也保留带表头的空表。
        fields = ("day batch window overlap_s track_row service_row track_B track_H service_B service_H"
                  .split() if name == "overlap_pairs" else None)
        field._csv(output / f"{name}.csv", rows, fields)
    field._json(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    export_audit()
    print(OUTPUT)
