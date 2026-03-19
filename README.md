# AWS Lab Network & Resource Mapper

Visual mapping tools for an inherited AWS lab environment. Generates interactive topology maps and a searchable resource inventory directly from live AWS API data — no third-party SaaS or manual diagramming required.

---

## Output

| File | Description |
|---|---|
| `network_map.html` | Interactive vis.js graph — drag, pin, cluster, search, light/dark mode |
| `network_map.md` | Mermaid diagram — paste into [mermaid.live](https://mermaid.live) or render in VS Code/GitHub |
| `resource_map.html` | Searchable HTML inventory of all resources by service type |

### network_map.html features
- **Dark and light mode** toggle
- **Drag to pin** individual nodes in place; **Unpin All** to release
- **Cluster by VPC** — collapses each VPC into a single node; pinned nodes restore to original position on uncluster
- **Search** — dims non-matching nodes in real time
- **Click a node** — highlights its direct neighbours, dims everything else
- **Hover tooltips** — full resource details including all ENIs and security group rules
- **Physics toggle** — freeze the layout at any time
- Multi-ENI instances show one edge per network interface, labelled `eth0`, `eth1`, etc.

---

## Scripts

| File | Purpose |
|---|---|
| `collect_aws_data.py` | Queries AWS APIs via boto3 → `aws_data.json` |
| `generate_network_map.py` | `aws_data.json` → `network_map.html` + `network_map.md` |
| `generate_resource_map.py` | `aws_data.json` → `resource_map.html` |
| `setup_and_run.ps1` | One-shot install + run (Admin PowerShell) |

`aws_data.json` is the intermediate artifact. Re-run only the generator scripts when tweaking output — no need to re-query AWS.

---

## Prerequisites

- Python 3.9+
- [boto3](https://boto3.amazonaws.com/v1/documentation/api/latest/index.html): `pip install boto3`
- AWS credentials configured: `aws configure` (region `us-east-1`)
- *(Optional)* vis.js local assets for offline use (see below)

### IAM permissions required (read-only)

```
ec2:Describe*
elasticloadbalancing:Describe*
rds:Describe*
lambda:ListFunctions
ecs:List* / ecs:Describe*
s3:ListAllMyBuckets
iam:ListRoles
autoscaling:DescribeAutoScalingGroups
cloudformation:DescribeStacks
sts:GetCallerIdentity
```

---

## Quick Start

```bash
# 1. Configure AWS credentials (first time only)
aws configure

# 2. Install dependency
pip install boto3

# 3. (Optional) Download vis.js for fully offline HTML
curl -L "https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js" -o vis-network.min.js
curl -L "https://unpkg.com/vis-network@9.1.9/styles/vis-network.min.css" -o vis-network.min.css

# 4. Collect data (~30-120 sec)
python collect_aws_data.py

# 5. Generate maps
python generate_network_map.py
python generate_resource_map.py

# 6. Open in browser
start network_map.html
start resource_map.html
```

> **Git Bash on Windows:** use `curl -L --ssl-no-revoke` if you hit SSL revocation errors.

---

## Resources Collected

| Category | Resources |
|---|---|
| EC2 / VPC | VPCs, subnets, instances, IGWs, NAT gateways, route tables, security groups, network interfaces, VPC peering, VPC endpoints, elastic IPs, transit gateways |
| Load Balancers | ALB, NLB (elbv2), Classic ELB, target groups |
| RDS | DB instances, clusters, subnet groups |
| Serverless / Containers | Lambda functions, ECS clusters & services |
| Storage / IAM | S3 buckets, IAM roles |
| Infra | Auto Scaling groups, CloudFormation stacks |

---

## Node Colour Legend

| Node type | Dark mode | Light mode |
|---|---|---|
| VPC | Dark blue | Light blue |
| Public Subnet | Dark green | Light green |
| Private Subnet | Dark orange | Light orange |
| IGW | Dark cyan | Light sky |
| NAT Gateway | Dark purple | Light purple |
| EC2 (running) | Dark green | Light green |
| EC2 (stopped) | Dark red | Light red |
| ALB | Dark amber | Light amber |
| NLB | Dark teal | Light teal |
| RDS | Dark indigo | Light indigo |
| Lambda (VPC) | Dark violet | Light violet |
| VPC Peering | Dark yellow | Light yellow |

---

## Design Decisions

- Security groups appear in **tooltips only** — not drawn as nodes — to keep the graph readable
- Only **VPC-attached Lambda functions** appear on the network map
- Public subnet detection: route table has a route with `GatewayId` starting with `igw-`
- Multi-ENI instances connect to **all subnets** they have interfaces in, with edges labelled by device index
- vis.js is embedded **inline** if `vis-network.min.js` / `vis-network.min.css` are present in the directory; otherwise falls back to CDN

---

## File Structure

```
.
├── collect_aws_data.py       # Data collection
├── generate_network_map.py   # Network topology map generator
├── generate_resource_map.py  # Resource inventory generator
├── setup_and_run.ps1         # Windows one-shot setup script
├── PLAN.md                   # Full implementation plan and design notes
├── CLAUDE.md                 # AI assistant project context
├── vis-network.min.js        # (optional, gitignored) vis.js bundle for offline use
├── vis-network.min.css       # (optional, gitignored) vis.js CSS for offline use
├── aws_data.json             # (gitignored) collected AWS data
├── network_map.html          # (gitignored) generated output
├── network_map.md            # (gitignored) generated output
└── resource_map.html         # (gitignored) generated output
```
