# FREAK Language Uninstaller - Windows
# Usage: freak uninstall
# Without a working freak: irm https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/uninstall.ps1 | iex
# Look first: $env:FREAK_UNINSTALL_DRY_RUN=1. Skip the question: $env:FREAK_UNINSTALL_YES=1.
#
# `freak uninstall` runs a copy of this file built into the binary:
# after editing, run `python3 tools/embed_uninstallers.py`.
#
# The rule for every deletion below: remove only names FREAK itself creates,
# never a directory because of where it is. Anything else that shares a folder
# with FREAK stays, and is listed at the end.
param(
    [switch]$Yes,
    [switch]$DryRun,
    [string]$Root = ""
)

$ErrorActionPreference = "Stop"

function Info($msg) { Write-Host "> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "> $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "> $msg" -ForegroundColor Yellow }
function Err($msg)  { Write-Host "> $msg" -ForegroundColor Red; throw $msg }
function Test-Truthy($value) { return $value -match '^(1|true|yes|on)$' }

function Test-Link($item) {
    return ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
}

# A project inside a folder FREAK owns is still the user's project. Links are
# not followed: removing one never touches what it points at.
function Test-HoldsProject([string]$Path) {
    $pending = [System.Collections.Generic.Stack[string]]::new()
    $pending.Push($Path)
    while ($pending.Count -gt 0) {
        $item = Get-Item -LiteralPath $pending.Pop() -Force
        if (-not $item.PSIsContainer -or (Test-Link $item)) { continue }
        foreach ($child in Get-ChildItem -LiteralPath $item.FullName -Force) {
            if (@("hangar.toml", "hangar.lock", ".git") -contains $child.Name) { return $true }
            if ($child.PSIsContainer) { $pending.Push($child.FullName) }
        }
    }
    return $false
}

# Remove-Item -Recurse in Windows PowerShell 5 can delete through a junction,
# so walk the tree here and drop links as links.
function Remove-Tree([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer) {
        if (-not (Test-Link $item)) {
            foreach ($child in Get-ChildItem -LiteralPath $Path -Force) { Remove-Tree $child.FullName }
        }
        [System.IO.Directory]::Delete($Path, $false)
    } else {
        if ($item.IsReadOnly -and -not (Test-Link $item)) { $item.IsReadOnly = $false }
        [System.IO.File]::Delete($Path)
    }
}

function Remove-IfEmpty([string]$Path) {
    if ((Test-Path -LiteralPath $Path -PathType Container) -and
        @(Get-ChildItem -LiteralPath $Path -Force).Count -eq 0) {
        try { [System.IO.Directory]::Delete($Path, $false) } catch { Warn "Could not remove the empty folder $Path" }
    }
}

$Roots = [System.Collections.Generic.List[string]]::new()
$Delete = [System.Collections.Generic.List[string]]::new()
$Kept = [System.Collections.Generic.List[string]]::new()
$Managers = [System.Collections.Generic.List[object]]::new()
$Failed = $false

function Add-Deletion([string]$Path, [switch]$Own) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    if (-not $Own -and (Test-HoldsProject $Path)) {
        if (-not $Kept.Contains($Path)) { $Kept.Add($Path) }
    } elseif (-not $Delete.Contains($Path)) {
        $Delete.Add($Path)
    }
}

# --- Installs -------------------------------------------------------------

function Add-Root([string]$Candidate) {
    if (-not $Candidate) { return }
    if ($Candidate.StartsWith('\\?\') -and -not $Candidate.StartsWith('\\?\UNC\')) { $Candidate = $Candidate.Substring(4) }
    if (-not (Test-Path -LiteralPath $Candidate -PathType Container)) { return }
    $full = [System.IO.Path]::GetFullPath($Candidate)
    if ($full -eq [System.IO.Path]::GetPathRoot($full)) { return }
    $full = $full.TrimEnd([char[]]@('\', '/'))
    # Scoop and WinGet own these copies; they remove them themselves, below.
    if ($full -match '[\\/]scoop[\\/]apps[\\/]freak[\\/]' -or $full -match '[\\/]WinGet[\\/]Packages[\\/]FREAK\.freak_') { return }
    foreach ($manager in $Managers) {
        if ($full.StartsWith($manager.Folder + '\', [StringComparison]::OrdinalIgnoreCase)) { return }
    }
    if ((Test-Path -LiteralPath (Join-Path $full ".git")) -or
        (Test-Path -LiteralPath (Join-Path $full "freakc")) -or
        (Test-Path -LiteralPath (Join-Path (Join-Path $full "src") "compiler"))) {
        Info "$full is a FREAK source checkout, so it stays."
        return
    }
    $bin = Join-Path $full "bin"
    if (-not (Test-Path -LiteralPath (Join-Path $full "distribution-files.manifest")) -and
        -not (Test-Path -LiteralPath (Join-Path $bin "freak.exe")) -and
        -not (Test-Path -LiteralPath (Join-Path $bin "hangar.exe"))) { return }
    foreach ($known in $Roots) { if ($known -ieq $full) { return } }
    $Roots.Add($full)
}

function Add-Manager([string]$Name, [string]$Folder, [string]$Command, [string[]]$Arguments) {
    if (Test-Path -LiteralPath $Folder -PathType Container) {
        $Managers.Add([pscustomobject]@{ Name = $Name; Folder = $Folder; Command = $Command; Arguments = $Arguments })
    }
}

$scoopHome = if ($env:SCOOP) { $env:SCOOP } elseif ($env:USERPROFILE) { Join-Path $env:USERPROFILE "scoop" } else { "" }
if ($scoopHome) { Add-Manager "Scoop" (Join-Path (Join-Path $scoopHome "apps") "freak") "scoop" @("uninstall", "freak") }
$scoopGlobal = if ($env:SCOOP_GLOBAL) { $env:SCOOP_GLOBAL } elseif ($env:ProgramData) { Join-Path $env:ProgramData "scoop" } else { "" }
if ($scoopGlobal) { Add-Manager "Scoop (all users, needs an administrator terminal)" (Join-Path (Join-Path $scoopGlobal "apps") "freak") "scoop" @("uninstall", "freak", "--global") }
$wingetRoots = @()
if ($env:LOCALAPPDATA) { $wingetRoots += Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages" }
if ($env:ProgramFiles) { $wingetRoots += Join-Path $env:ProgramFiles "WinGet\Packages" }
foreach ($wingetRoot in $wingetRoots) {
    if (-not (Test-Path -LiteralPath $wingetRoot -PathType Container)) { continue }
    foreach ($package in Get-ChildItem -LiteralPath $wingetRoot -Directory -Filter "FREAK.freak_*" -ErrorAction SilentlyContinue) {
        Add-Manager "WinGet" $package.FullName "winget" @("uninstall", "--id", "FREAK.freak", "-e", "--silent", "--accept-source-agreements", "--disable-interactivity")
    }
}

Add-Root $Root
Add-Root $env:FREAK_HOME
if ($env:APPDATA) { Add-Root (Join-Path $env:APPDATA "freak") }
if ($env:USERPROFILE) { Add-Root (Join-Path $env:USERPROFILE ".freak") }

foreach ($folder in $Roots) {
    # The installer and its deferred upgrade helper hold these files open.
    foreach ($lock in @((Join-Path $folder ".freak-install.lock"), (Join-Path (Join-Path $folder "bin") ".freak-upgrade-helper.lock"))) {
        if (-not (Test-Path -LiteralPath $lock -PathType Leaf)) { continue }
        try {
            [System.IO.File]::Open($lock, [System.IO.FileMode]::Open, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None).Dispose()
        } catch {
            Err "A FREAK install or upgrade is running in $folder. Let it finish, then try again."
        }
    }
    foreach ($name in @("freak.exe", "hangar.exe", "freak.exe.next", "hangar.exe.next")) {
        Add-Deletion (Join-Path (Join-Path $folder "bin") $name)
    }
    foreach ($name in @("runtime", "std", "v4", "distribution-files.manifest")) { Add-Deletion (Join-Path $folder $name) }
    Add-Deletion (Join-Path $folder "templates") -Own
    foreach ($place in @($folder, (Join-Path $folder "bin"))) {
        if (Test-Path -LiteralPath $place -PathType Container) {
            foreach ($leftover in Get-ChildItem -LiteralPath $place -Force -Filter ".freak-*") { Add-Deletion $leftover.FullName }
        }
    }
}

# --- Per-user files -------------------------------------------------------

$cacheHome = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "freak" } else { "" }
if ($cacheHome) { Add-Deletion (Join-Path $cacheHome "cache") }

# The same lookup order as hangar itself.
$hangarHome = if ($env:HOME) { $env:HOME } else { $env:USERPROFILE }
$hangarDir = if ($env:HANGAR_CONFIG_DIR) { $env:HANGAR_CONFIG_DIR } elseif ($hangarHome) { Join-Path $hangarHome ".hangar" } else { "" }
$signedIn = $false
if ($hangarDir) {
    $signedIn = Test-Path -LiteralPath (Join-Path $hangarDir "credentials") -PathType Leaf
    Add-Deletion (Join-Path $hangarDir "credentials")
    Add-Deletion (Join-Path $hangarDir "std")
    # Scratch folders an interrupted hangar or std command can leave behind.
    if (Test-Path -LiteralPath $hangarDir -PathType Container) {
        foreach ($leftover in Get-ChildItem -LiteralPath $hangarDir -Force) {
            if ($leftover.Name -match '^\.(auth|publish|outdated|search|add|std)-') { Add-Deletion $leftover.FullName }
        }
    }
}

$skipEnvironment = Test-Truthy $env:FREAK_SKIP_PATH_UPDATE
$ownBins = @($Roots | ForEach-Object { Join-Path $_ "bin" })

function Test-OwnBin([string]$Entry) {
    $plain = [Environment]::ExpandEnvironmentVariables($Entry.Trim().Trim('"')).TrimEnd([char[]]@('\', '/'))
    foreach ($bin in $ownBins) { if ($plain -ieq $bin) { return $true } }
    return $false
}

$pathKind = $null
$pathEntries = @()
$pathChanges = $false
$clangSetting = $null
$homeSetting = $null
if (-not $skipEnvironment) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey("Environment", $false)
    if ($key) {
        try {
            # Unexpanded, so other people's %VARIABLES% in PATH survive.
            $rawPath = $key.GetValue("Path", $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            if ($null -ne $rawPath) {
                $pathKind = $key.GetValueKind("Path")
                $pathEntries = @(([string]$rawPath).Split(';'))
                $pathChanges = @($pathEntries | Where-Object { Test-OwnBin $_ }).Count -gt 0
            }
            $clangSetting = $key.GetValue("FREAK_CLANG", $null)
            $homeValue = $key.GetValue("FREAK_HOME", $null)
            if ($homeValue) {
                foreach ($folder in $Roots) {
                    if (([string]$homeValue).TrimEnd([char[]]@('\', '/')) -ieq $folder) { $homeSetting = $homeValue }
                }
            }
        } finally { $key.Dispose() }
    }
}

# --- The plan -------------------------------------------------------------

function Show-Kept {
    if ($Kept.Count -eq 0) { return }
    Warn "Kept, because there is a project or a Git repository inside:"
    foreach ($path in $Kept) { Warn "  $path" }
}

if ($Delete.Count -eq 0 -and $Managers.Count -eq 0 -and -not $pathChanges -and -not $clangSetting -and -not $homeSetting) {
    Show-Kept
    Ok "Nothing to uninstall: no FREAK found for this user."
    return
}

Info "This removes FREAK from this computer:"
foreach ($path in $Delete) { Write-Host "    $path" }
if ($pathChanges) { Write-Host "    the FREAK entry in your user PATH" }
if ($clangSetting) { Write-Host "    the FREAK_CLANG user variable" }
if ($homeSetting) { Write-Host "    the FREAK_HOME user variable" }
foreach ($manager in $Managers) { Write-Host "    the $($manager.Name) package ($($manager.Command) $($manager.Arguments -join ' '))" }
Show-Kept
Info "Your projects and Clang/LLVM stay."

if ($DryRun -or (Test-Truthy $env:FREAK_UNINSTALL_DRY_RUN)) {
    Ok "Dry run: nothing was removed."
    return
}

if (-not $Yes -and -not (Test-Truthy $env:FREAK_UNINSTALL_YES)) {
    if ([Console]::IsInputRedirected) { Err "No terminal to ask on. Run it again with --yes." }
    $answer = Read-Host "Uninstall FREAK? [y/N]"
    if ($answer -notmatch '^\s*(y|yes)\s*$') {
        Ok "Nothing was removed."
        return
    }
}

# --- Remove ---------------------------------------------------------------

# End the registry session while there is still a hangar to do it with.
# Deleting the file alone would leave the session valid on the registry.
if ($signedIn) {
    $hangar = $null
    foreach ($bin in $ownBins) {
        $candidate = Join-Path $bin "hangar.exe"
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $hangar = $candidate }
    }
    if (-not $hangar) {
        $found = Get-Command hangar -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) { $hangar = $found.Source }
    }
    $signedOut = $false
    if ($hangar) {
        try {
            $ErrorActionPreference = "Continue"
            & $hangar auth logout *> $null
            $signedOut = $LASTEXITCODE -eq 0
        } catch { $signedOut = $false } finally { $ErrorActionPreference = "Stop" }
    }
    if (-not $signedOut) {
        Warn "Could not reach the package registry to sign out. The sign-in is deleted here and expires there by itself."
    }
}

if ($pathChanges) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey("Environment", $true)
    try {
        $remaining = @($pathEntries | Where-Object { -not (Test-OwnBin $_) }) -join ';'
        $key.SetValue("Path", $remaining, $pathKind)
    } finally { $key.Dispose() }
}
if ($homeSetting) { [Environment]::SetEnvironmentVariable("FREAK_HOME", $null, "User") }
# This call also tells open programs that the user environment changed.
if ($clangSetting -or $pathChanges) { [Environment]::SetEnvironmentVariable("FREAK_CLANG", $null, "User") }

# Windows cannot delete a program while it runs, and `freak uninstall` is one.
# Those files are finished off by a helper once the program has ended.
$later = [System.Collections.Generic.List[string]]::new()
foreach ($path in $Delete) {
    if (-not (Test-Path -LiteralPath $path)) { continue }
    try {
        Remove-Tree $path
    } catch {
        if ($path -match '\.exe$') {
            $later.Add($path)
        } else {
            $Failed = $true
            Warn "Could not remove ${path}: $($_.Exception.Message)"
        }
    }
}

$emptyFolders = @($ownBins) + @($Roots)
foreach ($folder in $emptyFolders) { Remove-IfEmpty $folder }
if ($cacheHome) { Remove-IfEmpty $cacheHome }
if ($hangarDir) { Remove-IfEmpty $hangarDir }

foreach ($folder in $Roots) {
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) { continue }
    $rest = @(Get-ChildItem -LiteralPath $folder -Force | Where-Object {
        $_.Name -ne "bin" -or @(Get-ChildItem -LiteralPath $_.FullName -Force | Where-Object { -not $later.Contains($_.FullName) }).Count -gt 0
    })
    if ($rest.Count -gt 0) {
        Info "Left in ${folder}:"
        foreach ($item in $rest) { Write-Host "    $($item.Name)" }
    }
}

function ConvertTo-Literal([string]$Value) { return "'" + $Value.Replace("'", "''") + "'" }

function Start-Helper([string]$Script, [switch]$Visible) {
    $encoded = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($Script))
    $options = @{ FilePath = "powershell.exe"; ArgumentList = @("-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded) }
    if ($Visible) { $options.WindowStyle = "Normal" } else { $options.WindowStyle = "Hidden" }
    Start-Process @options
}

if ($later.Count -gt 0) {
    $files = @($later | ForEach-Object { ConvertTo-Literal $_ }) -join ','
    $folders = @($emptyFolders | ForEach-Object { ConvertTo-Literal $_ }) -join ','
    # Only these files, and only folders that are empty by then.
    Start-Helper @"
`$deadline = [DateTime]::UtcNow.AddMinutes(10)
foreach (`$file in @($files)) {
    while ([System.IO.File]::Exists(`$file) -and [DateTime]::UtcNow -lt `$deadline) {
        try { [System.IO.File]::Delete(`$file) } catch { Start-Sleep -Milliseconds 200 }
    }
}
foreach (`$folder in @($folders)) {
    try { [System.IO.Directory]::Delete(`$folder, `$false) } catch { }
}
"@
}

foreach ($manager in $Managers) {
    if (-not (Get-Command $manager.Command -ErrorAction SilentlyContinue)) {
        $Failed = $true
        Warn "$($manager.Command) is not on PATH. Run: $($manager.Command) $($manager.Arguments -join ' ')"
        continue
    }
    $prefix = $manager.Folder + '\'
    $running = @(Get-Process -Name freak, hangar -ErrorAction SilentlyContinue | Where-Object {
        # WinGet starts FREAK through a link outside the package folder.
        $_.Path -and ($_.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -or $_.Path -match '[\\/]WinGet[\\/]Links[\\/]')
    })
    if ($running.Count -eq 0) {
        & $manager.Command @($manager.Arguments)
        if ($LASTEXITCODE -ne 0) {
            $Failed = $true
            Warn "$($manager.Name) could not remove it. Run: $($manager.Command) $($manager.Arguments -join ' ')"
        }
    } else {
        # The package holds the freak.exe that started this script, so its
        # manager runs in its own window as soon as that program has ended.
        $ids = @($running | ForEach-Object { $_.Id }) -join ','
        $words = @($manager.Arguments | ForEach-Object { ConvertTo-Literal $_ }) -join ' '
        Start-Helper -Visible @"
Wait-Process -Id $ids -Timeout 600 -ErrorAction SilentlyContinue
& $(ConvertTo-Literal $manager.Command) $words
if (`$LASTEXITCODE -ne 0) { Write-Host 'That did not work. Run it yourself: $($manager.Command) $($manager.Arguments -join ' ')'; Start-Sleep -Seconds 30 }
"@
        Info "$($manager.Name) removes its package in a new window as soon as this command ends."
    }
}

if ($Failed) { Err "FREAK is only partly removed; see the lines above." }
if ($later.Count -gt 0) { Info "freak.exe itself disappears a moment after this command ends." }
Ok "FREAK is uninstalled. Open a new terminal to refresh PATH."
Ok "Changed your mind? https://freaklang.dev"
Ok '"It was always going to end this way."'
