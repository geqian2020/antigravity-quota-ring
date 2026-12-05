[CmdletBinding()]
param(
    [string]$Proxy,
    [switch]$NoStartup
)

$ErrorActionPreference = 'Stop'
if ($Proxy -and $Proxy -notmatch '\A(?:https?|socks5)://(?:localhost|127\.0\.0\.1|\[::1\]):[0-9]{1,5}\z') {
    throw 'Pass a local HTTP or SOCKS5 proxy URL with a port, without credentials.'
}
if ($Proxy) {
    $port = [int]($Proxy.Split(':')[-1])
    if ($port -lt 1 -or $port -gt 65535) { throw 'Invalid proxy port.' }
}

$python = (Get-Command python.exe -ErrorAction Stop).Source
$pythonw = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
    $pythonw = (Get-Command pythonw.exe -ErrorAction Stop).Source
}
& $python -I -B -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.10 or newer with Tk is required.' }

$install = Join-Path $env:LOCALAPPDATA 'AGYQuotaIndicator\app'
$entry = Join-Path $install 'indicator.pyw'
$startup = [Environment]::GetFolderPath([Environment+SpecialFolder]::Startup)
$linkPath = Join-Path $startup 'AGY Quota Indicator.lnk'
$shell = New-Object -ComObject WScript.Shell
$startupExists = Test-Path -LiteralPath $linkPath -PathType Leaf
if ($startupExists -and $shell.CreateShortcut($linkPath).Arguments -notlike "*$entry*") {
    throw 'The startup shortcut name is already in use.'
}

New-Item -ItemType Directory -Path $install -Force | Out-Null
$files = @('indicator.pyw', 'quota.py', 'windows.py')
foreach ($name in $files) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $install $name) -Force
}

$arguments = '-B "{0}"' -f $entry
if ($Proxy) { $arguments += ' --proxy "{0}"' -f $Proxy }
if ($NoStartup -and $startupExists) {
    Remove-Item -LiteralPath $linkPath
} elseif (-not $NoStartup) {
    $link = $shell.CreateShortcut($linkPath)
    $link.TargetPath = $pythonw
    $link.Arguments = $arguments
    $link.WorkingDirectory = $install
    $link.Description = 'Show official Antigravity quota in the foreground window'
    $link.Save()
}

$entryPattern = '[\s"]' + [regex]::Escape($entry) + '(?:["\s]|$)'
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -match $entryPattern } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -ErrorAction Stop
        Wait-Process -Id $_.ProcessId -Timeout 4 -ErrorAction SilentlyContinue
    }

Start-Process -FilePath $pythonw -ArgumentList $arguments -WorkingDirectory $install -WindowStyle Hidden
Write-Output ('Installed: {0}' -f $install)
