REGION = "us-west-2"
DB_INSTANCE_ID = "bg-test-primary"
READ_REPLICA_IDS = ["bg-test-replica-1", "bg-test-replica-2"]
SUBNET_GROUP_NAME = "bg-test-subnet-group"
SG_NAME = "bg-test-sg"
DB_NAME = "testdb"
DB_USER = "admin"
DB_PASSWORD = "TestBgDeploy2024!"
DB_INSTANCE_CLASS = "db.m7g.large"
ENGINE_VERSION_SOURCE = "8.0.40"
ENGINE_VERSION_TARGET = "8.0.45"
BG_DEPLOYMENT_NAME = "bg-test-deployment"
VPC_ID = "vpc-0f7f234ba0e8969e3"
SUBNET_IDS = [
    "subnet-03f95ae011a7f81bd",  # us-west-2a (public)
    "subnet-0475a652284345d68",  # us-west-2b (public)
    "subnet-0561e7186ba4cebd7",  # us-west-2c (public)
]
