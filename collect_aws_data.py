"""
collect_aws_data.py
Queries AWS APIs via boto3 and writes aws_data.json.
Run: python collect_aws_data.py
"""

import boto3
import json
import datetime
import sys


def json_serializer(obj):
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")


class AWSDataCollector:
    def __init__(self, region="us-east-1"):
        self.region = region
        self.session = boto3.session.Session(region_name=region)
        self.data = {}

    def safe(self, label, fn):
        print(f"  Collecting {label}...", end=" ", flush=True)
        try:
            result = fn()
            count = len(result) if isinstance(result, list) else "?"
            print(f"{count} items")
            self.data[label] = result
        except Exception as e:
            print(f"WARNING: {e}")
            self.data[label] = []

    def paginate(self, client, method, result_key, **kwargs):
        results = []
        paginator = client.get_paginator(method)
        for page in paginator.paginate(**kwargs):
            results.extend(page.get(result_key, []))
        return results

    def collect_ec2(self):
        ec2 = self.session.client("ec2")

        self.safe("vpcs", lambda: self.paginate(ec2, "describe_vpcs", "Vpcs"))
        self.safe("subnets", lambda: self.paginate(ec2, "describe_subnets", "Subnets"))
        self.safe("internet_gateways", lambda: self.paginate(ec2, "describe_internet_gateways", "InternetGateways"))
        self.safe("nat_gateways", lambda: self.paginate(ec2, "describe_nat_gateways", "NatGateways"))
        self.safe("route_tables", lambda: self.paginate(ec2, "describe_route_tables", "RouteTables"))
        self.safe("security_groups", lambda: self.paginate(ec2, "describe_security_groups", "SecurityGroups"))
        self.safe("network_acls", lambda: self.paginate(ec2, "describe_network_acls", "NetworkAcls"))
        self.safe("vpc_peering", lambda: self.paginate(ec2, "describe_vpc_peering_connections", "VpcPeeringConnections"))
        self.safe("vpn_gateways", lambda: ec2.describe_vpn_gateways()["VpnGateways"])
        self.safe("elastic_ips", lambda: ec2.describe_addresses()["Addresses"])
        self.safe("vpc_endpoints", lambda: self.paginate(ec2, "describe_vpc_endpoints", "VpcEndpoints"))
        self.safe("network_interfaces", lambda: self.paginate(ec2, "describe_network_interfaces", "NetworkInterfaces"))

        # Instances - flatten reservations
        def get_instances():
            reservations = self.paginate(ec2, "describe_instances", "Reservations")
            instances = []
            for r in reservations:
                instances.extend(r.get("Instances", []))
            return instances

        self.safe("instances", get_instances)

        # Transit Gateways
        def get_tgws():
            try:
                return self.paginate(ec2, "describe_transit_gateways", "TransitGateways")
            except Exception:
                return []

        self.safe("transit_gateways", get_tgws)

    def collect_elb(self):
        elbv2 = self.session.client("elbv2")
        elb = self.session.client("elb")

        self.safe("load_balancers", lambda: self.paginate(elbv2, "describe_load_balancers", "LoadBalancers"))
        self.safe("target_groups", lambda: self.paginate(elbv2, "describe_target_groups", "TargetGroups"))
        self.safe("classic_elbs", lambda: self.paginate(elb, "describe_load_balancers", "LoadBalancerDescriptions"))

    def collect_rds(self):
        rds = self.session.client("rds")

        self.safe("db_instances", lambda: self.paginate(rds, "describe_db_instances", "DBInstances"))
        self.safe("db_clusters", lambda: self.paginate(rds, "describe_db_clusters", "DBClusters"))
        self.safe("db_subnet_groups", lambda: self.paginate(rds, "describe_db_subnet_groups", "DBSubnetGroups"))

    def collect_lambda(self):
        lmb = self.session.client("lambda")
        self.safe("lambda_functions", lambda: self.paginate(lmb, "list_functions", "Functions"))

    def collect_ecs(self):
        ecs = self.session.client("ecs")

        def get_clusters():
            arns = []
            paginator = ecs.get_paginator("list_clusters")
            for page in paginator.paginate():
                arns.extend(page.get("clusterArns", []))
            if not arns:
                return []
            # Describe in batches of 100
            clusters = []
            for i in range(0, len(arns), 100):
                resp = ecs.describe_clusters(clusters=arns[i:i+100])
                clusters.extend(resp.get("clusters", []))
            return clusters

        def get_services():
            cluster_arns = []
            paginator = ecs.get_paginator("list_clusters")
            for page in paginator.paginate():
                cluster_arns.extend(page.get("clusterArns", []))

            all_services = []
            for cluster_arn in cluster_arns:
                svc_arns = []
                paginator2 = ecs.get_paginator("list_services")
                for page in paginator2.paginate(cluster=cluster_arn):
                    svc_arns.extend(page.get("serviceArns", []))
                for i in range(0, len(svc_arns), 10):
                    resp = ecs.describe_services(cluster=cluster_arn, services=svc_arns[i:i+10])
                    all_services.extend(resp.get("services", []))
            return all_services

        self.safe("ecs_clusters", get_clusters)
        self.safe("ecs_services", get_services)

    def collect_s3(self):
        s3 = self.session.client("s3")
        self.safe("s3_buckets", lambda: s3.list_buckets().get("Buckets", []))

    def collect_iam(self):
        iam = self.session.client("iam")
        self.safe("iam_roles", lambda: self.paginate(iam, "list_roles", "Roles"))

    def collect_asg(self):
        asg = self.session.client("autoscaling")
        self.safe("auto_scaling_groups", lambda: self.paginate(
            asg, "describe_auto_scaling_groups", "AutoScalingGroups"))

    def collect_cfn(self):
        cfn = self.session.client("cloudformation")
        self.safe("cloudformation_stacks", lambda: self.paginate(cfn, "describe_stacks", "Stacks"))

    def run(self):
        print("=" * 60)
        print(f"AWS Data Collector  |  Region: {self.region}")
        print("=" * 60)

        # Verify credentials first
        sts = self.session.client("sts")
        try:
            identity = sts.get_caller_identity()
            print(f"Identity: {identity.get('Arn', 'unknown')}\n")
        except Exception as e:
            print(f"ERROR: Cannot authenticate - {e}")
            sys.exit(1)

        print("[EC2 / VPC]")
        self.collect_ec2()
        print("\n[Load Balancers]")
        self.collect_elb()
        print("\n[RDS]")
        self.collect_rds()
        print("\n[Lambda]")
        self.collect_lambda()
        print("\n[ECS]")
        self.collect_ecs()
        print("\n[S3]")
        self.collect_s3()
        print("\n[IAM]")
        self.collect_iam()
        print("\n[Auto Scaling]")
        self.collect_asg()
        print("\n[CloudFormation]")
        self.collect_cfn()

        self.data["_meta"] = {
            "region": self.region,
            "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
            "account": identity.get("Account", ""),
            "arn": identity.get("Arn", ""),
        }

        output_path = "aws_data.json"
        with open(output_path, "w") as f:
            json.dump(self.data, f, default=json_serializer, indent=2)

        print(f"\n{'='*60}")
        print(f"Done. Data written to {output_path}")
        print(f"{'='*60}")


if __name__ == "__main__":
    region = sys.argv[1] if len(sys.argv) > 1 else "us-east-1"
    collector = AWSDataCollector(region=region)
    collector.run()
