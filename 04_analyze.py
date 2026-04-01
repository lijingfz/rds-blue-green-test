#!/usr/bin/env python3
"""Step 4: Analyze workload logs and BG phase logs to produce impact report."""
import json
from datetime import datetime
from collections import defaultdict

WORKLOAD_LOG = "workload_log.jsonl"
PHASE_LOG = "bg_phases.jsonl"


def parse_ts(ts_str):
    return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))


def analyze():
    # Load workload log
    entries = []
    try:
        with open(WORKLOAD_LOG) as f:
            for line in f:
                if line.strip():
                    entries.append(json.loads(line))
    except FileNotFoundError:
        print(f"No {WORKLOAD_LOG} found. Run 02_workload.py first.")
        return

    # Load phase log
    phases = []
    try:
        with open(PHASE_LOG) as f:
            for line in f:
                if line.strip():
                    phases.append(json.loads(line))
    except FileNotFoundError:
        phases = []

    total = len(entries)
    if total == 0:
        print("No workload entries found.")
        return

    writes = [e for e in entries if e["op"] == "write"]
    reads = [e for e in entries if e["op"] == "read"]
    w_ok = [e for e in writes if e["ok"]]
    w_fail = [e for e in writes if not e["ok"]]
    r_ok = [e for e in reads if e["ok"]]
    r_fail = [e for e in reads if not e["ok"]]

    print("=" * 70)
    print("  RDS Blue/Green Deployment - Impact Report")
    print("=" * 70)

    # Time range
    if entries:
        t_start = entries[0]["ts"]
        t_end = entries[-1]["ts"]
        duration = (parse_ts(t_end) - parse_ts(t_start)).total_seconds()
        print(f"\nMonitoring period: {t_start} -> {t_end}")
        print(f"Duration: {duration:.0f}s ({duration/60:.1f} min)")

    # Overall stats
    print(f"\n--- Overall Stats ---")
    print(f"Total operations: {total}")
    print(f"  Writes: {len(writes)} (ok={len(w_ok)}, fail={len(w_fail)}, "
          f"fail_rate={len(w_fail)/max(len(writes),1)*100:.1f}%)")
    print(f"  Reads:  {len(reads)} (ok={len(r_ok)}, fail={len(r_fail)}, "
          f"fail_rate={len(r_fail)/max(len(reads),1)*100:.1f}%)")

    # Latency stats
    for label, ok_list in [("Write", w_ok), ("Read", r_ok)]:
        if ok_list:
            lats = [e["latency_ms"] for e in ok_list]
            lats.sort()
            print(f"\n  {label} latency (ms): "
                  f"min={lats[0]:.0f}, avg={sum(lats)/len(lats):.0f}, "
                  f"p50={lats[len(lats)//2]:.0f}, p95={lats[int(len(lats)*0.95)]:.0f}, "
                  f"p99={lats[int(len(lats)*0.99)]:.0f}, max={lats[-1]:.0f}")

    # Find downtime windows (consecutive failures)
    print(f"\n--- Downtime Analysis ---")
    failures = [e for e in entries if not e["ok"]]
    if not failures:
        print("No failures detected! Zero downtime.")
    else:
        # Group consecutive failures into windows
        windows = []
        win_start = parse_ts(failures[0]["ts"])
        win_end = win_start
        for i in range(1, len(failures)):
            t = parse_ts(failures[i]["ts"])
            prev = parse_ts(failures[i - 1]["ts"])
            if (t - prev).total_seconds() < 10:  # within 10s = same window
                win_end = t
            else:
                windows.append((win_start, win_end))
                win_start = t
                win_end = t
        windows.append((win_start, win_end))

        print(f"Total failure count: {len(failures)}")
        print(f"Downtime windows: {len(windows)}")
        for i, (ws, we) in enumerate(windows):
            dur = (we - ws).total_seconds()
            count = sum(1 for e in failures if ws <= parse_ts(e["ts"]) <= we)
            print(f"  Window {i+1}: {ws.isoformat()} -> {we.isoformat()} "
                  f"({dur:.1f}s, {count} failed ops)")

        # Total downtime
        total_down = sum((we - ws).total_seconds() for ws, we in windows)
        print(f"\nEstimated total downtime: {total_down:.1f}s ({total_down/60:.2f} min)")

    # Error types
    if failures:
        err_types = defaultdict(int)
        for e in failures:
            err = e.get("error", "unknown")[:80]
            err_types[err] += 1
        print(f"\n--- Error Types ---")
        for err, cnt in sorted(err_types.items(), key=lambda x: -x[1]):
            print(f"  [{cnt}x] {err}")

    # BG Phase timeline
    if phases:
        print(f"\n--- Blue/Green Phase Timeline ---")
        for p in phases:
            print(f"  [{p['ts']}] {p['phase']}: {p['detail']}")

        # Key durations
        create_start = next((p for p in phases if p["phase"] == "CREATE_START"), None)
        create_end = next((p for p in phases if p["phase"] == "CREATE_COMPLETE"), None)
        sw_start = next((p for p in phases if p["phase"] == "SWITCHOVER_START"), None)
        sw_end = next((p for p in phases if p["phase"] == "SWITCHOVER_COMPLETE"), None)

        print(f"\n--- Key Durations ---")
        if create_start and create_end:
            d = (parse_ts(create_end["ts"]) - parse_ts(create_start["ts"])).total_seconds()
            print(f"  Green env creation: {d/60:.1f} min")
        if sw_start and sw_end:
            d = (parse_ts(sw_end["ts"]) - parse_ts(sw_start["ts"])).total_seconds()
            print(f"  Switchover: {d/60:.1f} min")

    print(f"\n{'=' * 70}")


if __name__ == "__main__":
    analyze()
