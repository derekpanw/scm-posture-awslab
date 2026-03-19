# setup_and_run.ps1
# Run from an elevated (Admin) PowerShell window.
# Usage: .\setup_and_run.ps1

$ErrorActionPreference = "Stop"
Set-Location "C:\Users\detay\Documents\claude\awslab"

Write-Host "=== Phase 1: Install prerequisites ===" -ForegroundColor Cyan

# 1a. AWS CLI
if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    Write-Host "Installing AWS CLI..." -ForegroundColor Yellow
    winget install --id Amazon.AWSCLI --silent --accept-package-agreements --accept-source-agreements
    # Refresh PATH
    $env:PATH = [System.Environment]::GetEnvironmentVariable("PATH","Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("PATH","User")
} else {
    Write-Host "AWS CLI already installed: $(aws --version 2>&1)" -ForegroundColor Green
}

# 1b. Python 3.12
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Python 3.12..." -ForegroundColor Yellow
    winget install --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
    $env:PATH = [System.Environment]::GetEnvironmentVariable("PATH","Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("PATH","User")
} else {
    Write-Host "Python already installed: $(python --version 2>&1)" -ForegroundColor Green
}

# 1c. boto3
Write-Host "Installing boto3..." -ForegroundColor Yellow
pip install --quiet boto3

# 1d. Configure AWS credentials
Write-Host ""
Write-Host "=== Phase 2: Configure AWS credentials ===" -ForegroundColor Cyan
Write-Host "Run 'aws configure' to enter your Access Key, Secret Key, region=us-east-1, output=json"
Write-Host "Then run 'aws sts get-caller-identity' to verify."
Write-Host ""
$configure = Read-Host "Press ENTER to run 'aws configure' now, or type 'skip' to skip"
if ($configure -ne "skip") {
    aws configure
    Write-Host ""
    Write-Host "Verifying identity..." -ForegroundColor Yellow
    aws sts get-caller-identity
}

# 1e. Download vis.js assets (for offline use)
Write-Host ""
Write-Host "=== Phase 3: Download vis.js assets ===" -ForegroundColor Cyan
if (-not (Test-Path "vis-network.min.js")) {
    Write-Host "Downloading vis-network.min.js..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri "https://unpkg.com/vis-network@9.1.9/standalone/umd/vis-network.min.js" -OutFile "vis-network.min.js"
} else {
    Write-Host "vis-network.min.js already present." -ForegroundColor Green
}
if (-not (Test-Path "vis-network.min.css")) {
    Write-Host "Downloading vis-network.min.css..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri "https://unpkg.com/vis-network@9.1.9/styles/vis-network.min.css" -OutFile "vis-network.min.css"
} else {
    Write-Host "vis-network.min.css already present." -ForegroundColor Green
}

# Phase 4: Run the scripts
Write-Host ""
Write-Host "=== Phase 4: Collect AWS data ===" -ForegroundColor Cyan
python collect_aws_data.py

Write-Host ""
Write-Host "=== Phase 5: Generate maps ===" -ForegroundColor Cyan
python generate_network_map.py
python generate_resource_map.py

Write-Host ""
Write-Host "=== Done! Opening output files... ===" -ForegroundColor Green
Start-Process "network_map.html"
Start-Process "resource_map.html"

Write-Host ""
Write-Host "Files created:" -ForegroundColor Cyan
Write-Host "  network_map.html  - Interactive vis.js graph" -ForegroundColor White
Write-Host "  network_map.md    - Mermaid diagram (paste into mermaid.live)" -ForegroundColor White
Write-Host "  resource_map.html - Searchable resource inventory" -ForegroundColor White
Write-Host "  aws_data.json     - Raw data (inspect to verify)" -ForegroundColor White
