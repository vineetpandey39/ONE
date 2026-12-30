$ErrorActionPreference = "Stop"

# All entry points share one startup lock; process exit releases ownership.
$oneStartupMutex = New-Object System.Threading.Mutex($false, "Local\ONE-Suite-Startup")
try { $oneStartupAcquired = $oneStartupMutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $oneStartupAcquired = $true }
if (-not $oneStartupAcquired) { Write-Host "ONE startup already in progress"; exit 0 }

$oneRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$floor13AutonomousLauncher = Join-Path $oneRoot 'one-company/floors/floor_13_claude_studio/start-autonomous.ps1'
if(Test-Path -LiteralPath $floor13AutonomousLauncher){try{& $floor13AutonomousLauncher}catch{Write-Warning $_}}
$sourceRoot = Join-Path $oneRoot "src"
$dataRoot = Join-Path $oneRoot "data"
$venvPython = Join-Path $sourceRoot ".venv\Scripts\python.exe"
$basePython = Join-Path $oneRoot ".python\cpython-3.12.13-windows-x86_64-none\python.exe"
$pythonExe = if (Test-Path $venvPython) { $venvPython } else { $basePython }
$dailyGovernorLauncher = Join-Path $oneRoot 'start-governor.ps1'
if (Test-Path -LiteralPath $dailyGovernorLauncher) {
    try { & $dailyGovernorLauncher } catch { Write-Warning "Daily governor launch failed: $($_.Exception.Message)" }
}
$ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
$pidFile = Join-Path $oneRoot "one-server.pid"
$workerPidFile = Join-Path $oneRoot "one-worker.pid"
$companyPidFile = Join-Path $oneRoot "one-company.pid"
$floorsWorkerPidFile = Join-Path $oneRoot "one-floors-worker.pid"
$sanjeevaniPidFile = Join-Path $oneRoot "sanjeevani-server.pid"

# LAO depends on Docker Desktop, but Docker's user-session engine can take a
# while to come up after logon (and can occasionally wedge in its Secrets
# Engine startup).  Keep LAO recovery detached from ONE so a slow Docker boot
# never delays this script, while the existing ONE-AutoRestart five-minute
# task provides LAO with the same durable retry cadence.  The LAO bootstrap is
# idempotent and refuses to recreate containers or volumes.
$laoBootstrap = Join-Path $oneRoot 'watchdogs\lao-bootstrap.ps1'
if (Test-Path -LiteralPath $laoBootstrap) {
    try {
        $laoBootstrapRunning = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -and $_.CommandLine -like "*$laoBootstrap*" } |
            Select-Object -First 1
        if (-not $laoBootstrapRunning) {
            Start-Process -FilePath 'powershell.exe' `
                -ArgumentList @('-NoProfile', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass', '-File', $laoBootstrap) `
                -WorkingDirectory (Split-Path -Parent $laoBootstrap) `
                -WindowStyle Hidden | Out-Null
        }
    } catch {
        Write-Host "LAO bootstrap launch degraded: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

function Test-ProcessAlreadyRunning {
    <#
      Defense-in-depth check ON TOP OF the .pid file, keyed on what a
      process ACTUALLY is (its command line / listening port) rather than
      trusting a saved pid alone.

      Confirmed live 2026-08-22: openjarvis serve, one_agent_worker.py and
      one-company/server.py were each found running TWICE simultaneously --
      once via .venv\Scripts\python.exe, once via the bundled
      .python\cpython-...\python.exe. $pythonExe only ever resolves to ONE
      of those per invocation (venv preferred if it exists), so a single
      run of this script can't itself cause that pairing -- but the
      Scheduled Task (ONE-AutoStart, fires at logon) can run this script
      before the venv is ready (e.g. right after a fresh checkout/restore),
      recording the *bundled* python's pid into the .pid file. Any later
      run then finds venvPython exists, resolves $pythonExe to the venv
      copy, reads the .pid file, sees the bundled-python pid is still
      alive (Get-Process -Id only checks "does a process with this pid
      exist", not "is it actually still this role"), so $running looks
      true... except that specific edge only protects re-runs -- the FIRST
      time the mismatch happens (or if the .pid file is stale/missing) the
      pid-only check has nothing to compare against and launches a second
      copy via whichever python resolves at that moment. Checking the
      actual command line (or listening port) directly closes that gap
      regardless of which python.exe wrote the .pid file, or whether it
      wrote one at all.

      Returns the matching pid (>0) if something is already running the
      given role, 0 otherwise.
    #>
    param(
        [string]$CommandLineMatch,
        [int]$ListenPort = 0
    )
    if ($ListenPort -gt 0) {
        $conn = Get-NetTCPConnection -LocalPort $ListenPort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($conn) { return $conn.OwningProcess }
    }
    $match = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like $CommandLineMatch } |
        Select-Object -First 1
    if ($match) { return $match.ProcessId }
    return 0
}

function Get-SavedPid {
    <#
      Reads a .pid file and returns the pid, or 0 if there isn't a usable one.

      Confirmed live 2026-08-15: after an unclean shutdown all three .pid
      files were exactly 7 null bytes -- NTFS had recorded the size (a
      5-digit pid + CRLF) but never flushed the data, so it zero-filled.
      The old code did [int](Get-Content ...) directly, which threw
      "Cannot convert value \"\" to type System.Int32", and because
      $ErrorActionPreference = "Stop" is set at the top of this script that
      killed the whole startup before anything launched -- which is exactly
      why auto-start silently stopped working.

      Returns 0 rather than $null on purpose: callers must then guard with
      -gt 0, because Get-Process -Id 0 succeeds on Windows (it's the System
      Idle Process) and would otherwise report the service as "running".
    #>
    param([string]$Path)
    if (-not (Test-Path $Path)) { return 0 }
    try {
        $raw = (Get-Content $Path -Raw -ErrorAction Stop) -replace '[^0-9]', ''
        if ([string]::IsNullOrWhiteSpace($raw)) { return 0 }
        return [int]$raw
    } catch {
        return 0
    }
}
$logFile = Join-Path $oneRoot "one-server.log"
$errorLogFile = Join-Path $oneRoot "one-server-error.log"
$workerLogFile = Join-Path $oneRoot "one-worker.log"
$workerErrorLogFile = Join-Path $oneRoot "one-worker-error.log"
$floorsWorkerLogFile = Join-Path $oneRoot "one-floors-worker.log"
$floorsWorkerErrorLogFile = Join-Path $oneRoot "one-floors-worker-error.log"
$sanjeevaniLogFile = Join-Path $oneRoot "sanjeevani-server.log"
$sanjeevaniErrorLogFile = Join-Path $oneRoot "sanjeevani-server-error.log"

function Save-LogHistory {
    param([Parameter(Mandatory = $true)][string]$Path)
    # Byte streaming avoids PowerShell line parsing of NUL-filled crash logs.
    try {
        if ((Test-Path -LiteralPath $Path) -and (Get-Item -LiteralPath $Path).Length -gt 0) {
            $history = [System.IO.Path]::ChangeExtension($Path, $null) + 'history.log'
            if ((Test-Path -LiteralPath $history) -and (Get-Item -LiteralPath $history).Length -gt 8MB) {
                Move-Item -LiteralPath $history -Destination ($history + '.' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '.bak')
            }
            $source = $null
            $destination = $null
            try {
                $source = [System.IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
                $destination = [System.IO.File]::Open($history, 'Append', 'Write', 'Read')
                $marker = [System.Text.Encoding]::UTF8.GetBytes("`r`n===== $(Get-Date -Format o) rotated: $Path =====`r`n")
                $destination.Write($marker, 0, $marker.Length)
                $source.CopyTo($destination)
            } finally {
                if ($source) { $source.Dispose() }
                if ($destination) { $destination.Dispose() }
            }
        }
    } catch {
        Write-Warning "Log history preservation failed: $($_.Exception.Message)"
    }
    return $Path
}

$env:OPENJARVIS_HOME = $dataRoot
$sourcePythonPath = Join-Path $sourceRoot "src"
$sitePackagesPath = Join-Path $sourceRoot ".venv\Lib\site-packages"
$env:PYTHONPATH = "$sourcePythonPath;$sitePackagesPath"
$modelCacheRoot = Join-Path $dataRoot "model_cache"
$runtimeHome = Join-Path $dataRoot "runtime_home"
New-Item -ItemType Directory -Force -Path $modelCacheRoot | Out-Null
New-Item -ItemType Directory -Force -Path $runtimeHome | Out-Null
# Preserve the real Windows owner profile for discovering separately installed
# CLIs. HOME/USERPROFILE below intentionally isolate ONE runtime data on E:.
$env:ONE_OWNER_PROFILE = $env:USERPROFILE
# Claude Code stores subscription OAuth under the owner's .claude directory.
# Keep runtime caches isolated on E: without hiding that authenticated session
# from HELIOS's bounded CLI repair fallback.
$env:CLAUDE_CONFIG_DIR = Join-Path $env:ONE_OWNER_PROFILE ".claude"
$env:HOME = $runtimeHome
$env:USERPROFILE = $runtimeHome
$runtimeDrive = Split-Path -Qualifier $runtimeHome
$runtimePath = $runtimeHome.Substring($runtimeDrive.Length)
$env:HOMEDRIVE = $runtimeDrive
$env:HOMEPATH = $runtimePath
# Git also follows the isolated HOME. A NUL-filled .gitconfig here made every
# HELIOS repair report a clean worker repository as "dirty" because `git
# status` actually exited 128 before Claude/Codex could run. Validate it on
# every launch; quarantine only an invalid config and replace it with a valid
# minimal file. Repository-local identity remains authoritative.
$ONE_RuntimeGitConfig = Join-Path $runtimeHome ".gitconfig"
if (Test-Path -LiteralPath $ONE_RuntimeGitConfig) {
    & git config --global --list *> $null
    if ($LASTEXITCODE -ne 0) {
        $ONE_GitConfigBackup = "$ONE_RuntimeGitConfig.corrupt-$((Get-Date).ToString('yyyyMMdd-HHmmss'))"
        Move-Item -LiteralPath $ONE_RuntimeGitConfig -Destination $ONE_GitConfigBackup
        Set-Content -LiteralPath $ONE_RuntimeGitConfig -Encoding UTF8 -Value @(
            "# ONE isolated runtime Git configuration."
            "# Repository-local identity and policy remain authoritative."
        )
    }
}
# Keep one canonical Ollama inventory. Without this, Windows' desktop Ollama
# and ONE can resolve different HOME directories and show different fleets.
$env:OLLAMA_MODELS = Join-Path $runtimeHome ".ollama\models"
# Ollama runs on the CPU only (2026-10-05). The 8 GB RTX 3070 Ti also drives the monitor and has ~200 MB to spare:
# a 9B model loaded onto it took the whole machine down on 2026-10-02, and qwen3.5:9b was still sitting 84% on the GPU
# afterwards. OLLAMA_LLM_LIBRARY=cpu is Ollama-specific, so ComfyUI/Wan and other CUDA tools keep the GPU. To give the
# GPU back, remove this line AND the persisted user variable of the same name, then restart Ollama.
$env:OLLAMA_LLM_LIBRARY = "cpu"
# Same class of problem as OLLAMA_MODELS above, found 2026-09-24. The KDP
# publisher resolves its browser profile from Path.home(), which the HOME
# rewrite above points at E:. So the owner signed in to the profile under his
# real Windows profile while the worker kept opening an empty one on E:, was
# redirected to Amazon's sign-in page, and reported "needs its one-time login"
# after the login had already been done. Pin it to the profile that actually
# holds the session instead of letting it follow HOME.
if (-not $env:LAO_KDP_BROWSER_PROFILE) {
    $env:LAO_KDP_BROWSER_PROFILE = Join-Path $env:ONE_OWNER_PROFILE 'Documents\LAO\browser-profiles\kdp-publisher'
}
# A print edition cannot be published without an ISBN, and the Chairman's own
# are 2-4 weeks away from India's national agency. Until they arrive, take
# Amazon's free one so the pipeline keeps scaling - but understand the price:
# a KDP ISBN binds that edition to Amazon for good and cannot be moved to
# another printer. The publisher always prefers an owned ISBN from the company
# register when one is on the shelf, so this setting stops mattering by itself
# the day the first batch lands.
if (-not $env:ONE_KDP_ASSIGN_FREE_ISBN) { $env:ONE_KDP_ASSIGN_FREE_ISBN = 'true' }

# local_llm.py defaults to 8 threads. This machine's i5-13600KF reports 20, and
# llama-server logs "n_threads = 8 ... / 20" on every load, so more than half
# the CPU sat idle during research. Measured on 2026-10-27 with qwen3.5:9b at
# num_ctx 16384, num_gpu 0, two runs each: 9.30 tok/s at 8 threads, 10.01 at
# 14 - only +7.6%, because a 9B model on CPU is bound by memory bandwidth, not
# by compute. Worth taking, but it is not the reason research takes minutes.
# Prefer desktop responsiveness: the benchmark above gained only 7.6% from
# six extra threads. Keep those cores available to interactive applications.
if (-not $env:ONE_LLM_THREADS) { $env:ONE_LLM_THREADS = '8' }
if (-not $env:PADDLE_PDX_CACHE_HOME) { $env:PADDLE_PDX_CACHE_HOME = Join-Path $modelCacheRoot "paddlex" }
if (-not $env:HF_HOME) { $env:HF_HOME = Join-Path $modelCacheRoot "huggingface" }
if (-not $env:TORCH_HOME) { $env:TORCH_HOME = Join-Path $modelCacheRoot "torch" }
if (-not $env:XDG_CACHE_HOME) { $env:XDG_CACHE_HOME = Join-Path $modelCacheRoot "xdg" }

$envFile = Join-Path $oneRoot "one.env"
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^\s*([^#][^=]+?)\s*=\s*(.*)\s*$') {
            [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim(), "Process")
        }
    }
}
# This is infrastructure policy, not a user-overridable provider setting.
# Re-assert it after one.env so stale configuration cannot redirect ONE or
# Sanjeevani to the Windows profile's default C: inventory.
$env:OLLAMA_MODELS = Join-Path $runtimeHome ".ollama\models"
if (-not $env:SANJEEVANI_RESEARCH_LIBRARY) {
    $env:SANJEEVANI_RESEARCH_LIBRARY = Join-Path $oneRoot "sanjeevani\research_library.py"
}
if (-not $env:SANJEEVANI_DATA_DIR) {
    $env:SANJEEVANI_DATA_DIR = Join-Path $oneRoot "data\sanjeevani"
}
if (-not $env:SANJEEVANI_SEARXNG_URL) {
    # 59011 landed inside a Windows/Hyper-V dynamic TCP port-exclusion range
    # at some point after this was first picked (confirmed 2026-09-26 via
    # `netsh interface ipv4 show excludedportrange protocol=tcp`), so Docker
    # refused to bind it. Moved to 38500, below Windows' dynamic port range (49152+) where Hyper-V/WSL reserve blocks that rotate on every restart; 59010, 59011, 59500 and 59501 each fell into one.
    $env:SANJEEVANI_SEARXNG_URL = "http://127.0.0.1:38500"
}

# Sanjeevani is ONE's local research/continuity service, not an operator-opened
# desktop window. Start its secured search stack and localhost API with ONE,
# idempotently, so every floor gets the same live research plane after login.
$sanjeevaniRoot = Split-Path -Parent $env:SANJEEVANI_RESEARCH_LIBRARY
$sanjeevaniServer = Join-Path $sanjeevaniRoot "server.py"
$sanjeevaniCompose = Join-Path $sanjeevaniRoot "research_stack\compose.yaml"
if (Test-Path $sanjeevaniCompose) {
    try {
        $searxListener = Get-NetTCPConnection -LocalPort 38500 -State Listen -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $searxListener -and (Get-Command docker -ErrorAction SilentlyContinue)) {
            & docker compose -f $sanjeevaniCompose up -d | Out-Null
        }
    } catch {
        Write-Host "Sanjeevani search stack degraded: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}
if (Test-Path $sanjeevaniServer) {
    try {
        $sanjeevaniRunning = $false
        # 59010 landed inside the same Windows/Hyper-V dynamic TCP port-
        # exclusion range as SearXNG's old 59011 (confirmed 2026-09-26 via
        # `netsh interface ipv4 show excludedportrange protocol=tcp`) -
        # Sanjeevani's own server.py started failing to bind with the same
        # "forbidden by its access permissions" error on a fresh restart.
        $foundSanjeevaniPid = Test-ProcessAlreadyRunning -CommandLineMatch "*sanjeevani*server.py*" -ListenPort 38501
        if ($foundSanjeevaniPid -gt 0) {
            $sanjeevaniRunning = $true
            Set-Content -Path $sanjeevaniPidFile -Value $foundSanjeevaniPid
        } elseif (Test-Path $sanjeevaniPidFile) {
            Remove-Item $sanjeevaniPidFile -Force -ErrorAction SilentlyContinue
        }
        if (-not $sanjeevaniRunning) {
            $sanjeevaniProcess = Start-Process -FilePath $pythonExe `
                -ArgumentList @($sanjeevaniServer, "--host", "127.0.0.1", "--port", "38501", "--no-browser") `
                -WorkingDirectory $sanjeevaniRoot `
                -RedirectStandardOutput (Save-LogHistory $sanjeevaniLogFile) `
                -RedirectStandardError (Save-LogHistory $sanjeevaniErrorLogFile) `
                -WindowStyle Hidden `
                -PassThru
            Set-Content -Path $sanjeevaniPidFile -Value $sanjeevaniProcess.Id
        }
    } catch {
        Write-Host "Sanjeevani API startup degraded: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

$oneEngine = if ($env:ONE_ENGINE) { $env:ONE_ENGINE } else { "ollama" }
$oneModel = if ($env:ONE_ROUTER_MODEL) { $env:ONE_ROUTER_MODEL } else { "qwen3.5:2b" }
$oneAgent = if ($env:ONE_AGENT) { $env:ONE_AGENT } else { "react" }

# Backing up to GitHub is housekeeping. ONE coming online is the product, and
# it must never wait on a backup -- confirmed the hard way on 2026-08-29: these
# two ran synchronously right here, before the server start below, and the
# private one was mirroring plus git-adding 12 GB of runtime_home (13 GB of it
# Ollama model blobs) on every single boot. start-one.ps1 looked hung; it was
# actually still copying. Two PowerShell processes sat there for half an hour
# without ONE ever listening on 8000.
#
# try/catch was never protection here either: it catches a terminating error,
# not a call that simply takes forever. So these now run detached, with their
# output kept, and startup carries on regardless. A sync that fails or drags is
# now a stale backup -- visible in its own log -- instead of an offline ONE.
# Set ONE_SYNC_ON_START=false to skip them entirely.
if (($env:ONE_SYNC_ON_START -ne "false")) {
    $privateSyncPause = Join-Path $oneRoot ".one-private-sync-paused"
    foreach ($syncPair in @(
        @{ Script = "sync-one-github.ps1";  Log = "one-sync-github.log" },
        @{ Script = "sync-one-private.ps1"; Log = "one-sync-private.log" }
    )) {
        if ($syncPair.Script -eq "sync-one-private.ps1" -and
                (Test-Path -LiteralPath $privateSyncPause)) {
            continue
        }
        $syncScript = Join-Path $oneRoot $syncPair.Script
        if (-not (Test-Path $syncScript)) { continue }
        try {
            Start-Process -FilePath "powershell.exe" `
                -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $syncScript) `
                -WorkingDirectory $oneRoot `
                -RedirectStandardOutput (Save-LogHistory (Join-Path $oneRoot $syncPair.Log)) `
                -RedirectStandardError (Save-LogHistory (Join-Path $oneRoot ($syncPair.Log -replace '\.log$', '-error.log'))) `
                -WindowStyle Hidden | Out-Null
        } catch {
            Write-Host "ONE $($syncPair.Script) could not be launched: $($_.Exception.Message)" -ForegroundColor DarkYellow
        }
    }
}

if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 2
}

# Background inference should yield to the interactive desktop. Reapply on
# health checks as well as boot, without interrupting any active generation.
Get-Process ollama,llama-server -ErrorAction SilentlyContinue | ForEach-Object {
    try {
        $_.PriorityClass = 'BelowNormal'
        if ($_.ProcessName -eq 'llama-server') {
            # Bound existing runners too: their thread count cannot change
            # until the next model load, and callers can request more threads.
            $inferenceCores = [Math]::Min(8, [Environment]::ProcessorCount)
            $_.ProcessorAffinity = [IntPtr]((1L -shl $inferenceCores) - 1)
        }
    } catch {
        Write-Verbose "Could not lower inference priority for PID $($_.Id)"
    }
}

# Guard the canonical E: model inventory on every ONE boot. A missing model is
# reported durably; startup never switches to a hidden C: inventory and never
# launches an unapproved multi-gigabyte repair download.
$modelInventoryGuard = Join-Path $oneRoot "sanjeevani\verify_model_inventory.py"
if (Test-Path $modelInventoryGuard) {
    & $pythonExe $modelInventoryGuard
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Sanjeevani model inventory needs attention; see data\sanjeevani\model-inventory-status.json" -ForegroundColor DarkYellow
    }
}

if (($env:ONE_FLUX_AUTOSTART -eq "true") -or ($env:ONE_IMAGE_PROVIDER -eq "flux")) {
    $fluxStart = Join-Path $oneRoot "start-flux.ps1"
    if (Test-Path $fluxStart) {
        try {
            powershell.exe -NoProfile -ExecutionPolicy Bypass -File $fluxStart
        } catch {
            Write-Host "ONE FLUX startup skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
        }
    } else {
        try {
            $fluxPidFile = Join-Path $oneRoot "one-flux.pid"
            $fluxRunning = $false
            $foundFluxPid = Test-ProcessAlreadyRunning -CommandLineMatch "*one_flux_server*" -ListenPort 8188
            if ($foundFluxPid -gt 0) {
                $fluxRunning = $true
                Set-Content -Path $fluxPidFile -Value $foundFluxPid
            } elseif (Test-Path $fluxPidFile) {
                Remove-Item $fluxPidFile -Force -ErrorAction SilentlyContinue
            }
            if (-not $fluxRunning) {
                $flux = Start-Process -FilePath $pythonExe `
                    -ArgumentList @("-m", "uvicorn", "scripts.one_flux_server:app", "--host", "127.0.0.1", "--port", "8188") `
                    -WorkingDirectory $sourceRoot `
                    -RedirectStandardOutput (Save-LogHistory (Join-Path $oneRoot "one-flux.log")) `
                    -RedirectStandardError (Save-LogHistory (Join-Path $oneRoot "one-flux-error.log")) `
                    -WindowStyle Hidden `
                    -PassThru
                Set-Content -Path $fluxPidFile -Value $flux.Id
            }
        } catch {
            Write-Host "ONE FLUX fallback startup skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
        }
    }
}

# Identity is the ONLY authority for "is this already running". A saved pid
# on its own proves nothing: Windows recycles pids, and on 2026-08-29 the
# company building's .pid file held 1408, which the OS had since handed to
# `wininit`. Get-Process -Id 1408 succeeded, so the old code concluded the
# building was up and skipped starting it -- on every single boot. The .pid
# file is now only ever WRITTEN from what we actually found, never trusted.
$running = $false
$foundPid = Test-ProcessAlreadyRunning -CommandLineMatch "*openjarvis.cli*serve*" -ListenPort 8000
if ($foundPid -gt 0) {
    $running = $true
    Set-Content -Path $pidFile -Value $foundPid
} elseif (Test-Path $pidFile) {
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue   # stale
}

if (-not $running) {
    $process = Start-Process -FilePath $pythonExe `
        -ArgumentList @("-m", "openjarvis.cli", "serve", "--host", "127.0.0.1", "--port", "8000", "--engine", $oneEngine, "--model", $oneModel, "--agent", $oneAgent) `
        -WorkingDirectory $sourceRoot `
        -RedirectStandardOutput (Save-LogHistory $logFile) `
        -RedirectStandardError (Save-LogHistory $errorLogFile) `
        -WindowStyle Hidden `
        -PassThru
    Set-Content -Path $pidFile -Value $process.Id
}

$workerRunning = $false
$foundWorkerPid = Test-ProcessAlreadyRunning -CommandLineMatch "*one_agent_worker.py*"
if ($foundWorkerPid -gt 0) {
    # The API server and queue worker import the same runtime.py into separate
    # processes. A server restart used to expose the new roster while an old
    # worker kept executing the previous routing graph (observed live:
    # HERMES bypassed BIBLOS and went straight to SCRIBE). If routing source
    # changed after the worker started, replace every matching wrapper/child
    # process before accepting it as healthy.
    $agentSourceRoot = Join-Path $sourceRoot "src\openjarvis\one_agents"
    # The queue worker imports the whole agent runtime package, not only
    # runtime.py. Watching one file left committed self-heal, reconciliation,
    # and adapter repairs stale in memory indefinitely. Watch every Python
    # source owned by the agent runtime plus the company trigger registry.
    # Reload still uses the no-active-jobs/no-imminent-trigger gate below.
    $companyTriggerSource = Join-Path $oneRoot "one-company\floors\_work\triggers.py"
    $workerBootstrap = Join-Path $sourceRoot "scripts\one_agent_worker.py"
    $workerProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$foundWorkerPid" -ErrorAction SilentlyContinue
    $reloadSources = @(
        if (Test-Path -LiteralPath $agentSourceRoot) {
            Get-ChildItem -LiteralPath $agentSourceRoot -Filter "*.py" -File -Recurse |
                Select-Object -ExpandProperty FullName
        }
        if (Test-Path -LiteralPath $companyTriggerSource) { $companyTriggerSource }
        $kairosSource = Join-Path $oneRoot "one-company/floors/floor_04_media/lib/kairos_agent.py"
        if (Test-Path -LiteralPath $kairosSource) { $kairosSource }
        if (Test-Path -LiteralPath $workerBootstrap) { $workerBootstrap }
    )
    $runtimeChanged = $workerProcess -and [bool]($reloadSources | Where-Object {
        (Get-Item $_).LastWriteTime -gt $workerProcess.CreationDate
    } | Select-Object -First 1)
    if ($runtimeChanged) {
        # This used to Stop-Process -Force unconditionally the moment
        # runtime.py looked newer than the running worker - fine when a human
        # ran this by hand right after a deploy, but this script is now also
        # fired every 5 minutes by the ONE-AutoRestart scheduled task, so an
        # unconditional kill here would hard-abort whatever job happens to be
        # mid-run at that moment (confirmed live 2026-09-13: a 3-4 minute-old
        # IRIS job was left orphaned by exactly this). Check the queue first -
        # if a job is actively running, leave the stale code in place for one
        # more cycle rather than cut it off; the next tick five minutes later
        # picks up the swap once the job has cleared.
        $agentQueueDb = Join-Path $dataRoot "agent_queue.db"
        $companyTriggerDb = Join-Path $dataRoot "company_triggers.db"
        $jobRunningChecker = Join-Path $sourceRoot "scripts\check_worker_jobs_running.py"
        $jobRunning = $false
        if ((Test-Path $agentQueueDb) -and (Test-Path $jobRunningChecker)) {
            # The second check below closes the enqueue race. A ten-minute
            # future-trigger horizon can otherwise keep a busy installation
            # permanently stale even when it has a real idle deployment gap.
            & $pythonExe $jobRunningChecker $agentQueueDb $companyTriggerDb 0
            $jobRunning = ($LASTEXITCODE -eq 1)
            if (-not $jobRunning) {
                Start-Sleep -Seconds 5
                & $pythonExe $jobRunningChecker $agentQueueDb $companyTriggerDb 0
                $jobRunning = ($LASTEXITCODE -eq 1)
            }
        }
        if ($jobRunning) {
            $workerRunning = $true
            Set-Content -Path $workerPidFile -Value $foundWorkerPid
        } else {
            Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
                Where-Object { $_.CommandLine -and $_.CommandLine -like "*one_agent_worker.py*" } |
                ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
            Start-Sleep -Milliseconds 400
            $foundWorkerPid = 0
        }
    } else {
        $workerRunning = $true
        Set-Content -Path $workerPidFile -Value $foundWorkerPid
    }
} elseif (Test-Path $workerPidFile) {
    Remove-Item $workerPidFile -Force -ErrorAction SilentlyContinue
}
if (-not $workerRunning) {
    $worker = Start-Process -FilePath $pythonExe `
        -ArgumentList @((Join-Path $sourceRoot "scripts\one_agent_worker.py")) `
        -WorkingDirectory $sourceRoot `
        -RedirectStandardOutput (Save-LogHistory $workerLogFile) `
        -RedirectStandardError (Save-LogHistory $workerErrorLogFile) `
        -WindowStyle Hidden `
        -PassThru
    Set-Content -Path $workerPidFile -Value $worker.Id
}

# Company building (Monitor 3). Lives inside ONE's own folder and is optional —
# a checkout without it still starts ONE normally. Path is relative so no
# machine-specific location ends up in the published repo.
$companyRoot = Join-Path $oneRoot "one-company"
$companyServer = Join-Path $companyRoot "server.py"
if (Test-Path $companyServer) {
    try {
        # This is the block the recycled-pid bug actually broke: see the note
        # above the ONE server check.
        $companyRunning = $false
        $foundCompanyPid = Test-ProcessAlreadyRunning -CommandLineMatch "*one-company*server.py*" -ListenPort 8200
        if ($foundCompanyPid -gt 0) {
            $companyRunning = $true
            Set-Content -Path $companyPidFile -Value $foundCompanyPid
        } elseif (Test-Path $companyPidFile) {
            Remove-Item $companyPidFile -Force -ErrorAction SilentlyContinue
        }
        if (-not $companyRunning) {
            $company = Start-Process -FilePath $pythonExe `
                -ArgumentList @($companyServer, "8200") `
                -WorkingDirectory $companyRoot `
                -RedirectStandardOutput (Save-LogHistory (Join-Path $oneRoot "one-company.log")) `
                -RedirectStandardError (Save-LogHistory (Join-Path $oneRoot "one-company-error.log")) `
                -WindowStyle Hidden `
                -PassThru
            Set-Content -Path $companyPidFile -Value $company.Id
        }
    } catch {
        Write-Host "ONE company building skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

# ONE UNIVERSE: the screen of every real post of floors 4, 12 and 13 (owner's order, 2026-12-25). The gate asks it to
# open when a post is ready. Posting never depends on it. It is replaced when its own files or the gate are newer.
$universeServer = Join-Path $oneRoot "one-universe-pilot\tools\serve.py"
if (Test-Path $universeServer) {
    try {
        $foundUniversePid = Test-ProcessAlreadyRunning -CommandLineMatch "*one-universe-pilot*serve.py*" -ListenPort 8420
        if ($foundUniversePid -gt 0) {
            $universeProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$foundUniversePid" -ErrorAction SilentlyContinue
            $universeSources = @(Get-ChildItem -LiteralPath (Split-Path -Parent $universeServer) -Filter "*.py" -File) + @(Get-Item (Join-Path $sourceRoot "src\openjarvis\one_agents\universe.py"))
            # never in the middle of a post: its last step is less than three minutes old
            $universeEvents = Get-Item (Join-Path $dataRoot "one-universe\events.jsonl") -ErrorAction SilentlyContinue
            $universeBusy = $universeEvents -and $universeEvents.LastWriteTime -gt (Get-Date).AddMinutes(-3)
            if (-not $universeBusy -and $universeProcess -and $universeProcess.CommandLine -like "*serve.py*" -and ($universeSources | Where-Object { $_.LastWriteTime -gt $universeProcess.CreationDate })) {
                Stop-Process -Id $foundUniversePid -Force -ErrorAction SilentlyContinue
                Start-Sleep -Milliseconds 400
                $foundUniversePid = 0
            }
        }
        if ($foundUniversePid -eq 0) {
            Start-Process -FilePath $pythonExe `
                -ArgumentList @("-W", "ignore", $universeServer, "8420") `
                -WorkingDirectory $oneRoot `
                -RedirectStandardOutput (Save-LogHistory (Join-Path $oneRoot "one-universe.log")) `
                -RedirectStandardError (Save-LogHistory (Join-Path $oneRoot "one-universe-error.log")) `
                -WindowStyle Hidden | Out-Null
        }
    } catch {
        Write-Host "ONE UNIVERSE skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

# Floor 4's outbox (owner's order, 2026-12-26): a post that stopped half way goes on from its saved step. Only one runs at a time.
try {
    Start-Process -FilePath $pythonExe `
        -ArgumentList @("-W", "ignore", "-m", "openjarvis.one_agents.outbox", "--keep") `
        -WorkingDirectory $sourceRoot `
        -RedirectStandardOutput (Join-Path $oneRoot "one-outbox.log") `
        -RedirectStandardError (Join-Path $oneRoot "one-outbox-error.log") `
        -WindowStyle Hidden | Out-Null
} catch {
    Write-Host "Outbox skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
}

# The governed dispatch pipeline's own worker (floors/_work/worker.py) - a
# completely different process from one_agent_worker.py above, which only
# drains ONE's runtime-plane queue. Without this running continuously, a job
# dispatch.grant()/refuse() resumes (an OLYMPUS decision made from the
# building's own panel, or any fresh dispatch) just sits there: nothing
# picks it up until someone manually runs `python worker.py run`, which
# meant every approval needed a person - or a Claude session - to
# separately remember to advance it. `run --watch` drains every 5s forever,
# so an approval's next hop, and any other queued work, runs on its own.
$floorsWorkerScript = Join-Path $companyRoot "floors\_work\worker.py"
if (Test-Path $floorsWorkerScript) {
    try {
        $floorsWorkerRunning = $false
        $foundFloorsWorkerPid = Test-ProcessAlreadyRunning -CommandLineMatch "*floors*_work*worker.py*run*--watch*"
        if ($foundFloorsWorkerPid -gt 0) {
            $floorsWorkerRunning = $true
            Set-Content -Path $floorsWorkerPidFile -Value $foundFloorsWorkerPid
        } elseif (Test-Path $floorsWorkerPidFile) {
            Remove-Item $floorsWorkerPidFile -Force -ErrorAction SilentlyContinue
        }
        if (-not $floorsWorkerRunning) {
            $floorsWorker = Start-Process -FilePath $pythonExe `
                -ArgumentList @($floorsWorkerScript, "run", "--watch") `
                -WorkingDirectory (Join-Path $companyRoot "floors\_work") `
                -RedirectStandardOutput (Save-LogHistory $floorsWorkerLogFile) `
                -RedirectStandardError (Save-LogHistory $floorsWorkerErrorLogFile) `
                -WindowStyle Hidden `
                -PassThru
            Set-Content -Path $floorsWorkerPidFile -Value $floorsWorker.Id
        }
    } catch {
        Write-Host "Floors-tree worker skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
        try {
            Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/speech/warmup" -Method Post -TimeoutSec 2 | Out-Null
        } catch {
            Write-Host "ONE speech warmup will complete on first use." -ForegroundColor DarkYellow
        }
        Write-Host "ONE is online at http://127.0.0.1:8000" -ForegroundColor Cyan
        try {
            Invoke-RestMethod -Uri "http://127.0.0.1:38501/api/health" -TimeoutSec 2 | Out-Null
            Write-Host "Sanjeevani is online at http://127.0.0.1:38501" -ForegroundColor Green
        } catch {
            Write-Host "Sanjeevani API is degraded; ONE remains available." -ForegroundColor DarkYellow
        }
        if (Test-Path $companyServer) {
            Write-Host "Company building at http://127.0.0.1:8200" -ForegroundColor Cyan
        }
        exit 0
    } catch {
        Start-Sleep -Seconds 1
    }
}

throw "ONE did not become healthy. Check $logFile"

