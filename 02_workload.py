#!/usr/bin/env python3
"""Step 2: Continuous workload simulator - writes & reads against the primary DB.
Records latency, errors, and connection failures with timestamps."""
import time
import signal
import sys
import json
import random
import threading
from datetime import datetime
import pymysql
from config import *

STOP = threading.Event()
LOG_FILE = "workload_log.jsonl"


def get_endpoint():
    with open("endpoint.txt") as f:
        return f.read().strip()


def connect(endpoint):
    return pymysql.connect(host=endpoint, user=DB_USER, password=DB_PASSWORD,
                           database=DB_NAME, connect_timeout=5, read_timeout=5,
                           write_timeout=5)


def log(entry):
    entry["ts"] = datetime.utcnow().isoformat() + "Z"
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def writer(endpoint):
    """Continuous INSERT workload."""
    seq = 0
    while not STOP.is_set():
        t0 = time.time()
        try:
            conn = connect(endpoint)
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO orders (customer_name,product,quantity,price,status) "
                "VALUES (%s,%s,%s,%s,%s)",
                (f"live_cust_{seq}", f"prod_{random.randint(1,100)}",
                 random.randint(1, 20), round(random.uniform(1, 500), 2), "active"),
            )
            conn.commit()
            latency = time.time() - t0
            log({"op": "write", "seq": seq, "latency_ms": round(latency * 1000, 1), "ok": True})
            conn.close()
            seq += 1
        except Exception as e:
            latency = time.time() - t0
            log({"op": "write", "seq": seq, "latency_ms": round(latency * 1000, 1),
                 "ok": False, "error": str(e)[:200]})
            seq += 1
        time.sleep(0.5)


def reader(endpoint):
    """Continuous SELECT workload."""
    seq = 0
    while not STOP.is_set():
        t0 = time.time()
        try:
            conn = connect(endpoint)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM orders WHERE status='active'")
            cur.fetchone()
            cur.execute(f"SELECT * FROM orders ORDER BY id DESC LIMIT 10")
            cur.fetchall()
            latency = time.time() - t0
            log({"op": "read", "seq": seq, "latency_ms": round(latency * 1000, 1), "ok": True})
            conn.close()
            seq += 1
        except Exception as e:
            latency = time.time() - t0
            log({"op": "read", "seq": seq, "latency_ms": round(latency * 1000, 1),
                 "ok": False, "error": str(e)[:200]})
            seq += 1
        time.sleep(0.3)


def print_stats():
    """Print live stats every 10 seconds."""
    while not STOP.is_set():
        time.sleep(10)
        try:
            with open(LOG_FILE) as f:
                lines = f.readlines()
            recent = [json.loads(l) for l in lines[-100:]]
            writes = [e for e in recent if e["op"] == "write"]
            reads = [e for e in recent if e["op"] == "read"]
            w_ok = sum(1 for e in writes if e["ok"])
            r_ok = sum(1 for e in reads if e["ok"])
            w_lat = [e["latency_ms"] for e in writes if e["ok"]]
            r_lat = [e["latency_ms"] for e in reads if e["ok"]]
            now = datetime.utcnow().strftime("%H:%M:%S")
            print(f"[{now}] W: {w_ok}/{len(writes)} ok, "
                  f"avg {sum(w_lat)/max(len(w_lat),1):.0f}ms | "
                  f"R: {r_ok}/{len(reads)} ok, "
                  f"avg {sum(r_lat)/max(len(r_lat),1):.0f}ms")
        except Exception:
            pass


def main():
    endpoint = get_endpoint()
    print(f"Starting workload against: {endpoint}")
    print(f"Logging to: {LOG_FILE}")
    print("Press Ctrl+C to stop.\n")

    # Clear old log
    open(LOG_FILE, "w").close()

    signal.signal(signal.SIGINT, lambda *_: STOP.set())

    threads = [
        threading.Thread(target=writer, args=(endpoint,), daemon=True),
        threading.Thread(target=reader, args=(endpoint,), daemon=True),
        threading.Thread(target=print_stats, daemon=True),
    ]
    for t in threads:
        t.start()

    STOP.wait()
    print("\nStopping workload...")
    time.sleep(2)
    print("Done. Run 04_analyze.py to see impact report.")


if __name__ == "__main__":
    main()
