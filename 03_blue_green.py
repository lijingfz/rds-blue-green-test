#!/usr/bin/env python3
"""Step 3: Create and manage Blue/Green deployment, monitor every phase."""
import time
import json
import sys
from datetime import datetime
import boto3
from config import *

rds = boto3.client("rds", region_name=REGION)
PHASE_LOG = "bg_phases.jsonl"
TIMELINE_FILE = "bg_timeline.txt"

_last_phase_time = [None]  # mutable for closure


def log_phase(phase, detail=""):
    now = datetime.utcnow()
    entry = {"ts": now.isoformat() + "Z", "phase": phase, "detail": detail}
    print(f"[{entry['ts']}] {phase}: {detail}")
    with open(PHASE_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")

    # Write human-readable timeline with step duration
    elapsed_str = ""
    if _last_phase_time[0]:
        delta = (now - _last_phase_time[0]).total_seconds()
        if delta >= 60:
            elapsed_str = f"  (+{delta/60:.1f} min)"
        else:
            elapsed_str = f"  (+{delta:.0f}s)"
    _last_phase_time[0] = now

    with open(TIMELINE_FILE, "a") as f:
        f.write(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}]{elapsed_str}  {phase}: {detail}\n")


def get_source_arn():
    resp = rds.describe_db_instances(DBInstanceIdentifier=DB_INSTANCE_ID)
    return resp["DBInstances"][0]["DBInstanceArn"]


def write_timeline_header():
    with open(TIMELINE_FILE, "w") as f:
        f.write("=" * 70 + "\n")
        f.write("  RDS Blue/Green Deployment Timeline\n")
        f.write(f"  Source: {DB_INSTANCE_ID} (MySQL {ENGINE_VERSION_SOURCE})\n")
        f.write(f"  Target: MySQL {ENGINE_VERSION_TARGET}\n")
        f.write(f"  Started: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n")
        f.write("=" * 70 + "\n\n")


def write_timeline_summary():
    """Append a summary section to the timeline file."""
    phases = []
    try:
        with open(PHASE_LOG) as f:
            for line in f:
                if line.strip():
                    phases.append(json.loads(line))
    except FileNotFoundError:
        return

    def ts(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))

    create_start = next((p for p in phases if p["phase"] == "CREATE_START"), None)
    create_end = next((p for p in phases if p["phase"] == "CREATE_COMPLETE"), None)
    sw_start = next((p for p in phases if p["phase"] == "SWITCHOVER_START"), None)
    sw_end = next((p for p in phases if p["phase"] == "SWITCHOVER_COMPLETE"), None)

    with open(TIMELINE_FILE, "a") as f:
        f.write("\n" + "=" * 70 + "\n")
        f.write("  Summary\n")
        f.write("=" * 70 + "\n")
        if create_start and create_end:
            d = (ts(create_end["ts"]) - ts(create_start["ts"])).total_seconds()
            f.write(f"  Green env creation:  {d/60:.1f} min ({d:.0f}s)\n")
        if sw_start and sw_end:
            d = (ts(sw_end["ts"]) - ts(sw_start["ts"])).total_seconds()
            f.write(f"  Switchover:          {d/60:.1f} min ({d:.0f}s)\n")
        if create_start and (sw_end or create_end):
            end = sw_end or create_end
            d = (ts(end["ts"]) - ts(create_start["ts"])).total_seconds()
            f.write(f"  Total elapsed:       {d/60:.1f} min ({d:.0f}s)\n")
        f.write("=" * 70 + "\n")

    print(f"Timeline report saved to: {TIMELINE_FILE}")


def create_blue_green():
    open(PHASE_LOG, "w").close()
    write_timeline_header()
    _last_phase_time[0] = None
    source_arn = get_source_arn()
    log_phase("CREATE_START", f"source={DB_INSTANCE_ID}, target_version={ENGINE_VERSION_TARGET}")
    t0 = time.time()

    resp = rds.create_blue_green_deployment(
        BlueGreenDeploymentName=BG_DEPLOYMENT_NAME,
        Source=source_arn,
        TargetEngineVersion=ENGINE_VERSION_TARGET,
    )
    bg_id = resp["BlueGreenDeployment"]["BlueGreenDeploymentIdentifier"]
    log_phase("CREATE_SUBMITTED", f"id={bg_id}")

    # Monitor creation
    while True:
        bg = rds.describe_blue_green_deployments(
            BlueGreenDeploymentIdentifier=bg_id
        )["BlueGreenDeployments"][0]
        status = bg["Status"]
        tasks = bg.get("Tasks", [])
        task_str = "; ".join(f"{t['Name']}={t['Status']}" for t in tasks) if tasks else "no tasks yet"
        log_phase("CREATE_PROGRESS", f"status={status}, tasks=[{task_str}]")
        if status == "AVAILABLE":
            break
        if status in ("INVALID", "DELETE_IN_PROGRESS"):
            log_phase("CREATE_FAILED", f"status={status}")
            sys.exit(1)
        time.sleep(30)

    elapsed = (time.time() - t0) / 60
    log_phase("CREATE_COMPLETE", f"Green env ready in {elapsed:.1f} min")
    return bg_id


def switchover(bg_id):
    log_phase("SWITCHOVER_START", f"id={bg_id}")
    t0 = time.time()

    rds.switchover_blue_green_deployment(
        BlueGreenDeploymentIdentifier=bg_id,
        SwitchoverTimeout=300,
    )

    while True:
        bg = rds.describe_blue_green_deployments(
            BlueGreenDeploymentIdentifier=bg_id
        )["BlueGreenDeployments"][0]
        status = bg["Status"]
        tasks = bg.get("Tasks", [])
        task_str = "; ".join(f"{t['Name']}={t['Status']}" for t in tasks) if tasks else ""
        log_phase("SWITCHOVER_PROGRESS", f"status={status}, tasks=[{task_str}]")
        if status == "SWITCHOVER_COMPLETED":
            break
        if "FAIL" in status.upper() or "INVALID" in status.upper():
            log_phase("SWITCHOVER_FAILED", f"status={status}")
            sys.exit(1)
        time.sleep(15)

    elapsed = (time.time() - t0) / 60
    log_phase("SWITCHOVER_COMPLETE", f"Switchover done in {elapsed:.1f} min")
    return bg_id


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("create", "switchover", "all", "status"):
        print("Usage: python 03_blue_green.py <create|switchover|all|status>")
        print("  create     - Create blue/green deployment (clone + upgrade)")
        print("  switchover - Perform the switchover (brief downtime)")
        print("  all        - Run create then switchover")
        print("  status     - Show current BG deployment status")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "status":
        bgs = rds.describe_blue_green_deployments()["BlueGreenDeployments"]
        for bg in bgs:
            print(json.dumps({
                "id": bg["BlueGreenDeploymentIdentifier"],
                "name": bg["BlueGreenDeploymentName"],
                "status": bg["Status"],
                "source": bg.get("Source", ""),
                "target": bg.get("Target", ""),
                "tasks": bg.get("Tasks", []),
            }, indent=2))
        if not bgs:
            print("No blue/green deployments found.")
        return

    if cmd in ("create", "all"):
        bg_id = create_blue_green()

    if cmd == "switchover":
        bgs = rds.describe_blue_green_deployments()["BlueGreenDeployments"]
        bg_id = next(b["BlueGreenDeploymentIdentifier"] for b in bgs
                     if b["BlueGreenDeploymentName"] == BG_DEPLOYMENT_NAME)

    if cmd in ("switchover", "all"):
        switchover(bg_id)

    write_timeline_summary()
    print(f"\nPhase log saved to: {PHASE_LOG}")
    print("Run 04_analyze.py for full impact report.")


if __name__ == "__main__":
    main()
