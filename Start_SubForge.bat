@echo off
setlocal EnableExtensions
set "BAT_PATH=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $p=$env:BAT_PATH; $lines=Get-Content -LiteralPath $p; $marker='### POWERSHELL_ENGINE_BELOW ###'; $i=[Array]::IndexOf($lines,$marker); if($i -lt 0){throw 'PowerShell engine marker not found'}; $code=($lines[($i+1)..($lines.Count-1)] -join [Environment]::NewLine); Invoke-Expression $code"
set "EXITCODE=%ERRORLEVEL%"
echo.
echo Finished with code %EXITCODE%.
pause
exit /b %EXITCODE%
### POWERSHELL_ENGINE_BELOW ###

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $env:BAT_PATH
$ToSubDir = Join-Path $Root "To Sub"
$VideoDir = Join-Path $Root "Video"
$SrtDir = Join-Path $Root "Subtitles srt"
$SubbedDir = Join-Path $Root "Subbed"
$RuntimeDir = Join-Path $Root ".subforge"
$VenvDir = Join-Path $RuntimeDir ".venv"
$Engine = Join-Path $Root "subforge_engine.py"
$Requirements = Join-Path $Root "requirements.txt"
$SupportedExtensions = @(".mp4", ".mkv", ".mov", ".avi", ".m4v", ".webm", ".ts", ".flv")

New-Item -ItemType Directory -Force -Path $ToSubDir, $VideoDir, $SrtDir, $SubbedDir, $RuntimeDir | Out-Null
try { (Get-Item -LiteralPath $RuntimeDir).Attributes = (Get-Item -LiteralPath $RuntimeDir).Attributes -bor [IO.FileAttributes]::Hidden } catch {}

$script:_M35_Brand = @(77,97,120,105,109,101,51,53)
$script:_M35_Creator = @(77,97,120,105,109,101)
$script:_M35_Sig = "02FDF94DCD96E6E262B74FE23AC22F6035792CEA7653397A8ABB966C090BE1C6"

function Convert-M35Codes([int[]]$Codes) {
    return (-join ($Codes | ForEach-Object { [char]$_ }))
}

function Get-M35Brand {
    return (Convert-M35Codes $script:_M35_Brand)
}

function Get-M35Creator {
    return (Convert-M35Codes $script:_M35_Creator)
}

function Get-M35Digest([string]$Text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return (($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Text)) | ForEach-Object { $_.ToString("x2") }) -join "").ToUpperInvariant()
    } finally {
        $sha.Dispose()
    }
}

function Assert-M35Mark {
    $brand = Get-M35Brand
    $creator = Get-M35Creator
    $digest = Get-M35Digest "$brand|$creator|SubForge|AI Subtitle Pipeline"
    if ($digest -ne $script:_M35_Sig) { throw "SubForge protection mark failed." }

    $batText = Get-Content -LiteralPath $env:BAT_PATH -Raw
    if ($batText -notmatch "Assert-M35Mark" -or $batText -notmatch "_M35_Sig") {
        throw "SubForge launcher protection mark is missing."
    }
    if (Test-Path -LiteralPath $Engine) {
        $engineText = Get-Content -LiteralPath $Engine -Raw
        if ($engineText -notmatch "_m35_guard" -or $engineText -notmatch "_M35_SIG") {
            throw "SubForge engine protection mark is missing."
        }
    }
}

function Write-Brand {
    Assert-M35Mark
    Clear-Host
    Write-Host "============================================================"
    Write-Host "  _____       _     ______                    "
    Write-Host " / ____|     | |   |  ____|                   "
    Write-Host "| (___  _   _| |__ | |__ ___  _ __ __ _  ___ "
    Write-Host " \___ \| | | | '_ \|  __/ _ \| '__/ _` |/ _ \"
    Write-Host " ____) | |_| | |_) | | | (_) | | | (_| |  __/"
    Write-Host "|_____/ \__,_|_.__/|_|  \___/|_|  \__, |\___|"
    Write-Host "                                   __/ |     "
    Write-Host "                                  |___/      "
    Write-Host ""
    Write-Host " SubForge - AI Subtitle Pipeline"
    Write-Host (" Brand: " + (Get-M35Brand))
    Write-Host (" Creator: " + (Get-M35Creator))
    Write-Host "============================================================"
    Write-Host "To Sub:        $ToSubDir"
    Write-Host "Video:         $VideoDir"
    Write-Host "Subtitles srt: $SrtDir"
    Write-Host "Subbed:        $SubbedDir"
    Write-Host ""
}

function Format-Seconds([double]$Seconds) {
    if ($Seconds -lt 0 -or [double]::IsNaN($Seconds) -or [double]::IsInfinity($Seconds)) { $Seconds = 0 }
    $ts = [TimeSpan]::FromSeconds($Seconds)
    return "{0:00}:{1:00}:{2:00}" -f [int][Math]::Floor($ts.TotalHours), $ts.Minutes, $ts.Seconds
}

function Get-VideoDuration([string]$VideoPath, [string]$FFProbePath) {
    $out = & $FFProbePath -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 $VideoPath 2>$null
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($out)) { return 0.0 }
    $first = ($out | Select-Object -First 1)
    $duration = 0.0
    if ([double]::TryParse($first, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$duration)) { return $duration }
    return 0.0
}

function Get-ModeFactor([string]$Mode) {
    switch ($Mode) {
        "eco" { return 0.35 }
        "quality" { return 1.80 }
        default { return 0.85 }
    }
}

function Test-ExistingSrt([string]$VideoPath) {
    $stem = [IO.Path]::GetFileNameWithoutExtension($VideoPath)
    $direct = Join-Path $SrtDir "$stem.srt"
    $near = Join-Path (Split-Path -Parent $VideoPath) "$stem.srt"
    foreach ($candidate in @($direct, $near)) {
        if (Test-Path -LiteralPath $candidate) {
            $text = Get-Content -LiteralPath $candidate -Raw -ErrorAction SilentlyContinue
            if ($text -match "-->") { return $true }
        }
    }
    return $false
}

function Test-EmbeddedSubtitle([string]$VideoPath, [string]$FFProbePath) {
    $out = & $FFProbePath -v error -select_streams s -show_entries stream=index -of csv=p=0 $VideoPath 2>$null
    return ($LASTEXITCODE -eq 0 -and ![string]::IsNullOrWhiteSpace(($out | Select-Object -First 1)))
}

function Test-FastPathSubtitle([string]$VideoPath, [string]$FFProbePath) {
    if (Test-ExistingSrt $VideoPath) { return "local SRT" }
    if (Test-EmbeddedSubtitle $VideoPath $FFProbePath) { return "embedded subtitle track" }
    return ""
}

function Show-JobEstimate([object[]]$Videos, [string]$Mode, [string]$TargetLang, [string]$FFProbePath) {
    Write-Host ""
    Write-Host "============================================================"
    Write-Host "ETA before launch"
    Write-Host "============================================================"
    $total = 0.0
    foreach ($video in $Videos) {
        $duration = Get-VideoDuration $video.FullName $FFProbePath
        $fastPath = Test-FastPathSubtitle $video.FullName $FFProbePath
        $copyEmbed = [Math]::Min(240.0, [Math]::Max(12.0, $duration * 0.06))
        $lookup = 25.0
        $ai = [Math]::Max(30.0, $duration * (Get-ModeFactor $Mode))
        $translate = if ($TargetLang.ToLowerInvariant() -eq "en") { 0.0 } else { [Math]::Max(20.0, $duration * 0.05) }
        $estimate = if (![string]::IsNullOrWhiteSpace($fastPath)) { $copyEmbed } else { $lookup + $ai + $translate + $copyEmbed }
        $total += $estimate
        $reason = if (![string]::IsNullOrWhiteSpace($fastPath)) { "$fastPath found, fast embed" } else { "subtitle lookup + AI fallback if needed" }
        Write-Host ("  {0}" -f $video.Name)
        Write-Host ("    Duration: {0} | Estimate: {1} | {2}" -f (Format-Seconds $duration), (Format-Seconds $estimate), $reason)
    }
    Write-Host "------------------------------------------------------------"
    Write-Host ("Total estimated time: {0}" -f (Format-Seconds $total)) -ForegroundColor Green
    Write-Host "Stages: copy video -> find subtitles -> AI if needed -> embed -> validate"
    Write-Host "============================================================"
    Write-Host ""
}

function Find-Tool([string]$Name, [string[]]$Candidates) {
    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "$Name was not found. Put FFmpeg in PATH or reuse the tools from Video-Enhancer."
}

function Test-PythonSpec([string]$Exe, [string[]]$Args) {
    try {
        $out = & $Exe @Args -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($out)) { return $null }
        return [pscustomobject]@{ Exe=$Exe; Args=$Args; Version=($out | Select-Object -First 1).Trim() }
    } catch {
        return $null
    }
}

function Find-Python {
    $candidates = @()
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($v in @("3.12", "3.11", "3.10", "3.9", "3.13", "3")) {
            $candidates += [pscustomobject]@{ Exe=$py.Source; Args=@("-$v") }
        }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) { $candidates += [pscustomobject]@{ Exe=$python.Source; Args=@() } }

    foreach ($candidate in $candidates) {
        $spec = Test-PythonSpec $candidate.Exe $candidate.Args
        if ($spec) { return $spec }
    }
    throw "Python 3.9+ was not found. Install Python 3.11 or 3.12, then rerun this BAT."
}

function Invoke-Python([string]$PythonExe, [string[]]$Arguments) {
    $oldPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $PythonExe @Arguments
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $oldPreference
    }
    if ($code -ne 0) { throw "Python command failed with exit code $code." }
}

function Ensure-PythonRuntime([bool]$InstallFullDependencies) {
    $venvPython = Join-Path $VenvDir "Scripts\python.exe"
    if (!(Test-Path -LiteralPath $venvPython)) {
        Write-Host "Creating isolated Python runtime..."
        $spec = Find-Python
        Write-Host "Using Python $($spec.Version)"
        & $spec.Exe @($spec.Args + @("-m", "venv", $VenvDir))
        if ($LASTEXITCODE -ne 0) { throw "Could not create Python virtual environment." }
    }

    if (!$InstallFullDependencies) {
        Write-Host "Fast path detected. Skipping heavy AI dependency check."
        return $venvPython
    }

    Write-Host "Checking AI subtitle dependencies..."
    $oldPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $venvPython -c "import faster_whisper, deep_translator, subliminal, yt_dlp" *> $null
        $depsCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $oldPreference
    }
    if ($depsCode -ne 0) {
        Write-Host "Installing Faster-Whisper and translation tools. First run can take a few minutes..."
        try {
            Invoke-Python $venvPython @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel")
            Invoke-Python $venvPython @("-m", "pip", "install", "-r", $Requirements)
        } catch {
            Write-Host ""
            Write-Host "Dependency install failed." -ForegroundColor Red
            Write-Host "Best fix: install Python 3.11 or 3.12, delete .subforge\\.venv, then rerun this BAT."
            throw
        }
    }
    return $venvPython
}

function Read-VideoSelection([object[]]$Videos) {
    Write-Host "Found $($Videos.Count) video(s):"
    for ($i = 0; $i -lt $Videos.Count; $i++) {
        $mb = [Math]::Round($Videos[$i].Length / 1MB, 1)
        Write-Host ("  {0}. {1} ({2} MB)" -f ($i + 1), $Videos[$i].Name, $mb)
    }
    if ($Videos.Count -gt 1) { Write-Host "  A. Process all videos" }
    Write-Host ""
    while ($true) {
        $choice = Read-Host "Choose video number"
        if ($Videos.Count -gt 1 -and $choice.Trim().ToLowerInvariant() -eq "a") { return $Videos }
        $n = 0
        if ([int]::TryParse($choice, [ref]$n) -and $n -ge 1 -and $n -le $Videos.Count) {
            return @($Videos[$n - 1])
        }
        Write-Host "Please choose a valid number" -ForegroundColor Yellow
    }
}

function Read-TargetLanguage {
    Write-Host ""
    Write-Host "Subtitle language quick menu:"
    Write-Host "  1. en     English"
    Write-Host "  2. fr     French"
    Write-Host "  3. es     Spanish"
    Write-Host "  4. zh     Chinese simplified"
    Write-Host "  5. zh-tw  Chinese traditional"
    Write-Host "  6. ja     Japanese"
    Write-Host "  7. ko     Korean"
    Write-Host "  8. ar     Arabic"
    Write-Host "  9. Type another code"
    $raw = (Read-Host "Choose language, default 1").Trim().ToLowerInvariant()
    switch ($raw) {
        "" { return "en" }
        "1" { return "en" }
        "2" { return "fr" }
        "3" { return "es" }
        "4" { return "zh" }
        "5" { return "zh-tw" }
        "6" { return "ja" }
        "7" { return "ko" }
        "8" { return "ar" }
        "9" {
            $custom = (Read-Host "Type language code, examples: de, it, pt-br, ru, hi, vi, th").Trim()
            if ([string]::IsNullOrWhiteSpace($custom)) { return "en" }
            return $custom
        }
        default { return $raw }
    }
}

function Read-Mode {
    Write-Host ""
    Write-Host "Quality mode:"
    Write-Host "  1. Eco       - fastest, coolest PC, lower accuracy"
    Write-Host "  2. Balanced  - recommended"
    Write-Host "  3. Quality   - better subtitles, slower"
    $raw = Read-Host "Choose [1/2/3], default 2"
    switch ($raw.Trim()) {
        "1" { return "eco" }
        "3" { return "quality" }
        default { return "balanced" }
    }
}

try {
    Write-Brand
    if (!(Test-Path -LiteralPath $Engine)) { throw "Missing engine file: $Engine" }

    $ffmpeg = Find-Tool "ffmpeg.exe" @(
        (Join-Path $Root "Tools\ffmpeg\bin\ffmpeg.exe"),
        "C:\Maxime35\Apps\Project\Video-Enhancer\Start\tools\ffmpeg\bin\ffmpeg.exe",
        "C:\Maxime35\Apps\Project\AI enhance\Tools\ffmpeg\bin\ffmpeg.exe"
    )
    $ffprobe = Find-Tool "ffprobe.exe" @(
        (Join-Path $Root "Tools\ffmpeg\bin\ffprobe.exe"),
        "C:\Maxime35\Apps\Project\Video-Enhancer\Start\tools\ffmpeg\bin\ffprobe.exe",
        "C:\Maxime35\Apps\Project\AI enhance\Tools\ffmpeg\bin\ffprobe.exe"
    )
    Write-Host "FFmpeg:  $ffmpeg"
    Write-Host "FFprobe: $ffprobe"
    Write-Host ""

    $videos = @(Get-ChildItem -LiteralPath $ToSubDir -File -ErrorAction SilentlyContinue | Where-Object { $SupportedExtensions -contains $_.Extension.ToLowerInvariant() } | Sort-Object Name)
    if ($videos.Count -eq 0) {
        Write-Host "No videos found. Put one or more videos in:" -ForegroundColor Yellow
        Write-Host "  $ToSubDir"
        exit 0
    }

    $selected = Read-VideoSelection $videos
    Write-Host ""
    Write-Host "Source language: blank = auto-detect. Examples: fr, en, es, de, ar, zh, ja, ko"
    $sourceLang = (Read-Host "Source language").Trim()
    $targetLang = Read-TargetLanguage
    $mode = Read-Mode
    Show-JobEstimate $selected $mode $targetLang $ffprobe

    Write-Host "SubForge is optimized to reuse subtitles first. Heavy AI only starts if nothing good is found."
    $confirm = (Read-Host "Start now? [Y/N], default Y").Trim().ToLowerInvariant()
    if ($confirm -eq "n") { Write-Host "Cancelled."; exit 0 }

    $python = Ensure-PythonRuntime $true

    foreach ($video in $selected) {
        Write-Brand
        Write-Host "Selected: $($video.Name)"
        Write-Host "Target subtitles: $targetLang"
        Write-Host "Mode: $mode"
        Write-Host ""
        $engineArgs = @(
            "-u", $Engine,
            "--root", $Root,
            "--video", $video.FullName,
            "--target", $targetLang,
            "--mode", $mode,
            "--ffmpeg", $ffmpeg,
            "--ffprobe", $ffprobe
        )
        if (![string]::IsNullOrWhiteSpace($sourceLang)) {
            $engineArgs += @("--source", $sourceLang)
        }
        & $python @engineArgs
        if ($LASTEXITCODE -ne 0) { throw "SubForge failed on $($video.Name)." }
    }

    Write-Host ""
    Write-Host "DONE. Check:"
    Write-Host "  $SrtDir"
    Write-Host "  $SubbedDir"
} catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    Write-Host "If the first run failed during package/model download, check internet, then rerun this BAT."
    exit 1
}
