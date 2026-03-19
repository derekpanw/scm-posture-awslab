# AWS Network & Resource Map - Implementation Plan

## Context
Inherited an AWS lab in us-east-1 with multiple VPCs, subnets, security groups, and instances. No AWS CLI or Python installed initially — only console access. Goal: generate two maps that make the lab topology immediately understandable.

## Output Files
| File | Purpose |
|---|---|
| `network_map.html` | Interactive vis.js graph (self-contained, offline) |
| `network_map.md` | Mermaid diagram for GitHub/VS Code/mermaid.live |
| `resource_map.html` | Searchable HTML inventory by service type |

## Scripts
| File | Purpose | Status |
|---|---|---|
| `collect_aws_data.py` | Queries all AWS APIs via boto3, writes `aws_data.json` | Done |
| `generate_network_map.py` | Reads `aws_data.json`, emits `network_map.html` + `network_map.md` | Done |
| `generate_resource_map.py` | Reads `aws_data.json`, emits `resource_map.html` | Done |
| `setup_and_run.ps1` | One-shot install + run script (run as Admin) | Done |

---

## Phase 1: Install Prerequisites

### 1a. AWS CLI (run from Git Bash)
```bash
winget install --id Amazon.AWSCLI --silent --accept-package-agreements --accept-source-agreements
aws --version  # verify
```

### 1b. Configure AWS Credentials
```bash
aws configure
# Enter: Access Key, Secret Key, region=us-east-1, output=json
aws sts get-caller-identity  # verify
```

### 1c. Python 3
```bash
winget install --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
python --version && pip --version  # verify
```

### 1d. Python dependencies + vis.js assets
```bash
pip install boto3
cd ~/Documents/claude/awslab
curl -L "https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js" -o vis-network.min.js
curl -L "https://unpkg.com/vis-network@9.1.9/styles/vis-network.min.css" -o vis-network.min.css
```
If vis.js files are absent, the HTML falls back to CDN automatically.

---

## Phase 2: collect_aws_data.py

**Key design decisions:**
- `AWSDataCollector` class with one method per resource type
- `safe(label, fn)` helper: prints status, catches exceptions with WARNING, stores `[]` so missing permissions don't abort the run
- `paginate(client, method, result_key)` helper handles all paginator calls
- datetime objects serialized via `json_serializer` default for `json.dump`

**Resources collected:**
- EC2/VPC: vpcs, subnets, internet_gateways, nat_gateways, route_tables, security_groups, instances, vpc_peering, network_acls, vpn_gateways, transit_gateways, elastic_ips, vpc_endpoints, network_interfaces
- Load Balancers: ALB/NLB (elbv2), Classic ELB, target groups
- RDS: db instances, db clusters, subnet groups
- Lambda: all functions (VPC-attached ones shown on network map)
- ECS: clusters + services (batched in groups of 10)
- S3: bucket list
- IAM: roles
- Auto Scaling: groups
- CloudFormation: stacks

**Output:** `aws_data.json` with `_meta` block (region, timestamp, account, ARN)

---

## Phase 3: generate_network_map.py

### NetworkGraphBuilder class
Builds `nodes[]` and `edges[]` for vis.js.

**Node color scheme (dark theme):**
| Type | Background | Border |
|---|---|---|
| VPC | `#1a3a5c` | `#4a9eff` |
| Public Subnet | `#1e6b3c` | `#4ecb71` |
| Private Subnet | `#5c3a1e` | `#ff9944` |
| IGW | `#2d6b8a` | `#5bc8f5` |
| NAT GW | `#6b2d6b` | `#d45fd4` |
| EC2 running | `#1e4d1e` | `#aaaaaa` |
| EC2 stopped | `#4d1e1e` | `#aaaaaa` |
| ALB | `#6b4a00` | `#ffb300` |
| NLB | `#006b4a` | `#00b36b` |
| RDS | `#1a1a6b` | `#4a4aff` |
| Lambda (VPC) | `#4a006b` | `#b300ff` |
| VPC Peering | `#555500` | `#aaaa00` |

**Key logic:**
- Public subnet detection: subnet is public if its associated route table has a route with a GatewayId starting with `igw-`
- Edge deduplication: `_edge_set = set()` with `(from, to, label)` key
- Security groups: stored in tooltips only (not drawn as nodes) to avoid clutter
- Lambda: only VPC-attached functions appear on network map
- RDS: connected to first subnet only to avoid redundant edges
- Each node carries a `colorKey` field (e.g. `"vpc"`, `"ec2_running"`) used by JS for palette lookups
- **Multi-ENI support:** `_eni_by_instance` map built from `network_interfaces` data; `build_instances()` connects each instance to every subnet it has an ENI in (not just the primary), labelled `eth0`, `eth1`, etc. ENI details included in tooltip.

**Node color palettes (dark / light):**
| Type | Dark bg | Light bg |
|---|---|---|
| VPC | `#1a3a5c` | `#dbeafe` |
| Public Subnet | `#1e6b3c` | `#dcfce7` |
| Private Subnet | `#5c3a1e` | `#ffedd5` |
| IGW | `#2d6b8a` | `#e0f2fe` |
| NAT GW | `#6b2d6b` | `#fae8ff` |
| EC2 running | `#1e4d1e` | `#dcfce7` |
| EC2 stopped | `#4d1e1e` | `#fee2e2` |
| ALB | `#6b4a00` | `#fef9c3` |
| NLB | `#006b4a` | `#d1fae5` |
| RDS | `#1a1a6b` | `#e0e7ff` |
| Lambda (VPC) | `#4a006b` | `#f3e8ff` |
| VPC Peering | `#555500` | `#fefce8` |

### HTML output
- vis.js + CSS embedded inline (reads `vis-network.min.js` / `vis-network.min.css`); falls back to CDN
- CSS custom properties (`--bg`, `--ctrl-bg`, etc.) drive dark/light theming via `body.light` class
- **Controls bar:** Search, Fit All, Physics ON/OFF, Unpin All, Cluster by VPC, Light/Dark Mode toggle, pinned-node counter, resource/connection count
- Physics: Barnes-Hut solver, `gravitationalConstant=-8000`, `springLength=120`
- Hover tooltip shows full resource details including all ENIs
- Legend panel bottom-right — dots update live when mode switches
- **Drag to pin:** `dragEnd` event sets `physics: false` + saves position per node; `pinnedNodes` Set tracks all pinned IDs
- **Unpin All:** restores `physics: true` + correct palette colour for each pinned node
- **Light/Dark mode:** `applyMode(mode)` recolours all nodes, edges, legend dots and canvas background; respects current mode in all subsequent operations
- **Cluster by VPC:** saves pinned positions to `pinnedPositions` map before clustering; on uncluster restores `physics: false` + exact `x`/`y` for previously pinned nodes
- **`nodeUpdate(n, opacity)` helper:** every node update (click highlight, search, uncluster) always includes `color` and `font` from current palette to prevent vis.js silently dropping them
- Edge labels (`eth0`/`eth1`…): `strokeWidth: 3`, `background: 'none'` for readability over any node colour
- Stats display: `X Resources | Y Connections`

### Mermaid output
- `graph TB` with nested subgraphs: VPC > Subnet > resources
- IGWs shown at VPC level
- NAT GWs shown inside their subnet
- VPC peering as `<-.->` dashed edges between VPC nodes
- IDs sanitized: `re.sub(r"[^a-zA-Z0-9]", "_", id)`

---

## Phase 4: generate_resource_map.py

Self-contained HTML (no external deps) with:
- Collapsible sections per service category (EC2, VPCs, Subnets, SGs, IGWs, NAT GWs, LBs, Classic ELBs, RDS, RDS Clusters, Lambda, ECS Clusters, ECS Services, S3, IAM, ASG, CFN, VPC Peering, Elastic IPs, **Network Interfaces**)
- Network Interfaces table columns: ENI ID, Status, Instance, Device (eth0/1…), Private IP, Public IP, Subnet, VPC, AZ, Type, Description, Security Groups
- Global search input (JS filters rows in real time, auto-expands matching sections)
- Row count badges per section
- Status column color-coded (running/available=green, stopped/failed=red, other=amber)
- Each row: resource ID, name tag, key attributes

---

## Run Sequence

```bash
cd ~/Documents/claude/awslab
python collect_aws_data.py          # ~30-120 sec; creates aws_data.json
python generate_network_map.py      # creates network_map.html + network_map.md
python generate_resource_map.py     # creates resource_map.html
start network_map.html
start resource_map.html
```

---

## Verification

1. `aws sts get-caller-identity` confirms credentials before running collect
2. `collect_aws_data.py` prints item counts per resource; WARNING lines for missing permissions are harmless
3. Inspect `aws_data.json` directly to confirm expected resources appear
4. Open `network_map.html` in browser — nodes for each VPC/subnet/instance; hover for details
5. Paste `network_map.md` into https://mermaid.live to verify Mermaid renders
6. Open `resource_map.html` — search for a known instance name to confirm it appears

---

## IAM Permissions Required (read-only)

`ec2:Describe*`, `elasticloadbalancing:Describe*`, `rds:Describe*`, `lambda:ListFunctions`, `ecs:List*/Describe*`, `s3:ListAllMyBuckets`, `iam:ListRoles`, `autoscaling:DescribeAutoScalingGroups`, `cloudformation:DescribeStacks`, `sts:GetCallerIdentity`

---

## Session Notes

- All scripts live in `C:\Users\detay\Documents\claude\awslab\`
- `aws_data.json` is the intermediate artifact; re-run only `generate_*.py` scripts if tweaking output without re-querying AWS
- vis.js is embedded inline in `network_map.html` if the `.min.js`/`.min.css` files are present; otherwise falls back to CDN
- Shell: Git Bash (not PowerShell); use `curl -L --ssl-no-revoke` for downloads if SSL revocation errors occur
- AWS lab account: 459435796821, region us-east-1, user JohnCameron
- Lab topology: 5 VPCs, 14 subnets, 4 IGWs, 1 NAT GW, 15 EC2 instances, 22 SGs, 1 ALB, 1 TGW, 28 ENIs, 1 S3 bucket, 7 IAM roles

## Known vis.js Gotchas

- `dataset.nodes.update()` with partial objects silently drops `color`/`font` — always include them via `nodeUpdate()` helper
- `flex: 1` on the network container gives vis.js a zero height at init — requires `min-height: 0` + `position: relative` and `html, body { height: 100%; overflow: hidden; }`
- `openCluster()` places nodes near the cluster centroid, not original positions — save positions before clustering and restore after
- `physics: false` on a node is cleared by any subsequent `dataset.nodes.update()` that doesn't re-include it
