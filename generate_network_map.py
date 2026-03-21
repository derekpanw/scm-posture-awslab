"""
generate_network_map.py
Reads aws_data.json and emits network_map.html + network_map.md.
Run: python generate_network_map.py
"""

import json
import re
import sys
import os


def load_data(path="aws_data.json"):
    with open(path) as f:
        return json.load(f)


def get_name(tags, fallback=""):
    for t in tags or []:
        if t.get("Key") == "Name":
            return t.get("Value", fallback)
    return fallback


def sanitize_id(s):
    return re.sub(r"[^a-zA-Z0-9]", "_", str(s))


# ──────────────────────────────────────────────────────────────────────────────
# Graph builder
# ──────────────────────────────────────────────────────────────────────────────

class NetworkGraphBuilder:
    COLORS = {
        "vpc":          {"background": "#1a3a5c", "border": "#4a9eff"},
        "subnet_pub":   {"background": "#1e6b3c", "border": "#4ecb71"},
        "subnet_priv":  {"background": "#5c3a1e", "border": "#ff9944"},
        "igw":          {"background": "#2d6b8a", "border": "#5bc8f5"},
        "nat":          {"background": "#6b2d6b", "border": "#d45fd4"},
        "ec2_running":  {"background": "#1e4d1e", "border": "#aaaaaa"},
        "ec2_stopped":  {"background": "#4d1e1e", "border": "#aaaaaa"},
        "ec2_other":    {"background": "#3a3a1e", "border": "#aaaaaa"},
        "alb":          {"background": "#6b4a00", "border": "#ffb300"},
        "nlb":          {"background": "#006b4a", "border": "#00b36b"},
        "rds":          {"background": "#1a1a6b", "border": "#4a4aff"},
        "lambda":       {"background": "#4a006b", "border": "#b300ff"},
        "peering":      {"background": "#555500", "border": "#aaaa00"},
        "tgw":          {"background": "#2d2d2d", "border": "#888888"},
        "endpoint":     {"background": "#1a4a4a", "border": "#00bbbb"},
    }

    def __init__(self, data):
        self.data = data
        self.nodes = []
        self.edges = []
        self._node_ids = set()
        self._edge_set = set()
        self._node_counter = 0

        # Pre-compute lookup maps
        self._subnet_route_map = {}   # subnet_id -> route_table_id
        self._public_subnets = set()  # subnet IDs that have IGW route
        self._igw_to_vpc = {}         # igw_id -> vpc_id
        self._sg_map = {}             # sg_id -> {name, description, rules_summary}
        self._build_lookup_maps()

    def _next_id(self):
        self._node_counter += 1
        return self._node_counter

    def _add_node(self, node_id, label, node_type, tooltip="", group="", shape="box"):
        if node_id in self._node_ids:
            return
        self._node_ids.add(node_id)
        color = self.COLORS.get(node_type, {"background": "#333", "border": "#888"})
        self.nodes.append({
            "id": node_id,
            "label": label,
            "title": tooltip,
            "color": color,
            "colorKey": node_type,
            "group": group,
            "shape": shape,
            "font": {"color": "#ffffff", "size": 12},
            "borderWidth": 2,
        })

    def _add_edge(self, from_id, to_id, label="", dashes=False):
        key = (str(from_id), str(to_id), label)
        if key in self._edge_set:
            return
        self._edge_set.add(key)
        edge = {"from": from_id, "to": to_id, "arrows": "to",
                "color": {"color": "#666", "highlight": "#aaa"},
                "smooth": {"type": "curvedCW", "roundness": 0.1}}
        if label:
            edge["label"] = label
            edge["font"] = {"color": "#aaa", "size": 10}
        if dashes:
            edge["dashes"] = True
        self.edges.append(edge)

    def _build_lookup_maps(self):
        # IGW -> VPC
        for igw in self.data.get("internet_gateways", []):
            for att in igw.get("Attachments", []):
                self._igw_to_vpc[igw["InternetGatewayId"]] = att.get("VpcId", "")

        # Subnet -> Route Table (explicit associations; fall back to main)
        main_rt = {}  # vpc_id -> route_table_id (main)
        subnet_rt = {}

        for rt in self.data.get("route_tables", []):
            rt_id = rt["RouteTableId"]
            vpc_id = rt.get("VpcId", "")
            for assoc in rt.get("Associations", []):
                if assoc.get("Main"):
                    main_rt[vpc_id] = rt_id
                sub_id = assoc.get("SubnetId")
                if sub_id:
                    subnet_rt[sub_id] = rt_id

        for subnet in self.data.get("subnets", []):
            sub_id = subnet["SubnetId"]
            vpc_id = subnet.get("VpcId", "")
            rt_id = subnet_rt.get(sub_id) or main_rt.get(vpc_id, "")
            self._subnet_route_map[sub_id] = rt_id

        # Public subnet detection: has route to IGW
        rt_lookup = {rt["RouteTableId"]: rt for rt in self.data.get("route_tables", [])}
        for sub_id, rt_id in self._subnet_route_map.items():
            rt = rt_lookup.get(rt_id, {})
            for route in rt.get("Routes", []):
                gw = route.get("GatewayId", "")
                if gw.startswith("igw-"):
                    self._public_subnets.add(sub_id)

        # ENI -> instance lookup
        self._eni_by_instance = {}  # instance_id -> [eni, ...]
        for eni in self.data.get("network_interfaces", []):
            inst_id = eni.get("Attachment", {}).get("InstanceId")
            if inst_id:
                self._eni_by_instance.setdefault(inst_id, []).append(eni)

        # Security group map
        for sg in self.data.get("security_groups", []):
            sg_id = sg["GroupId"]
            inbound = []
            for rule in sg.get("IpPermissions", []):
                proto = rule.get("IpProtocol", "-1")
                from_port = rule.get("FromPort", "all")
                to_port = rule.get("ToPort", "all")
                sources = [r.get("CidrIp", "") for r in rule.get("IpRanges", [])]
                sources += [r.get("CidrIpv6", "") for r in rule.get("Ipv6Ranges", [])]
                sources += [r.get("GroupId", "") for r in rule.get("UserIdGroupPairs", [])]
                port_str = f"{from_port}" if from_port == to_port else f"{from_port}-{to_port}"
                inbound.append(f"{proto}:{port_str} from {', '.join(sources) or 'any'}")
            self._sg_map[sg_id] = {
                "name": sg.get("GroupName", ""),
                "description": sg.get("Description", ""),
                "inbound": inbound[:5],  # limit for tooltip
            }

    def _sg_tooltip(self, sg_ids):
        parts = []
        for sg_id in sg_ids or []:
            sg = self._sg_map.get(sg_id, {})
            rules = "\n  ".join(sg.get("inbound", []))
            parts.append(f"SG: {sg_id} ({sg.get('name','')})\n  {rules}")
        return "\n".join(parts)

    # ── Build nodes ────────────────────────────────────────────────────────────

    def build_vpcs(self):
        for vpc in self.data.get("vpcs", []):
            vpc_id = vpc["VpcId"]
            name = get_name(vpc.get("Tags"), vpc_id)
            cidr = vpc.get("CidrBlock", "")
            label = f"VPC\n{name}\n{cidr}"
            tip = f"ID: {vpc_id}\nCIDR: {cidr}\nState: {vpc.get('State','')}\nDefault: {vpc.get('IsDefault',False)}"
            self._add_node(vpc_id, label, "vpc", tip, group=vpc_id, shape="box")

    def build_igws(self):
        for igw in self.data.get("internet_gateways", []):
            igw_id = igw["InternetGatewayId"]
            vpc_id = self._igw_to_vpc.get(igw_id, "")
            name = get_name(igw.get("Tags"), igw_id)
            label = f"IGW\n{name or igw_id}"
            tip = f"ID: {igw_id}\nAttached VPC: {vpc_id}"
            self._add_node(igw_id, label, "igw", tip, group=vpc_id, shape="diamond")
            if vpc_id:
                self._add_edge(vpc_id, igw_id, "internet")

    def build_subnets(self):
        for subnet in self.data.get("subnets", []):
            sub_id = subnet["SubnetId"]
            vpc_id = subnet.get("VpcId", "")
            name = get_name(subnet.get("Tags"), sub_id)
            cidr = subnet.get("CidrBlock", "")
            az = subnet.get("AvailabilityZone", "")
            is_public = sub_id in self._public_subnets
            stype = "subnet_pub" if is_public else "subnet_priv"
            visibility = "Public" if is_public else "Private"
            label = f"{'[Pub]' if is_public else '[Priv]'}\n{name or sub_id}\n{cidr}\n{az}"
            tip = (f"ID: {sub_id}\nVPC: {vpc_id}\nCIDR: {cidr}\nAZ: {az}\n"
                   f"Type: {visibility}\nAvailable IPs: {subnet.get('AvailableIpAddressCount','?')}")
            self._add_node(sub_id, label, stype, tip, group=vpc_id, shape="box")
            if vpc_id:
                self._add_edge(vpc_id, sub_id)

    def build_nat_gateways(self):
        for nat in self.data.get("nat_gateways", []):
            nat_id = nat["NatGatewayId"]
            sub_id = nat.get("SubnetId", "")
            vpc_id = nat.get("VpcId", "")
            name = get_name(nat.get("Tags"), nat_id)
            state = nat.get("State", "")
            eip = ""
            for addr in nat.get("NatGatewayAddresses", []):
                eip = addr.get("PublicIp", "")
                break
            label = f"NAT GW\n{name or nat_id}\n{eip}"
            tip = f"ID: {nat_id}\nState: {state}\nSubnet: {sub_id}\nEIP: {eip}"
            self._add_node(nat_id, label, "nat", tip, group=vpc_id, shape="diamond")
            parent = sub_id if sub_id in self._node_ids else vpc_id
            if parent:
                self._add_edge(parent, nat_id)

    def build_instances(self):
        for inst in self.data.get("instances", []):
            inst_id = inst["InstanceId"]
            state = inst.get("State", {}).get("Name", "unknown")
            name = get_name(inst.get("Tags"), inst_id)
            itype = inst.get("InstanceType", "")
            sub_id = inst.get("SubnetId", "")
            vpc_id = inst.get("VpcId", "")
            private_ip = inst.get("PrivateIpAddress", "")
            public_ip = inst.get("PublicIpAddress", "")
            sg_ids = [sg["GroupId"] for sg in inst.get("SecurityGroups", [])]

            # Build ENI summary for tooltip
            enis = self._eni_by_instance.get(inst_id, [])
            eni_lines = []
            for eni in sorted(enis, key=lambda e: e.get("Attachment", {}).get("DeviceIndex", 99)):
                dev = eni.get("Attachment", {}).get("DeviceIndex", "?")
                eni_id = eni.get("NetworkInterfaceId", "")
                eni_sub = eni.get("SubnetId", "")
                eni_ip = eni.get("PrivateIpAddress", "")
                eni_pub = eni.get("Association", {}).get("PublicIp", "")
                pub_str = f" / {eni_pub}" if eni_pub else ""
                eni_lines.append(f"  eth{dev}: {eni_id}  {eni_ip}{pub_str}  [{eni_sub}]")

            if state == "running":
                ntype = "ec2_running"
            elif state == "stopped":
                ntype = "ec2_stopped"
            else:
                ntype = "ec2_other"
            label = f"EC2\n{name or inst_id}\n{itype}\n{state}"
            eni_tip = "\nENIs:\n" + "\n".join(eni_lines) if eni_lines else ""
            tip = (f"ID: {inst_id}\nName: {name}\nType: {itype}\nState: {state}\n"
                   f"Private IP: {private_ip}\nPublic IP: {public_ip}\n"
                   f"Primary Subnet: {sub_id}{eni_tip}\n\n{self._sg_tooltip(sg_ids)}")
            self._add_node(inst_id, label, ntype, tip, group=vpc_id, shape="ellipse")

            # Connect instance to every subnet it has an ENI in
            connected_subnets = set()
            for eni in enis:
                eni_sub = eni.get("SubnetId", "")
                if eni_sub and eni_sub not in connected_subnets:
                    connected_subnets.add(eni_sub)
                    dev = eni.get("Attachment", {}).get("DeviceIndex", 0)
                    parent = eni_sub if eni_sub in self._node_ids else vpc_id
                    if parent:
                        self._add_edge(parent, inst_id, f"eth{dev}")

            # Fallback to primary SubnetId if no ENI data
            if not connected_subnets:
                parent = sub_id if sub_id in self._node_ids else vpc_id
                if parent:
                    self._add_edge(parent, inst_id)

    def build_load_balancers(self):
        for lb in self.data.get("load_balancers", []):
            lb_arn = lb["LoadBalancerArn"]
            lb_name = lb.get("LoadBalancerName", lb_arn)
            lb_type = lb.get("Type", "application")
            state = lb.get("State", {}).get("Code", "")
            dns = lb.get("DNSName", "")
            scheme = lb.get("Scheme", "")
            vpc_id = lb.get("VpcId", "")
            subnet_ids = [az["SubnetId"] for az in lb.get("AvailabilityZones", [])]
            ntype = "alb" if lb_type == "application" else "nlb"
            type_label = lb_type.upper()
            label = f"{type_label}\n{lb_name}\n{scheme}"
            tip = f"ARN: {lb_arn}\nDNS: {dns}\nScheme: {scheme}\nState: {state}\nVPC: {vpc_id}"
            self._add_node(lb_arn, label, ntype, tip, group=vpc_id, shape="box")
            # Connect to first subnet (representative)
            for sub_id in subnet_ids[:1]:
                if sub_id in self._node_ids:
                    self._add_edge(sub_id, lb_arn)
                elif vpc_id:
                    self._add_edge(vpc_id, lb_arn)

    def build_rds(self):
        for db in self.data.get("db_instances", []):
            db_id = db["DBInstanceIdentifier"]
            engine = db.get("Engine", "")
            iclass = db.get("DBInstanceClass", "")
            status = db.get("DBInstanceStatus", "")
            endpoint = db.get("Endpoint", {}).get("Address", "")
            vpc_id = db.get("DBSubnetGroup", {}).get("VpcId", "")
            subnet_ids = [s["SubnetIdentifier"] for s in
                          db.get("DBSubnetGroup", {}).get("Subnets", [])]
            label = f"RDS\n{db_id}\n{engine}\n{iclass}"
            tip = f"ID: {db_id}\nEngine: {engine}\nClass: {iclass}\nStatus: {status}\nEndpoint: {endpoint}"
            self._add_node(db_id, label, "rds", tip, group=vpc_id, shape="box")
            # Connect to first subnet only
            connected = False
            for sub_id in subnet_ids[:1]:
                if sub_id in self._node_ids:
                    self._add_edge(sub_id, db_id)
                    connected = True
            if not connected and vpc_id:
                self._add_edge(vpc_id, db_id)

    def build_lambda(self):
        for fn in self.data.get("lambda_functions", []):
            vpc_cfg = fn.get("VpcConfig", {})
            subnet_ids = vpc_cfg.get("SubnetIds", [])
            sg_ids = vpc_cfg.get("SecurityGroupIds", [])
            if not subnet_ids:
                continue  # Only show VPC-attached functions
            fn_name = fn.get("FunctionName", "")
            runtime = fn.get("Runtime", "")
            label = f"Lambda\n{fn_name}\n{runtime}"
            tip = (f"Name: {fn_name}\nRuntime: {runtime}\nMemory: {fn.get('MemorySize','')}MB\n"
                   f"Timeout: {fn.get('Timeout','')}s\nSubnets: {', '.join(subnet_ids)}\n"
                   f"\n{self._sg_tooltip(sg_ids)}")
            fn_arn = fn.get("FunctionArn", fn_name)
            vpc_id = vpc_cfg.get("VpcId", "")
            self._add_node(fn_arn, label, "lambda", tip, group=vpc_id, shape="ellipse")
            for sub_id in subnet_ids[:1]:
                if sub_id in self._node_ids:
                    self._add_edge(sub_id, fn_arn)

    def build_peering(self):
        for peer in self.data.get("vpc_peering", []):
            peer_id = peer["VpcPeeringConnectionId"]
            status = peer.get("Status", {}).get("Code", "")
            requester = peer.get("RequesterVpcInfo", {})
            accepter = peer.get("AccepterVpcInfo", {})
            req_vpc = requester.get("VpcId", "")
            acc_vpc = accepter.get("VpcId", "")
            name = get_name(peer.get("Tags"), peer_id)
            label = f"Peering\n{name or peer_id}"
            tip = (f"ID: {peer_id}\nStatus: {status}\n"
                   f"Requester: {req_vpc} ({requester.get('CidrBlock','')})\n"
                   f"Accepter: {acc_vpc} ({accepter.get('CidrBlock','')})")
            self._add_node(peer_id, label, "peering", tip, shape="diamond")
            if req_vpc in self._node_ids:
                self._add_edge(req_vpc, peer_id, "peer", dashes=True)
            if acc_vpc in self._node_ids:
                self._add_edge(peer_id, acc_vpc, "peer", dashes=True)

    def build(self):
        self.build_vpcs()
        self.build_igws()
        self.build_subnets()
        self.build_nat_gateways()
        self.build_instances()
        self.build_load_balancers()
        self.build_rds()
        self.build_lambda()
        self.build_peering()
        return self.nodes, self.edges


# ──────────────────────────────────────────────────────────────────────────────
# HTML generator
# ──────────────────────────────────────────────────────────────────────────────

def load_asset(filename):
    if os.path.exists(filename):
        with open(filename, encoding="utf-8") as f:
            return f.read()
    return None


def generate_html(nodes, edges, meta):
    vis_js = load_asset("vis-network.min.js") or ""
    vis_css = load_asset("vis-network.min.css") or ""

    if not vis_js:
        # Fallback: use CDN (requires internet)
        vis_js_tag = '<script src="https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js"></script>'
        vis_css_tag = '<link rel="stylesheet" href="https://unpkg.com/vis-network@9.1.9/styles/vis-network.min.css"/>'
        inline_assets = f"{vis_css_tag}\n{vis_js_tag}"
    else:
        inline_assets = f"<style>{vis_css}</style>\n<script>{vis_js}</script>"

    nodes_json = json.dumps(nodes, indent=2)
    edges_json = json.dumps(edges, indent=2)
    region = meta.get("region", "")
    timestamp = meta.get("timestamp", "")
    account = meta.get("account", "")

    # Legend entries: (colorKey, label)
    legend_entries = [
        ("vpc",         "VPC"),
        ("subnet_pub",  "Public Subnet"),
        ("subnet_priv", "Private Subnet"),
        ("igw",         "IGW"),
        ("nat",         "NAT Gateway"),
        ("ec2_running", "EC2 (running)"),
        ("ec2_stopped", "EC2 (stopped)"),
        ("alb",         "ALB"),
        ("nlb",         "NLB"),
        ("rds",         "RDS"),
        ("lambda",      "Lambda (VPC)"),
        ("peering",     "VPC Peering"),
    ]
    legend_html = "\n".join(
        f'  <div class="legend-item">'
        f'<div class="legend-dot" data-key="{key}"></div>{label}</div>'
        for key, label in legend_entries
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>AWS Network Map - {region}</title>
{inline_assets}
<style>
  :root {{
    --bg: #111827; --ctrl-bg: #1f2937; --ctrl-border: #374151;
    --ctrl-text: #e5e7eb; --ctrl-text-muted: #9ca3af;
    --input-bg: #374151; --input-border: #4b5563;
    --btn-bg: #374151; --btn-border: #4b5563; --btn-text: #d1d5db;
    --btn-hover: #4b5563; --stats-color: #d1d5db;
    --legend-bg: #1f2937; --legend-text: #e5e7eb;
    --tooltip-bg: #1f2937; --tooltip-text: #e5e7eb; --tooltip-border: #374151;
    --edge-color: #666; --edge-label: #aaaaaa; --edge-stroke: #111827;
  }}
  body.light {{
    --bg: #f9fafb; --ctrl-bg: #ffffff; --ctrl-border: #d1d5db;
    --ctrl-text: #111827; --ctrl-text-muted: #6b7280;
    --input-bg: #f3f4f6; --input-border: #d1d5db;
    --btn-bg: #f3f4f6; --btn-border: #d1d5db; --btn-text: #374151;
    --btn-hover: #e5e7eb; --stats-color: #4b5563;
    --legend-bg: #ffffff; --legend-text: #111827;
    --tooltip-bg: #ffffff; --tooltip-text: #111827; --tooltip-border: #d1d5db;
    --edge-color: #9ca3af; --edge-label: #374151; --edge-stroke: #f9fafb;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ height: 100%; overflow: hidden; }}
  body {{ background: var(--bg); color: var(--ctrl-text); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; display: flex; flex-direction: column; transition: background .2s; }}
  #controls {{ background: var(--ctrl-bg); border-bottom: 1px solid var(--ctrl-border); padding: 8px 12px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; flex-shrink: 0; }}
  #controls h1 {{ font-size: 13px; color: var(--ctrl-text-muted); white-space: nowrap; }}
  #controls input {{ background: var(--input-bg); border: 1px solid var(--input-border); color: var(--ctrl-text); padding: 4px 8px; border-radius: 4px; font-size: 12px; width: 170px; }}
  #controls button {{ background: var(--btn-bg); border: 1px solid var(--btn-border); color: var(--btn-text); padding: 4px 10px; border-radius: 4px; font-size: 12px; cursor: pointer; white-space: nowrap; }}
  #controls button:hover {{ background: var(--btn-hover); }}
  #controls button.active {{ background: #2563eb; border-color: #3b82f6; color: #fff; }}
  #stats {{ color: var(--stats-color); font-size: 11px; margin-left: auto; white-space: nowrap; }}
  #network {{ flex: 1; min-height: 0; position: relative; background: var(--bg); }}
  #legend {{ position: fixed; bottom: 12px; right: 12px; background: var(--legend-bg); border: 1px solid var(--ctrl-border); border-radius: 6px; padding: 10px 14px; font-size: 11px; z-index: 10; color: var(--legend-text); }}
  #legend h3 {{ color: var(--ctrl-text-muted); margin-bottom: 6px; font-size: 11px; text-transform: uppercase; letter-spacing: .05em; }}
  .legend-item {{ display: flex; align-items: center; gap: 6px; margin-bottom: 3px; }}
  .legend-dot {{ width: 12px; height: 12px; border-radius: 2px; border: 2px solid; flex-shrink: 0; }}
  div.vis-tooltip {{ background: var(--tooltip-bg) !important; color: var(--tooltip-text) !important; border: 1px solid var(--tooltip-border) !important; border-radius: 6px !important; font-size: 12px !important; max-width: 380px !important; white-space: pre-wrap !important; padding: 8px 12px !important; }}
  #pinHint {{ color: var(--stats-color); font-size: 11px; font-style: italic; }}
</style>
</head>
<body>
<div id="controls">
  <h1>AWS Network Map &mdash; {region} &mdash; {account}</h1>
  <input type="text" id="search" placeholder="Search node..." />
  <button id="btnFit">Fit All</button>
  <button id="btnPhysics" class="active">Physics ON</button>
  <button id="btnUnpin">Unpin All</button>
  <button id="btnCluster">Cluster by VPC</button>
  <button id="btnMode">Light Mode</button>
  <span id="pinHint"></span>
  <span id="stats"></span>
</div>
<div id="network"></div>
<div id="legend">
  <h3>Legend</h3>
{legend_html}
</div>
<script>
const nodesData = {nodes_json};
const edgesData = {edges_json};

// ── Color palettes ───────────────────────────────────────────────────────────
const COLORS = {{
  dark: {{
    vpc:         {{ background: '#1a3a5c', border: '#4a9eff' }},
    subnet_pub:  {{ background: '#1e6b3c', border: '#4ecb71' }},
    subnet_priv: {{ background: '#5c3a1e', border: '#ff9944' }},
    igw:         {{ background: '#2d6b8a', border: '#5bc8f5' }},
    nat:         {{ background: '#6b2d6b', border: '#d45fd4' }},
    ec2_running: {{ background: '#1e4d1e', border: '#aaaaaa' }},
    ec2_stopped: {{ background: '#4d1e1e', border: '#aaaaaa' }},
    ec2_other:   {{ background: '#3a3a1e', border: '#aaaaaa' }},
    alb:         {{ background: '#6b4a00', border: '#ffb300' }},
    nlb:         {{ background: '#006b4a', border: '#00b36b' }},
    rds:         {{ background: '#1a1a6b', border: '#4a4aff' }},
    lambda:      {{ background: '#4a006b', border: '#b300ff' }},
    peering:     {{ background: '#555500', border: '#aaaa00' }},
    tgw:         {{ background: '#2d2d2d', border: '#888888' }},
    endpoint:    {{ background: '#1a4a4a', border: '#00bbbb' }},
    _default:    {{ background: '#333333', border: '#888888' }},
    _font:       '#ffffff',
    _edge:       '#666666',
    _edgeLabel:  '#aaaaaa',
    _edgeStroke: '#111827',
    _netBg:      '#111827',
  }},
  light: {{
    vpc:         {{ background: '#dbeafe', border: '#1d4ed8' }},
    subnet_pub:  {{ background: '#dcfce7', border: '#16a34a' }},
    subnet_priv: {{ background: '#ffedd5', border: '#ea580c' }},
    igw:         {{ background: '#e0f2fe', border: '#0284c7' }},
    nat:         {{ background: '#fae8ff', border: '#a21caf' }},
    ec2_running: {{ background: '#dcfce7', border: '#15803d' }},
    ec2_stopped: {{ background: '#fee2e2', border: '#b91c1c' }},
    ec2_other:   {{ background: '#fef9c3', border: '#854d0e' }},
    alb:         {{ background: '#fef9c3', border: '#b45309' }},
    nlb:         {{ background: '#d1fae5', border: '#047857' }},
    rds:         {{ background: '#e0e7ff', border: '#4338ca' }},
    lambda:      {{ background: '#f3e8ff', border: '#7c3aed' }},
    peering:     {{ background: '#fefce8', border: '#854d0e' }},
    tgw:         {{ background: '#f3f4f6', border: '#6b7280' }},
    endpoint:    {{ background: '#ccfbf1', border: '#0f766e' }},
    _default:    {{ background: '#e5e7eb', border: '#6b7280' }},
    _font:       '#111827',
    _edge:       '#9ca3af',
    _edgeLabel:  '#374151',
    _edgeStroke: '#f9fafb',
    _netBg:      '#f9fafb',
  }},
}};

let currentMode = 'dark';

function applyMode(mode) {{
  currentMode = mode;
  const pal = COLORS[mode];
  document.body.classList.toggle('light', mode === 'light');
  document.getElementById('network').style.background = pal._netBg;

  // Recolor nodes
  dataset.nodes.update(nodesData.map(n => ({{
    id: n.id,
    color: pal[n.colorKey] || pal._default,
    font: {{ color: pal._font, size: 12 }},
  }})));

  // Recolor edges
  const edgeUpdates = [];
  dataset.edges.forEach(e => {{
    edgeUpdates.push({{
      id: e.id,
      color: {{ color: pal._edge, highlight: pal._edgeLabel }},
      font: {{ color: pal._edgeLabel, size: 10, strokeWidth: 3, strokeColor: pal._edgeStroke, background: 'none' }},
    }});
  }});
  dataset.edges.update(edgeUpdates);

  // Update legend dots
  document.querySelectorAll('.legend-dot[data-key]').forEach(dot => {{
    const c = pal[dot.dataset.key] || pal._default;
    dot.style.background = c.background;
    dot.style.borderColor = c.border;
  }});

  document.getElementById('btnMode').textContent = mode === 'dark' ? 'Light Mode' : 'Dark Mode';
}}

// ── Init network ─────────────────────────────────────────────────────────────
const container = document.getElementById('network');
const dataset = {{
  nodes: new vis.DataSet(nodesData),
  edges: new vis.DataSet(edgesData),
}};

const options = {{
  physics: {{
    enabled: true,
    solver: 'barnesHut',
    barnesHut: {{ gravitationalConstant: -8000, springLength: 120, springConstant: 0.04, damping: 0.09 }},
    stabilization: {{ iterations: 300 }},
  }},
  interaction: {{ hover: true, tooltipDelay: 200, navigationButtons: true, keyboard: false }},
  edges: {{
    smooth: {{ type: 'curvedCW', roundness: 0.1 }},
    font: {{ color: '#aaaaaa', size: 10, strokeWidth: 3, strokeColor: '#111827', background: 'none' }},
    color: {{ color: '#666666' }},
  }},
  nodes: {{ margin: 6, widthConstraint: {{ minimum: 80, maximum: 160 }} }},
}};

const network = new vis.Network(container, dataset, options);

// Apply initial legend colours
applyMode('dark');

// Stats
function updateStats() {{
  document.getElementById('stats').textContent =
    `${{dataset.nodes.length}} Resources  |  ${{dataset.edges.length}} Connections`;
}}
updateStats();

// ── Drag to pin ──────────────────────────────────────────────────────────────
let pinnedNodes = new Set();
// Lookup original node data by id for reliable color restoration
const nodesById = {{}};
nodesData.forEach(n => nodesById[n.id] = n);

network.on('dragEnd', function(params) {{
  if (params.nodes.length === 0) return;
  const pal = COLORS[currentMode];
  params.nodes.forEach(nodeId => {{
    const pos = network.getPosition(nodeId);
    const orig = nodesById[nodeId];
    dataset.nodes.update({{
      id: nodeId, x: pos.x, y: pos.y, physics: false,
      color: orig ? (pal[orig.colorKey] || pal._default) : undefined,
      font: {{ color: pal._font, size: 12 }},
    }});
    pinnedNodes.add(nodeId);
  }});
  document.getElementById('pinHint').textContent =
    pinnedNodes.size > 0 ? `${{pinnedNodes.size}} pinned` : '';
}});

// Unpin All
document.getElementById('btnUnpin').addEventListener('click', function() {{
  const pal = COLORS[currentMode];
  const updates = [];
  pinnedNodes.forEach(id => {{
    const orig = nodesById[id];
    updates.push({{
      id, physics: true,
      color: orig ? (pal[orig.colorKey] || pal._default) : undefined,
      font: {{ color: pal._font, size: 12 }},
    }});
  }});
  dataset.nodes.update(updates);
  pinnedNodes.clear();
  document.getElementById('pinHint').textContent = '';
}});

// ── Fit ──────────────────────────────────────────────────────────────────────
document.getElementById('btnFit').addEventListener('click', () => network.fit({{ animation: true }}));

// ── Physics toggle ───────────────────────────────────────────────────────────
let physicsOn = true;
document.getElementById('btnPhysics').addEventListener('click', function() {{
  physicsOn = !physicsOn;
  network.setOptions({{ physics: {{ enabled: physicsOn }} }});
  this.textContent = physicsOn ? 'Physics ON' : 'Physics OFF';
  this.classList.toggle('active', physicsOn);
}});

// ── Light/Dark toggle ────────────────────────────────────────────────────────
document.getElementById('btnMode').addEventListener('click', function() {{
  applyMode(currentMode === 'dark' ? 'light' : 'dark');
}});

// ── Cluster toggle ───────────────────────────────────────────────────────────
let clustered = false;
let clusterIds = [];
let pinnedPositions = {{}}; // saved positions of pinned nodes before clustering
document.getElementById('btnCluster').addEventListener('click', function() {{
  if (clustered) {{
    clusterIds.forEach(id => {{ if (network.isCluster(id)) network.openCluster(id); }});
    clusterIds = [];
    // Restore colours and re-apply pinned state with saved positions
    const pal = COLORS[currentMode];
    dataset.nodes.update(nodesData.map(n => {{
      const pinned = pinnedNodes.has(n.id);
      const pos = pinnedPositions[n.id];
      return {{
        id: n.id,
        color: pal[n.colorKey] || pal._default,
        font: {{ color: pal._font, size: 12 }},
        physics: !pinned,
        ...(pinned && pos ? {{ x: pos.x, y: pos.y }} : {{}}),
      }};
    }}));
    pinnedPositions = {{}};
    clustered = false;
    this.textContent = 'Cluster by VPC';
  }} else {{
    // Save positions of all pinned nodes before they get absorbed into clusters
    pinnedPositions = {{}};
    pinnedNodes.forEach(id => {{
      pinnedPositions[id] = network.getPosition(id);
    }});
    clusterIds = [];
    const groups = {{}};
    dataset.nodes.forEach(n => {{
      if (n.group) {{ groups[n.group] = groups[n.group] || []; groups[n.group].push(n.id); }}
    }});
    const pal = COLORS[currentMode];
    Object.keys(groups).forEach(g => {{
      if (groups[g].length > 1) {{
        const cid = 'cluster_' + g;
        network.cluster({{
          joinCondition: n => n.group === g,
          clusterNodeProperties: {{
            id: cid, label: 'VPC\\n' + g,
            color: pal.vpc, font: {{ color: pal._font }}, shape: 'box',
          }},
        }});
        clusterIds.push(cid);
      }}
    }});
    clustered = true;
    this.textContent = 'Uncluster';
  }}
}});

// Helper: build a node update that always preserves color+font for current mode
function nodeUpdate(n, opacity) {{
  const pal = COLORS[currentMode];
  return {{
    id: n.id,
    opacity,
    color: pal[n.colorKey] || pal._default,
    font: {{ color: pal._font, size: 12 }},
  }};
}}

// ── Search ───────────────────────────────────────────────────────────────────
// Prevent vis.js keyboard shortcuts (-, +, arrows) firing while typing in search
document.getElementById('search').addEventListener('keydown', e => e.stopPropagation());
document.getElementById('search').addEventListener('keyup',   e => e.stopPropagation());

document.getElementById('search').addEventListener('input', function() {{
  const q = this.value.toLowerCase().trim();
  dataset.nodes.update(nodesData.map(n => {{
    const match = !q || (n.label||'').toLowerCase().includes(q) || (n.title||'').toLowerCase().includes(q);
    return nodeUpdate(n, match ? 1 : 0.15);
  }}));
}});

// ── Click: highlight neighbours ───────────────────────────────────────────────
network.on('click', function(params) {{
  if (params.nodes.length === 0) {{
    dataset.nodes.update(nodesData.map(n => nodeUpdate(n, 1)));
    return;
  }}
  const sel = params.nodes[0];
  const conn = new Set(network.getConnectedNodes(sel));
  conn.add(sel);
  dataset.nodes.update(nodesData.map(n => nodeUpdate(n, conn.has(n.id) ? 1 : 0.15)));
}});

document.getElementById('search').insertAdjacentHTML('afterend',
  `<span style="color:var(--stats-color);font-size:11px">Generated: {timestamp}</span>`);
</script>
</body>
</html>
"""
    return html


# ──────────────────────────────────────────────────────────────────────────────
# Mermaid generator
# ──────────────────────────────────────────────────────────────────────────────

def generate_mermaid(data):
    lines = ["graph TB"]

    def sid(s):
        return sanitize_id(s)

    # Build lookup maps
    igw_to_vpc = {}
    for igw in data.get("internet_gateways", []):
        for att in igw.get("Attachments", []):
            igw_to_vpc[igw["InternetGatewayId"]] = att.get("VpcId", "")

    public_subnets = set()
    main_rt = {}
    subnet_rt = {}
    for rt in data.get("route_tables", []):
        rt_id = rt["RouteTableId"]
        vpc_id = rt.get("VpcId", "")
        for assoc in rt.get("Associations", []):
            if assoc.get("Main"):
                main_rt[vpc_id] = rt_id
            sub_id = assoc.get("SubnetId")
            if sub_id:
                subnet_rt[sub_id] = rt_id
    rt_lookup = {rt["RouteTableId"]: rt for rt in data.get("route_tables", [])}
    for subnet in data.get("subnets", []):
        sub_id = subnet["SubnetId"]
        vpc_id = subnet.get("VpcId", "")
        rt_id = subnet_rt.get(sub_id) or main_rt.get(vpc_id, "")
        rt = rt_lookup.get(rt_id, {})
        for route in rt.get("Routes", []):
            if route.get("GatewayId", "").startswith("igw-"):
                public_subnets.add(sub_id)

    # Group resources by VPC/subnet
    subnets_by_vpc = {}
    for subnet in data.get("subnets", []):
        vpc_id = subnet.get("VpcId", "")
        subnets_by_vpc.setdefault(vpc_id, []).append(subnet)

    instances_by_subnet = {}
    for inst in data.get("instances", []):
        sub_id = inst.get("SubnetId", "")
        instances_by_subnet.setdefault(sub_id, []).append(inst)

    rds_by_vpc = {}
    for db in data.get("db_instances", []):
        vpc_id = db.get("DBSubnetGroup", {}).get("VpcId", "")
        rds_by_vpc.setdefault(vpc_id, []).append(db)

    lbs_by_vpc = {}
    for lb in data.get("load_balancers", []):
        vpc_id = lb.get("VpcId", "")
        lbs_by_vpc.setdefault(vpc_id, []).append(lb)

    lambda_by_subnet = {}
    for fn in data.get("lambda_functions", []):
        for sub_id in fn.get("VpcConfig", {}).get("SubnetIds", []):
            lambda_by_subnet.setdefault(sub_id, []).append(fn)

    nat_by_subnet = {}
    for nat in data.get("nat_gateways", []):
        sub_id = nat.get("SubnetId", "")
        nat_by_subnet.setdefault(sub_id, []).append(nat)

    # Build graph
    for vpc in data.get("vpcs", []):
        vpc_id = vpc["VpcId"]
        vpc_name = get_name(vpc.get("Tags"), vpc_id)
        cidr = vpc.get("CidrBlock", "")
        lines.append(f'  subgraph {sid(vpc_id)}["{vpc_id}\\n{vpc_name}\\n{cidr}"]')

        # IGWs
        for igw in data.get("internet_gateways", []):
            if igw_to_vpc.get(igw["InternetGatewayId"]) == vpc_id:
                igw_id = igw["InternetGatewayId"]
                igw_name = get_name(igw.get("Tags"), igw_id)
                lines.append(f'    {sid(igw_id)}["{igw_id}\\nIGW\\n{igw_name}"]')

        # Subnets
        for subnet in subnets_by_vpc.get(vpc_id, []):
            sub_id = subnet["SubnetId"]
            sub_name = get_name(subnet.get("Tags"), sub_id)
            cidr_sub = subnet.get("CidrBlock", "")
            az = subnet.get("AvailabilityZone", "")
            visibility = "Public" if sub_id in public_subnets else "Private"
            lines.append(f'    subgraph {sid(sub_id)}["{sub_id}\\n{sub_name}\\n{cidr_sub}\\n{az} ({visibility})"]')

            # NAT GWs
            for nat in nat_by_subnet.get(sub_id, []):
                nat_id = nat["NatGatewayId"]
                nat_name = get_name(nat.get("Tags"), nat_id)
                lines.append(f'      {sid(nat_id)}["{nat_id}\\nNAT GW\\n{nat_name}"]')

            # EC2
            for inst in instances_by_subnet.get(sub_id, []):
                inst_id = inst["InstanceId"]
                inst_name = get_name(inst.get("Tags"), inst_id)
                itype = inst.get("InstanceType", "")
                state = inst.get("State", {}).get("Name", "")
                lines.append(f'      {sid(inst_id)}(["{inst_id}\\n{inst_name}\\n{itype} {state}"])')

            # Lambda
            for fn in lambda_by_subnet.get(sub_id, []):
                fn_name = fn.get("FunctionName", "")
                fn_arn = fn.get("FunctionArn", fn_name)
                lines.append(f'      {sid(fn_arn)}(["{fn_name}\\nLambda"])')

            lines.append("    end")  # end subnet

        # RDS at VPC level
        for db in rds_by_vpc.get(vpc_id, []):
            db_id = db["DBInstanceIdentifier"]
            engine = db.get("Engine", "")
            iclass = db.get("DBInstanceClass", "")
            lines.append(f'    {sid(db_id)}["{db_id}\\n{engine}\\n{iclass}"]')

        # LBs at VPC level
        for lb in lbs_by_vpc.get(vpc_id, []):
            lb_name = lb.get("LoadBalancerName", "")
            lb_arn = lb["LoadBalancerArn"]
            lb_type = lb.get("Type", "").upper()
            lines.append(f'    {sid(lb_arn)}["{lb_name}\\n{lb_type}"]')

        lines.append("  end")  # end VPC

    # VPC Peering edges
    for peer in data.get("vpc_peering", []):
        peer_id = peer["VpcPeeringConnectionId"]
        req_vpc = peer.get("RequesterVpcInfo", {}).get("VpcId", "")
        acc_vpc = peer.get("AccepterVpcInfo", {}).get("VpcId", "")
        if req_vpc and acc_vpc:
            lines.append(f'  {sid(req_vpc)} <-.Peering {peer_id}.-> {sid(acc_vpc)}')

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main():
    data_path = sys.argv[1] if len(sys.argv) > 1 else "aws_data.json"
    print(f"Reading {data_path}...")
    data = load_data(data_path)
    meta = data.get("_meta", {})

    print("Building graph...")
    builder = NetworkGraphBuilder(data)
    nodes, edges = builder.build()
    print(f"  {len(nodes)} nodes, {len(edges)} edges")

    print("Writing network_map.html...")
    html = generate_html(nodes, edges, meta)
    with open("network_map.html", "w", encoding="utf-8") as f:
        f.write(html)

    print("Writing network_map.md...")
    mermaid = generate_mermaid(data)
    with open("network_map.md", "w", encoding="utf-8") as f:
        f.write("# AWS Network Map\n\n")
        f.write(f"**Region:** {meta.get('region','')}  \n")
        f.write(f"**Account:** {meta.get('account','')}  \n")
        f.write(f"**Generated:** {meta.get('timestamp','')}  \n\n")
        f.write("```mermaid\n")
        f.write(mermaid)
        f.write("\n```\n")

    print("Done.")
    print("  network_map.html  - open in browser")
    print("  network_map.md    - paste into https://mermaid.live")


if __name__ == "__main__":
    main()
