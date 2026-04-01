#!/usr/bin/env python3
"""Step 5: One-click cleanup - delete ALL test resources."""
import time
import sys
import boto3
from config import *

rds = boto3.client("rds", region_name=REGION)
ec2 = boto3.client("ec2", region_name=REGION)


def delete_bg_deployments():
    print("[1/4] Deleting blue/green deployments...")
    bgs = rds.describe_blue_green_deployments()["BlueGreenDeployments"]
    for bg in bgs:
        if bg["BlueGreenDeploymentName"] == BG_DEPLOYMENT_NAME:
            bg_id = bg["BlueGreenDeploymentIdentifier"]
            status = bg["Status"]
            print(f"  Deleting BG deployment {bg_id} (status={status})")
            try:
                rds.delete_blue_green_deployment(
                    BlueGreenDeploymentIdentifier=bg_id,
                    DeleteTarget=True,
                )
            except Exception as e:
                print(f"  Warning: {e}")
    # Wait for BG deployments to be gone
    for _ in range(60):
        bgs = rds.describe_blue_green_deployments()["BlueGreenDeployments"]
        remaining = [b for b in bgs if b["BlueGreenDeploymentName"] == BG_DEPLOYMENT_NAME]
        if not remaining:
            break
        print(f"  Waiting for BG deletion... ({remaining[0]['Status']})")
        time.sleep(15)


def delete_all_instances():
    print("[2/4] Deleting all RDS instances...")
    # List all instances with our naming pattern
    instances = rds.describe_db_instances()["DBInstances"]
    targets = [i for i in instances if i["DBInstanceIdentifier"].startswith("bg-test")]

    # Delete replicas first
    replicas = [i for i in targets if i.get("ReadReplicaSourceDBInstanceIdentifier")]
    primaries = [i for i in targets if not i.get("ReadReplicaSourceDBInstanceIdentifier")]

    for inst in replicas + primaries:
        iid = inst["DBInstanceIdentifier"]
        status = inst["DBInstanceStatus"]
        if status == "deleting":
            print(f"  {iid} already deleting")
            continue
        print(f"  Deleting {iid} (status={status})")
        try:
            rds.delete_db_instance(
                DBInstanceIdentifier=iid,
                SkipFinalSnapshot=True,
                DeleteAutomatedBackups=True,
            )
        except Exception as e:
            print(f"  Warning: {e}")

    # Wait for all to be gone
    for _ in range(120):
        instances = rds.describe_db_instances()["DBInstances"]
        remaining = [i for i in instances if i["DBInstanceIdentifier"].startswith("bg-test")]
        if not remaining:
            break
        names = [f"{i['DBInstanceIdentifier']}({i['DBInstanceStatus']})" for i in remaining]
        print(f"  Waiting... {', '.join(names)}")
        time.sleep(30)
    print("  All instances deleted.")


def delete_subnet_group():
    print("[3/4] Deleting subnet group...")
    try:
        rds.delete_db_subnet_group(DBSubnetGroupName=SUBNET_GROUP_NAME)
        print(f"  Deleted {SUBNET_GROUP_NAME}")
    except Exception as e:
        print(f"  {e}")


def delete_security_group():
    print("[4/4] Deleting security group...")
    try:
        sgs = ec2.describe_security_groups(
            Filters=[{"Name": "group-name", "Values": [SG_NAME]}]
        )["SecurityGroups"]
        for sg in sgs:
            ec2.delete_security_group(GroupId=sg["GroupId"])
            print(f"  Deleted {sg['GroupId']}")
    except Exception as e:
        print(f"  {e}")


def main():
    print("=" * 50)
    print("  CLEANUP: Deleting ALL test resources")
    print("=" * 50)

    if "--yes" not in sys.argv:
        confirm = input("\nThis will delete ALL bg-test RDS resources. Type 'yes' to confirm: ")
        if confirm != "yes":
            print("Aborted.")
            return

    t0 = time.time()
    delete_bg_deployments()
    delete_all_instances()
    delete_subnet_group()
    delete_security_group()
    print(f"\n=== Cleanup complete in {(time.time()-t0)/60:.1f} min ===")


if __name__ == "__main__":
    main()
