#!/usr/bin/env python3
"""Step 1: Create RDS MySQL 8 with Multi-AZ + 2 read replicas, load test data."""
import time
import boto3
from config import *

rds = boto3.client("rds", region_name=REGION)
ec2 = boto3.client("ec2", region_name=REGION)


def create_security_group():
    print("[1/5] Creating security group...")
    try:
        resp = ec2.create_security_group(
            GroupName=SG_NAME,
            Description="RDS blue-green test SG",
            VpcId=VPC_ID,
        )
        sg_id = resp["GroupId"]
    except ec2.exceptions.ClientError as e:
        if "InvalidGroup.Duplicate" in str(e):
            sg_id = ec2.describe_security_groups(
                Filters=[{"Name": "group-name", "Values": [SG_NAME]}]
            )["SecurityGroups"][0]["GroupId"]
        else:
            raise
    # Allow MySQL from anywhere (test only) - ensure rule exists
    try:
        ec2.authorize_security_group_ingress(
            GroupId=sg_id,
            IpPermissions=[{"IpProtocol": "tcp", "FromPort": 3306, "ToPort": 3306,
                            "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}],
        )
    except ec2.exceptions.ClientError as e:
        if "InvalidPermission.Duplicate" not in str(e):
            # Rule doesn't exist but different error; also try cleaning stale rules
            existing = ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]
            for perm in existing.get("IpPermissions", []):
                ec2.revoke_security_group_ingress(GroupId=sg_id, IpPermissions=[perm])
            ec2.authorize_security_group_ingress(
                GroupId=sg_id,
                IpPermissions=[{"IpProtocol": "tcp", "FromPort": 3306, "ToPort": 3306,
                                "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}],
            )
    print(f"  SG: {sg_id}")
    return sg_id


def create_subnet_group():
    print("[2/5] Creating DB subnet group...")
    try:
        rds.create_db_subnet_group(
            DBSubnetGroupName=SUBNET_GROUP_NAME,
            DBSubnetGroupDescription="BG test subnet group",
            SubnetIds=SUBNET_IDS,
        )
    except rds.exceptions.DBSubnetGroupAlreadyExistsFault:
        pass
    print(f"  Subnet group: {SUBNET_GROUP_NAME}")


def wait_for_instance(instance_id, target="available"):
    while True:
        status = rds.describe_db_instances(DBInstanceIdentifier=instance_id)[
            "DBInstances"
        ][0]["DBInstanceStatus"]
        print(f"  {instance_id}: {status}")
        if status == target:
            return
        time.sleep(30)


def create_primary(sg_id):
    print("[3/5] Creating primary instance (Multi-AZ)...")
    try:
        rds.create_db_instance(
            DBInstanceIdentifier=DB_INSTANCE_ID,
            DBInstanceClass=DB_INSTANCE_CLASS,
            Engine="mysql",
            EngineVersion=ENGINE_VERSION_SOURCE,
            MasterUsername=DB_USER,
            MasterUserPassword=DB_PASSWORD,
            DBName=DB_NAME,
            AllocatedStorage=50,
            MultiAZ=True,
            PubliclyAccessible=True,
            VpcSecurityGroupIds=[sg_id],
            DBSubnetGroupName=SUBNET_GROUP_NAME,
            BackupRetentionPeriod=1,
            StorageType="gp3",
            Tags=[{"Key": "Project", "Value": "bg-test"}],
        )
    except rds.exceptions.DBInstanceAlreadyExistsFault:
        print("  Primary already exists, skipping creation.")
    wait_for_instance(DB_INSTANCE_ID)
    endpoint = rds.describe_db_instances(DBInstanceIdentifier=DB_INSTANCE_ID)[
        "DBInstances"
    ][0]["Endpoint"]["Address"]
    print(f"  Primary endpoint: {endpoint}")
    return endpoint


def create_read_replicas():
    print("[4/5] Creating 2 read replicas...")
    for rid in READ_REPLICA_IDS:
        try:
            rds.create_db_instance_read_replica(
                DBInstanceIdentifier=rid,
                SourceDBInstanceIdentifier=DB_INSTANCE_ID,
                DBInstanceClass=DB_INSTANCE_CLASS,
                PubliclyAccessible=True,
            )
        except rds.exceptions.DBInstanceAlreadyExistsFault:
            print(f"  {rid} already exists, skipping.")
    for rid in READ_REPLICA_IDS:
        wait_for_instance(rid)
    print("  All replicas available.")


def load_test_data(endpoint):
    print("[5/5] Loading ~50000 rows of test data...")
    import pymysql

    conn = pymysql.connect(host=endpoint, user=DB_USER, password=DB_PASSWORD,
                           database=DB_NAME, connect_timeout=30)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INT AUTO_INCREMENT PRIMARY KEY,
            customer_name VARCHAR(100),
            product VARCHAR(100),
            quantity INT,
            price DECIMAL(10,2),
            status VARCHAR(20),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_status (status),
            INDEX idx_created (created_at)
        )
    """)
    conn.commit()

    batch = 5000
    total = 50000
    for i in range(0, total, batch):
        values = []
        for j in range(batch):
            n = i + j
            values.append(
                f"('customer_{n}','product_{n%200}',{n%50+1},{(n%500)*1.5+0.99},"
                f"'{'active' if n%3 else 'completed'}')"
            )
        cur.execute(f"INSERT INTO orders (customer_name,product,quantity,price,status) VALUES {','.join(values)}")
        conn.commit()
        print(f"  Inserted {min(i+batch, total)}/{total}")

    cur.execute("SELECT COUNT(*) FROM orders")
    print(f"  Total rows: {cur.fetchone()[0]}")
    conn.close()


def main():
    t0 = time.time()
    sg_id = create_security_group()
    create_subnet_group()
    endpoint = create_primary(sg_id)
    create_read_replicas()
    load_test_data(endpoint)
    print(f"\n=== Setup complete in {(time.time()-t0)/60:.1f} min ===")
    # Save endpoint for other scripts
    with open("endpoint.txt", "w") as f:
        f.write(endpoint)


if __name__ == "__main__":
    main()
