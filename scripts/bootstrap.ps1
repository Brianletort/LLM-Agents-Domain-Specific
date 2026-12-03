$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv for the current user..."
    irm https://astral.sh/uv/install.ps1 | iex
    $env:Path = "$env:USERPROFILE\.local\bin;" + $env:Path
}

uv sync --frozen
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Copied .env.example to .env. Add a model only when you want live mode."
}
uv run python -m atlas_lab doctor
