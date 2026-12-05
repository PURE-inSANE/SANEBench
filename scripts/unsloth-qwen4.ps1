<#
.SYNOPSIS
    Startet Qwen4-35B-A3B (UD-Q4_K_M) in Unsloth Studio mit den optimierten Offload-Parametern.

.DESCRIPTION
    Gemessene Bestwerte auf RTX 3060 12 GB + 31 GB RAM:
        gpu_memory_mode = manual, gpu_layers = 99 (= alle), n_cpu_moe = 41,
        max_seq_length = 131072, load_mode = mmap
    -> 2,4 GB Gewichte auf GPU, ~30 GB im Host-RAM, ~7 GB resident, ~10,5 tok/s,
       MTP-Speculative aktiv, Vision-Encoder auf GPU.

    Das Skript ist idempotent: laeuft das Modell bereits mit genau diesen Werten,
    wird nichts neu geladen (ausser -Force).

.PARAMETER ContextSize
    Kontextlaenge in Tokens (Default 131072).

.PARAMETER CpuMoeLayers
    Anzahl der MoE-Expert-Layer, die auf der CPU bleiben (Default 41).

.PARAMETER Port
    Port des Studio-Backends (Default 8888).

.PARAMETER Force
    Auch neu laden, wenn die Parameter bereits aktiv sind.

.PARAMETER StartApp
    Unsloth Desktop starten, falls das Backend nicht erreichbar ist.

.PARAMETER Benchmark
    Nach dem Laden einen kurzen Testchat fahren und tok/s ausgeben.

.EXAMPLE
    .\unsloth-qwen4.ps1
    .\unsloth-qwen4.ps1 -ContextSize 65536 -Benchmark
    .\unsloth-qwen4.ps1 -StartApp -Force
#>
[CmdletBinding()]
param(
    [int]$ContextSize = 131072,
    [int]$CpuMoeLayers = 41,
    [int]$Port = 8888,
    [string]$ModelPath = "",
    [switch]$Force,
    [switch]$StartApp,
    [switch]$Benchmark
)

$ErrorActionPreference = "Stop"
$Base = "http://127.0.0.1:$Port"
$SecretFile = Join-Path $env:USERPROFILE ".unsloth\studio\auth\.desktop_secret"
$TokenFile = Join-Path $env:TEMP "unsloth-token.txt"
$Repo = "unsloth/Qwen4-35B-A3B-GGUF"
$Variant = "UD-Q4_K_M"
$ModelId = $Repo
$AppExe = Join-Path $env:LOCALAPPDATA "Unsloth Studio (Desktop)\unsloth-studio.exe"

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Fail([string]$Text) { Write-Host "FEHLER: $Text" -ForegroundColor Red; exit 1 }

function Test-Port {
    param([int]$P)
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $c.Connect("127.0.0.1", $P)
        $c.Close()
        return $true
    } catch {
        return $false
    }
}

function New-Token {
    if (-not (Test-Path $SecretFile)) { Fail "Desktop-Secret nicht gefunden: $SecretFile" }
    $secret = (Get-Content $SecretFile -Raw).Trim()
    $body = @{ secret = $secret } | ConvertTo-Json -Compress
    $r = Invoke-RestMethod -Uri "$Base/api/auth/desktop-login" -Method Post -Body $body -ContentType "application/json" -TimeoutSec 20
    Set-Content -Path $TokenFile -Value $r.access_token -NoNewline -Encoding ascii
    return $r.access_token
}

function Get-Token {
    if (Test-Path $TokenFile) {
        $t = (Get-Content $TokenFile -Raw).Trim()
        if ($t) { return $t }
    }
    return (New-Token)
}

function Invoke-Studio {
    param([string]$Path, [string]$Method = "GET", $Body = $null, [int]$Timeout = 60)
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $p = @{
            Uri             = "$Base$Path"
            Method          = $Method
            Headers         = @{ Authorization = "Bearer $(Get-Token)" }
            TimeoutSec      = $Timeout
            UseBasicParsing = $true
        }
        if ($null -ne $Body) {
            $p.Body = ($Body | ConvertTo-Json -Compress -Depth 12)
            $p.ContentType = "application/json"
        }
        try {
            return (Invoke-WebRequest @p).Content
        } catch {
            $resp = $_.Exception.Response
            if ($resp -and [int]$resp.StatusCode -eq 401 -and $attempt -eq 1) {
                Remove-Item $TokenFile -ErrorAction SilentlyContinue
                continue
            }
            throw
        }
    }
}

function Resolve-ModelPath {
    $root = Join-Path (Join-Path $env:USERPROFILE ".unsloth") "studio"
    $candidates = @()
    # 1) Kandidaten aus dem HF-Cache des Studios (Standard: C:\Strata\Models oder ~\.cache\huggingface)
    $roots = @("C:\Strata\Models\hub", (Join-Path $env:USERPROFILE ".cache\huggingface\hub"))
    foreach ($r in $roots) {
        $dir = Join-Path $r "models--unsloth--Qwen4-35B-A3B-GGUF\snapshots"
        if (Test-Path $dir) {
            $candidates += Get-ChildItem $dir -Directory | ForEach-Object {
                Get-ChildItem (Join-Path $_.FullName $Variant) -Filter "*-00001-of-*.gguf" -ErrorAction SilentlyContinue
            }
        }
    }
    $best = $candidates | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $best) { Fail "Kein GGUF fuer $Repo / $Variant gefunden. Erst in Unsloth Studio herunterladen." }
    return $best.FullName
}

# --- 1. Backend erreichbar? -------------------------------------------------
if (-not (Test-Port $Port)) {
    if ($StartApp) {
        if (-not (Test-Path $AppExe)) { Fail "Unsloth Desktop nicht gefunden: $AppExe" }
        Write-Step "Backend offline - starte Unsloth Desktop ..."
        Start-Process $AppExe | Out-Null
        $deadline = (Get-Date).AddSeconds(240)
        while ((Get-Date) -lt $deadline -and -not (Test-Port $Port)) { Start-Sleep -Seconds 3 }
        if (-not (Test-Port $Port)) { Fail "Backend nach 240 s nicht erreichbar (Port $Port)." }
    } else {
        Fail "Studio-Backend laeuft nicht auf Port $Port. Mit -StartApp automatisch starten."
    }
}

# --- 2. Modellpfad ermitteln ------------------------------------------------
if (-not $ModelPath) { $ModelPath = Resolve-ModelPath }
if (-not (Test-Path $ModelPath)) { Fail "Modellpfad existiert nicht: $ModelPath" }

# --- 3. Laeuft schon alles optimal? -----------------------------------------
$status = (Invoke-Studio "/api/inference/status") | ConvertFrom-Json
$alreadyOk = (
    $status.active_model -eq $ModelId -and
    $status.gpu_memory_mode -eq "manual" -and
    [int]$status.n_cpu_moe -eq $CpuMoeLayers -and
    [int]$status.context_length -eq $ContextSize -and
    $status.load_in_flight -eq $false -and
    ($status.loaded -contains $ModelId)
)

if ($alreadyOk -and -not $Force) {
    Write-Step "Modell laeuft bereits mit den optimierten Parametern - kein Reload."
} else {
    Write-Step "Lade $ModelId ($Variant) mit n_cpu_moe=$CpuMoeLayers, ctx=$ContextSize ..."
    $body = @{
        model_path      = $ModelPath
        gguf_variant    = $Variant
        load_mode       = "mmap"
        gpu_memory_mode = "manual"
        gpu_layers      = 99
        n_cpu_moe       = $CpuMoeLayers
        max_seq_length  = $ContextSize
        force_reload    = $true
    }
    $null = Invoke-Studio -Path "/api/inference/load" -Method Post -Body $body -Timeout 180

    $deadline = (Get-Date).AddMinutes(20)
    $phase = ""
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 5
        try { $lp = (Invoke-Studio "/api/inference/load-progress") | ConvertFrom-Json } catch { continue }
        $phase = $lp.phase
        if ($phase -eq "ready") { break }
        if ($phase -in @("failed", "error", "cancelled")) { Fail "Laden fehlgeschlagen (phase=$phase, warning=$($lp.warning))" }
    }
    if ($phase -ne "ready") { Fail "Timeout beim Laden (phase=$phase)." }
}

# --- 4. Ergebnis pruefen ----------------------------------------------------
$status = (Invoke-Studio "/api/inference/status") | ConvertFrom-Json
if (-not ($status.loaded -contains $ModelId)) { Fail "Modell ist nach dem Laden nicht aktiv." }

[pscustomobject]@{
    Modell          = $ModelId
    Variante        = $status.gguf_variant
    Modus           = $status.gpu_memory_mode
    GpuLayers       = $status.gpu_layers
    NcpuMoe         = $status.n_cpu_moe
    Kontext         = $status.context_length
    Gewichte_GPU_GB = [math]::Round($status.gpu_weights_mib / 1024, 1)
    Gewichte_RAM_GB = [math]::Round($status.host_weights_mib / 1024, 1)
    Resident_GB     = [math]::Round($status.resident_mib / 1024, 1)
    MtpFallback     = if ($status.spec_fallback_reason) { $status.spec_fallback_reason } else { "-" }
    VisionFallback  = if ($status.mmproj_fallback_reason) { $status.mmproj_fallback_reason } else { "-" }
    LlamaCpp        = $status.llama_cpp_installed_tag
    Warnung         = if ($status.memory_warning) { $status.memory_warning } else { "-" }
} | Format-List

# --- 5. Optionaler Benchmark -------------------------------------------------
if ($Benchmark) {
    Write-Step "Benchmark (80 Tokens) ..."
    $chat = @{
        model    = $ModelId
        messages = @(@{ role = "user"; content = "Schreibe die ersten 3 Zeilen einer Fibonacci-Funktion in PureBasic. Nur Code." })
        max_tokens = 80
        stream   = $false
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $resp = (Invoke-Studio "/v1/chat/completions" -Method Post -Body $chat -Timeout 900) | ConvertFrom-Json
    $sw.Stop()
    $tok = $resp.usage.completion_tokens
    if ($tok -gt 0) {
        Write-Host ("    {0:N1} tok/s ({1} Tokens in {2:N1} s)" -f ($tok / $sw.Elapsed.TotalSeconds), $tok, $sw.Elapsed.TotalSeconds) -ForegroundColor Green
    }
}

Write-Host "Bereit: $Base  (Modell $ModelId)" -ForegroundColor Green
exit 0
