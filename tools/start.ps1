# Starts the check page in Docker and opens it in the browser.
#   -NoBrowser  do not open the browser
#   -NoWait     do not wait for the Enter key. The page stays on until "docker stop sap2data-page"
param([switch]$NoBrowser, [switch]$NoWait)
$ErrorActionPreference = 'Stop'
$home_ = Split-Path $PSScriptRoot
$name = 'sap2data-page'
$output = Join-Path (Get-Location).Path 'output'
$model = 'qwen2.5-1.5b-instruct-q4_k_m.gguf'
$modelHash = '6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'
$modelUrl = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/$model"

function Stop-WithMessage($text) {
  Write-Host ''; Write-Host $text -ForegroundColor Yellow
  exit 1
}

# Windows PowerShell turns everything that docker writes to stderr into an error, so only the exit code counts here
function Test-Docker { $ErrorActionPreference = 'Continue'; $null = & docker @args 2>$null; return $LASTEXITCODE -eq 0 }
function Read-Docker { $ErrorActionPreference = 'Continue'; $text = & docker @args 2>$null; if ($LASTEXITCODE -eq 0) { return "$text".Trim() } else { return '' } }

function Get-Model {
  $folder = Join-Path $home_ 'models'
  $target = Join-Path $folder $model
  Write-Host 'A small language model helps with bills whose labels are unusual. It runs on this computer.'
  if ((Read-Host 'Download it now? It has 1.1 GB, and everything else works without it (y/n)') -notmatch '^\s*[yYoO]') { return }
  $null = New-Item -ItemType Directory -Force $folder
  & curl.exe -L --fail -C - -o "$target.part" $modelUrl
  if ($LASTEXITCODE -ne 0) { Write-Host 'The download did not work. The program starts without the model.' -ForegroundColor Yellow; return }
  if ((Get-FileHash "$target.part" -Algorithm SHA256).Hash -ne $modelHash) {
    Remove-Item "$target.part"
    Write-Host 'The downloaded file is not the expected one, so it was removed. The program starts without the model.' -ForegroundColor Yellow
    return
  }
  Move-Item "$target.part" $target -Force
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Stop-WithMessage "Docker Desktop is needed and was not found.`nInstall it from https://www.docker.com/products/docker-desktop/ and start this again."
}
if (-not (Test-Docker info)) {
  $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
  if (-not (Test-Path $desktop)) { Stop-WithMessage 'Docker is not running. Start it, and then start this again.' }
  Write-Host 'Starting Docker Desktop. This takes a minute or two...'
  Start-Process $desktop
  $until = (Get-Date).AddMinutes(4)
  while (-not (Test-Docker info)) {
    if ((Get-Date) -gt $until) { Stop-WithMessage 'Docker Desktop did not start. Open it yourself, wait until it is ready, and start this again.' }
    Start-Sleep 3
  }
}

$version = [regex]::Match((Get-Content (Join-Path $home_ 'pyproject.toml') -Raw), '(?m)^version = "(.+?)"').Groups[1].Value
$labels = Read-Docker image inspect -f '{{json .Config.Labels}}' sap2data  # Windows PowerShell loses quotes inside of an argument
if ($labels -notmatch ('"sap2data\.version":"' + [regex]::Escape($version) + '"')) {
  Write-Host "Setting up sap2data $version. This happens once and takes 5 to 10 minutes. It needs the internet."
  $ErrorActionPreference = 'Continue'
  & docker build --label "sap2data.version=$version" -t sap2data $home_
  if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'The setup did not work. The lines above say why.' }
  $ErrorActionPreference = 'Stop'
  if (-not $NoWait -and -not (Get-ChildItem (Join-Path $home_ 'models') -Filter *.gguf -ErrorAction SilentlyContinue)) { Get-Model }
}

$running = Read-Docker inspect -f '{{.Image}}' $name
if ($running -and $running -ne (Read-Docker image inspect -f '{{.Id}}' sap2data)) { $null = Test-Docker stop $name; $running = '' }  # from before an update
if ($running) {
  # A running page keeps the output folder from its original launch.
  $mounts = Read-Docker inspect -f '{{json .Mounts}}' $name | ConvertFrom-Json
  $output = ($mounts | Where-Object { $_.Destination -eq '/out' }).Source
  $port = (Read-Docker port $name 8000).Split(':')[-1]
} else {
  $models = Join-Path $home_ 'models'; $settings = Join-Path $home_ 'settings.json'
  $null = New-Item -ItemType Directory -Force $output, $models
  if (-not (Test-Path -LiteralPath $settings)) {
    Set-Content -LiteralPath $settings -Value '{"dollar": null}' -Encoding Ascii
  }
  $used = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ForEach-Object { $_.Port }
  $port = 8000..8020 | Where-Object { $used -notcontains $_ } | Select-Object -First 1
  $ErrorActionPreference = 'Continue'
  $null = & docker run -d --rm --name $name -p "127.0.0.1:${port}:8000" --memory 2g --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true `
    -e SAP_PARSE_OUT=/out -e SAP_PARSE_SETTINGS=/app -v "${output}:/out" -v "${settings}:/app/settings.json" -v "${models}:/app/models:ro" --entrypoint uvicorn sap2data sap2data.web.check_page:app --host 0.0.0.0 --log-level warning
  if ($LASTEXITCODE -ne 0) { Stop-WithMessage 'The page could not be started. The lines above say why.' }
  $ErrorActionPreference = 'Stop'
}

$address = "http://localhost:$port"
$until = (Get-Date).AddSeconds(60)
while ($true) {
  try { $null = Invoke-WebRequest "$address/health" -UseBasicParsing -TimeoutSec 3; break }
  catch { if ((Get-Date) -gt $until) { Stop-WithMessage "The page does not answer. ""docker logs $name"" may say why." }; Start-Sleep 1 }
}
if (-not $NoBrowser) { Start-Process $address }
Write-Host ''
Write-Host "sap2data is on: $address" -ForegroundColor Green
Write-Host "Saved results are in $output"
if ($NoWait) { exit 0 }
$null = Read-Host 'Press Enter to turn it off'
$null = Test-Docker stop $name
