"""
generate_resource_map.py
Reads aws_data.json and emits resource_map.html — a searchable inventory.
Run: python generate_resource_map.py
"""

import json
import sys
import html as html_mod


def load_data(path="aws_data.json"):
    with open(path) as f:
        return json.load(f)


def get_name(tags, fallback=""):
    for t in tags or []:
        if t.get("Key") == "Name":
            return t.get("Value", fallback)
    return fallback


def esc(s):
    return html_mod.escape(str(s or ""))


def status_class(status):
    s = str(status).lower()
    if s in ("running", "available", "active", "healthy", "create_complete"):
        return "status-ok"
    if s in ("stopped", "failed", "error", "delete_complete", "rollback_complete"):
        return "status-err"
    return "status-warn"


def build_section(title, rows, columns):
    """columns: list of (header, key_or_callable)"""
    if not rows:
        return ""
    count = len(rows)
    section_id = title.lower().replace(" ", "_").replace("/", "_")

    thead = "".join(f"<th>{esc(c[0])}</th>" for c in columns)
    tbody_rows = []
    for row in rows:
        cells = []
        for col in columns:
            key = col[1]
            if callable(key):
                val = key(row)
            else:
                val = row.get(key, "") if isinstance(row, dict) else ""
            # Status column gets color
            if col[0].lower() in ("state", "status", "stack status"):
                cls = status_class(val)
                cells.append(f'<td><span class="{cls}">{esc(val)}</span></td>')
            else:
                cells.append(f"<td>{esc(val)}</td>")
        tbody_rows.append(f'<tr>{"".join(cells)}</tr>')

    tbody = "\n".join(tbody_rows)
    return f"""
<div class="section" id="sec_{section_id}">
  <div class="section-header" onclick="toggleSection('{section_id}')">
    <span class="section-title">{esc(title)}</span>
    <span class="badge">{count}</span>
    <span class="chevron" id="chev_{section_id}">&#9660;</span>
  </div>
  <div class="section-body" id="body_{section_id}">
    <table>
      <thead><tr>{thead}</tr></thead>
      <tbody>{tbody}</tbody>
    </table>
  </div>
</div>
"""


def generate_html(data):
    meta = data.get("_meta", {})
    region = meta.get("region", "")
    timestamp = meta.get("timestamp", "")
    account = meta.get("account", "")

    sections = []

    # ── EC2 Instances ────────────────────────────────────────────────────────
    instances = data.get("instances", [])
    sections.append(build_section("EC2 Instances", instances, [
        ("Instance ID",  "InstanceId"),
        ("Name",         lambda r: get_name(r.get("Tags"))),
        ("Type",         "InstanceType"),
        ("State",        lambda r: r.get("State", {}).get("Name", "")),
        ("Private IP",   "PrivateIpAddress"),
        ("Public IP",    "PublicIpAddress"),
        ("VPC",          "VpcId"),
        ("Subnet",       "SubnetId"),
        ("AMI",          "ImageId"),
        ("Key Pair",     "KeyName"),
    ]))

    # ── VPCs ────────────────────────────────────────────────────────────────
    vpcs = data.get("vpcs", [])
    sections.append(build_section("VPCs", vpcs, [
        ("VPC ID",       "VpcId"),
        ("Name",         lambda r: get_name(r.get("Tags"))),
        ("CIDR",         "CidrBlock"),
        ("State",        "State"),
        ("Default",      lambda r: str(r.get("IsDefault", False))),
        ("Tenancy",      lambda r: r.get("InstanceTenancy", "")),
    ]))

    # ── Subnets ─────────────────────────────────────────────────────────────
    subnets = data.get("subnets", [])
    sections.append(build_section("Subnets", subnets, [
        ("Subnet ID",    "SubnetId"),
        ("Name",         lambda r: get_name(r.get("Tags"))),
        ("VPC",          "VpcId"),
        ("CIDR",         "CidrBlock"),
        ("AZ",           "AvailabilityZone"),
        ("Available IPs","AvailableIpAddressCount"),
        ("Auto-assign IP",lambda r: str(r.get("MapPublicIpOnLaunch", False))),
    ]))

    # ── Security Groups ──────────────────────────────────────────────────────
    sgs = data.get("security_groups", [])
    sections.append(build_section("Security Groups", sgs, [
        ("SG ID",        "GroupId"),
        ("Name",         "GroupName"),
        ("VPC",          "VpcId"),
        ("Description",  "Description"),
        ("Inbound Rules",lambda r: str(len(r.get("IpPermissions", [])))),
        ("Outbound Rules",lambda r: str(len(r.get("IpPermissionsEgress", [])))),
    ]))

    # ── Internet Gateways ────────────────────────────────────────────────────
    igws = data.get("internet_gateways", [])
    sections.append(build_section("Internet Gateways", igws, [
        ("IGW ID",       "InternetGatewayId"),
        ("Name",         lambda r: get_name(r.get("Tags"))),
        ("Attached VPC", lambda r: ", ".join(
            a.get("VpcId", "") for a in r.get("Attachments", []))),
        ("State",        lambda r: ", ".join(
            a.get("State", "") for a in r.get("Attachments", []))),
    ]))

    # ── NAT Gateways ─────────────────────────────────────────────────────────
    nats = data.get("nat_gateways", [])
    sections.append(build_section("NAT Gateways", nats, [
        ("NAT GW ID",    "NatGatewayId"),
        ("Name",         lambda r: get_name(r.get("Tags"))),
        ("State",        "State"),
        ("VPC",          "VpcId"),
        ("Subnet",       "SubnetId"),
        ("Public IP",    lambda r: next(
            (a.get("PublicIp","") for a in r.get("NatGatewayAddresses",[])), "")),
        ("Private IP",   lambda r: next(
            (a.get("PrivateIp","") for a in r.get("NatGatewayAddresses",[])), "")),
    ]))

    # ── Load Balancers (ALB/NLB) ─────────────────────────────────────────────
    lbs = data.get("load_balancers", [])
    sections.append(build_section("Load Balancers (ALB/NLB)", lbs, [
        ("Name",         "LoadBalancerName"),
        ("Type",         "Type"),
        ("State",        lambda r: r.get("State", {}).get("Code", "")),
        ("Scheme",       "Scheme"),
        ("VPC",          "VpcId"),
        ("DNS",          "DNSName"),
        ("AZs",          lambda r: ", ".join(
            az.get("ZoneName","") for az in r.get("AvailabilityZones",[]))),
    ]))

    # ── Classic ELBs ─────────────────────────────────────────────────────────
    classic = data.get("classic_elbs", [])
    sections.append(build_section("Classic Load Balancers", classic, [
        ("Name",         "LoadBalancerName"),
        ("State",        lambda r: "available"),
        ("Scheme",       "Scheme"),
        ("VPC",          "VPCId"),
        ("DNS",          "DNSName"),
        ("Instances",    lambda r: str(len(r.get("Instances", [])))),
    ]))

    # ── RDS Instances ─────────────────────────────────────────────────────────
    dbs = data.get("db_instances", [])
    sections.append(build_section("RDS Instances", dbs, [
        ("DB Identifier","DBInstanceIdentifier"),
        ("Engine",       lambda r: f"{r.get('Engine','')} {r.get('EngineVersion','')}"),
        ("State",        "DBInstanceStatus"),
        ("Class",        "DBInstanceClass"),
        ("Multi-AZ",     lambda r: str(r.get("MultiAZ", False))),
        ("Endpoint",     lambda r: r.get("Endpoint", {}).get("Address", "")),
        ("Port",         lambda r: str(r.get("Endpoint", {}).get("Port", ""))),
        ("VPC",          lambda r: r.get("DBSubnetGroup", {}).get("VpcId", "")),
    ]))

    # ── RDS Clusters ─────────────────────────────────────────────────────────
    clusters = data.get("db_clusters", [])
    sections.append(build_section("RDS Clusters", clusters, [
        ("Cluster ID",   "DBClusterIdentifier"),
        ("Engine",       lambda r: f"{r.get('Engine','')} {r.get('EngineVersion','')}"),
        ("State",        "Status"),
        ("Multi-AZ",     lambda r: str(r.get("MultiAZ", False))),
        ("Endpoint",     "Endpoint"),
        ("Members",      lambda r: str(len(r.get("DBClusterMembers", [])))),
    ]))

    # ── Lambda Functions ──────────────────────────────────────────────────────
    lambdas = data.get("lambda_functions", [])
    sections.append(build_section("Lambda Functions", lambdas, [
        ("Function Name","FunctionName"),
        ("Runtime",      "Runtime"),
        ("State",        lambda r: r.get("State", "Active")),
        ("Memory (MB)",  "MemorySize"),
        ("Timeout (s)",  "Timeout"),
        ("Handler",      "Handler"),
        ("VPC",          lambda r: r.get("VpcConfig", {}).get("VpcId", "")),
        ("Description",  "Description"),
    ]))

    # ── ECS Clusters ─────────────────────────────────────────────────────────
    ecs_clusters = data.get("ecs_clusters", [])
    sections.append(build_section("ECS Clusters", ecs_clusters, [
        ("Cluster Name", "clusterName"),
        ("State",        "status"),
        ("Running Tasks","runningTasksCount"),
        ("Pending Tasks","pendingTasksCount"),
        ("Services",     "activeServicesCount"),
        ("Registered Instances","registeredContainerInstancesCount"),
    ]))

    # ── ECS Services ─────────────────────────────────────────────────────────
    ecs_services = data.get("ecs_services", [])
    sections.append(build_section("ECS Services", ecs_services, [
        ("Service Name", "serviceName"),
        ("State",        "status"),
        ("Cluster",      lambda r: r.get("clusterArn", "").split("/")[-1]),
        ("Desired",      "desiredCount"),
        ("Running",      "runningCount"),
        ("Pending",      "pendingCount"),
        ("Launch Type",  "launchType"),
        ("Task Def",     lambda r: r.get("taskDefinition", "").split("/")[-1]),
    ]))

    # ── S3 Buckets ────────────────────────────────────────────────────────────
    buckets = data.get("s3_buckets", [])
    sections.append(build_section("S3 Buckets", buckets, [
        ("Bucket Name",  "Name"),
        ("Created",      "CreationDate"),
    ]))

    # ── IAM Roles ─────────────────────────────────────────────────────────────
    roles = data.get("iam_roles", [])
    sections.append(build_section("IAM Roles", roles, [
        ("Role Name",    "RoleName"),
        ("Role ID",      "RoleId"),
        ("Created",      "CreateDate"),
        ("Description",  "Description"),
        ("Path",         "Path"),
    ]))

    # ── Auto Scaling Groups ───────────────────────────────────────────────────
    asgs = data.get("auto_scaling_groups", [])
    sections.append(build_section("Auto Scaling Groups", asgs, [
        ("ASG Name",     "AutoScalingGroupName"),
        ("State",        lambda r: "active"),
        ("Min",          "MinSize"),
        ("Max",          "MaxSize"),
        ("Desired",      "DesiredCapacity"),
        ("Instances",    lambda r: str(len(r.get("Instances", [])))),
        ("AZs",          lambda r: ", ".join(r.get("AvailabilityZones", []))),
        ("Launch Config/Template", lambda r:
            r.get("LaunchConfigurationName") or
            (r.get("MixedInstancesPolicy") or {}).get("LaunchTemplate", {}).get("LaunchTemplateSpecification", {}).get("LaunchTemplateName", "") or
            r.get("LaunchTemplate", {}).get("LaunchTemplateName", "")),
    ]))

    # ── CloudFormation Stacks ─────────────────────────────────────────────────
    stacks = data.get("cloudformation_stacks", [])
    sections.append(build_section("CloudFormation Stacks", stacks, [
        ("Stack Name",   "StackName"),
        ("Stack Status", "StackStatus"),
        ("Created",      "CreationTime"),
        ("Updated",      "LastUpdatedTime"),
        ("Description",  "Description"),
    ]))

    # ── VPC Peering ───────────────────────────────────────────────────────────
    peering = data.get("vpc_peering", [])
    sections.append(build_section("VPC Peering Connections", peering, [
        ("Peering ID",   "VpcPeeringConnectionId"),
        ("Status",       lambda r: r.get("Status", {}).get("Code", "")),
        ("Requester VPC",lambda r: r.get("RequesterVpcInfo", {}).get("VpcId", "")),
        ("Requester CIDR",lambda r: r.get("RequesterVpcInfo", {}).get("CidrBlock", "")),
        ("Accepter VPC", lambda r: r.get("AccepterVpcInfo", {}).get("VpcId", "")),
        ("Accepter CIDR",lambda r: r.get("AccepterVpcInfo", {}).get("CidrBlock", "")),
    ]))

    # ── Elastic IPs ───────────────────────────────────────────────────────────
    eips = data.get("elastic_ips", [])
    sections.append(build_section("Elastic IPs", eips, [
        ("Allocation ID","AllocationId"),
        ("Public IP",    "PublicIp"),
        ("Private IP",   "PrivateIpAddress"),
        ("Instance",     "InstanceId"),
        ("Domain",       "Domain"),
        ("Association",  "AssociationId"),
    ]))

    # ── Network Interfaces ────────────────────────────────────────────────────
    enis = data.get("network_interfaces", [])
    sections.append(build_section("Network Interfaces", enis, [
        ("ENI ID",       "NetworkInterfaceId"),
        ("Status",       "Status"),
        ("Instance",     lambda r: r.get("Attachment", {}).get("InstanceId", "")),
        ("Device",       lambda r: "eth" + str(r.get("Attachment", {}).get("DeviceIndex", "?"))),
        ("Private IP",   "PrivateIpAddress"),
        ("Public IP",    lambda r: r.get("Association", {}).get("PublicIp", "")),
        ("Subnet",       "SubnetId"),
        ("VPC",          "VpcId"),
        ("AZ",           "AvailabilityZone"),
        ("Type",         "InterfaceType"),
        ("Description",  "Description"),
        ("Security Groups", lambda r: ", ".join(g.get("GroupId","") for g in r.get("Groups", []))),
    ]))

    # Filter out empty sections
    sections = [s for s in sections if s]

    total_resources = sum([
        len(data.get(k, [])) for k in [
            "instances", "vpcs", "subnets", "security_groups",
            "internet_gateways", "nat_gateways", "load_balancers", "classic_elbs",
            "db_instances", "db_clusters", "lambda_functions", "ecs_clusters",
            "ecs_services", "s3_buckets", "iam_roles", "auto_scaling_groups",
            "cloudformation_stacks", "vpc_peering", "elastic_ips", "network_interfaces",
        ]
    ])

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>AWS Resource Map - {esc(region)}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #111827; color: #e5e7eb; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; font-size: 13px; }}
  #header {{ background: #1f2937; border-bottom: 1px solid #374151; padding: 12px 20px; position: sticky; top: 0; z-index: 100; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }}
  #header h1 {{ font-size: 16px; color: #f9fafb; }}
  #header .meta {{ color: #6b7280; font-size: 12px; }}
  #search-wrap {{ margin-left: auto; }}
  #search {{ background: #374151; border: 1px solid #4b5563; color: #fff; padding: 6px 12px; border-radius: 6px; font-size: 13px; width: 280px; }}
  #search:focus {{ outline: none; border-color: #3b82f6; }}
  #total-badge {{ background: #374151; color: #9ca3af; padding: 3px 10px; border-radius: 12px; font-size: 12px; }}
  main {{ max-width: 1400px; margin: 0 auto; padding: 20px; }}
  .section {{ margin-bottom: 16px; border: 1px solid #374151; border-radius: 8px; overflow: hidden; }}
  .section-header {{ background: #1f2937; padding: 10px 16px; cursor: pointer; display: flex; align-items: center; gap: 10px; user-select: none; }}
  .section-header:hover {{ background: #263548; }}
  .section-title {{ font-weight: 600; color: #f3f4f6; font-size: 13px; }}
  .badge {{ background: #374151; color: #9ca3af; padding: 1px 8px; border-radius: 10px; font-size: 11px; }}
  .chevron {{ color: #6b7280; font-size: 11px; margin-left: auto; }}
  .section-body {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ background: #161e2e; color: #9ca3af; padding: 6px 12px; text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .05em; border-bottom: 1px solid #374151; white-space: nowrap; }}
  td {{ padding: 6px 12px; border-bottom: 1px solid #1f2937; color: #d1d5db; vertical-align: middle; font-size: 12px; }}
  tr:last-child td {{ border-bottom: none; }}
  tr:hover td {{ background: #1f2937; }}
  .status-ok   {{ background: #064e3b; color: #6ee7b7; padding: 1px 8px; border-radius: 10px; font-size: 11px; white-space: nowrap; }}
  .status-err  {{ background: #7f1d1d; color: #fca5a5; padding: 1px 8px; border-radius: 10px; font-size: 11px; white-space: nowrap; }}
  .status-warn {{ background: #78350f; color: #fcd34d; padding: 1px 8px; border-radius: 10px; font-size: 11px; white-space: nowrap; }}
  .hidden {{ display: none !important; }}
</style>
</head>
<body>
<div id="header">
  <div>
    <h1>AWS Resource Map</h1>
    <div class="meta">Region: {esc(region)} &nbsp;|&nbsp; Account: {esc(account)} &nbsp;|&nbsp; Generated: {esc(timestamp)}</div>
  </div>
  <span id="total-badge">{total_resources} resources</span>
  <div id="search-wrap">
    <input type="text" id="search" placeholder="Search all resources..." oninput="filterAll(this.value)" />
  </div>
</div>
<main>
{"".join(sections)}
</main>
<script>
function toggleSection(id) {{
  const body = document.getElementById('body_' + id);
  const chev = document.getElementById('chev_' + id);
  const hidden = body.classList.toggle('hidden');
  chev.innerHTML = hidden ? '&#9654;' : '&#9660;';
}}

function filterAll(q) {{
  q = q.toLowerCase().trim();
  document.querySelectorAll('.section').forEach(sec => {{
    const rows = sec.querySelectorAll('tbody tr');
    let anyVisible = false;
    rows.forEach(row => {{
      const text = row.textContent.toLowerCase();
      const match = !q || text.includes(q);
      row.classList.toggle('hidden', !match);
      if (match) anyVisible = true;
    }});
    // Show/hide section based on matches
    sec.classList.toggle('hidden', !anyVisible && q !== '');
    // Auto-expand if searching
    if (q && anyVisible) {{
      const id = sec.id.replace('sec_', '');
      const body = document.getElementById('body_' + id);
      const chev = document.getElementById('chev_' + id);
      if (body && body.classList.contains('hidden')) {{
        body.classList.remove('hidden');
        if (chev) chev.innerHTML = '&#9660;';
      }}
    }}
  }});
}}
</script>
</body>
</html>
"""
    return html


def main():
    data_path = sys.argv[1] if len(sys.argv) > 1 else "aws_data.json"
    print(f"Reading {data_path}...")
    data = load_data(data_path)

    print("Generating resource_map.html...")
    html = generate_html(data)
    with open("resource_map.html", "w", encoding="utf-8") as f:
        f.write(html)

    print("Done. Open resource_map.html in a browser.")


if __name__ == "__main__":
    main()
