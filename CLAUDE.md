# AWS Lab - Project Context

## Goal
Generate visual maps of an inherited AWS lab (us-east-1) to make topology immediately understandable.

## Project Directory
`C:\Users\detay\Documents\claude\awslab\`

## Scripts
| File | Purpose |
|---|---|
| `collect_aws_data.py` | Queries AWS APIs via boto3 → `aws_data.json` |
| `generate_network_map.py` | `aws_data.json` → `network_map.html` + `network_map.md` |
| `generate_resource_map.py` | `aws_data.json` → `resource_map.html` |
| `setup_and_run.ps1` | One-shot install + run (Admin PowerShell) |

## Run Sequence
```powershell
python collect_aws_data.py
python generate_network_map.py
python generate_resource_map.py
```

## Key Design Decisions
- `aws_data.json` is the intermediate artifact — re-run only the generate scripts when tweaking output
- vis.js embedded inline in `network_map.html` if `vis-network.min.js` / `vis-network.min.css` are present; falls back to CDN
- Security groups shown in tooltips only (not graph nodes) to reduce clutter
- Only VPC-attached Lambda functions appear on the network map
- Public subnet detection: route table has a route with GatewayId starting with `igw-`

## Full Plan
See `PLAN.md` for complete design details.
