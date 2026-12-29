# Invoke as a separate Windows PowerShell process. No real engine or HTTP requests.
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$root=Join-Path ([IO.Path]::GetTempPath()) ('EzArch driver '+[guid]::NewGuid().ToString('N'))
$env:LOCALAPPDATA=$root
$env:DOCKER_HOST=$null
$env:EZARCH_ENTERPRISE_ENV=$null
$driver=Join-Path $PSScriptRoot 'ezarch.ps1'
$calls=New-Object 'System.Collections.Generic.List[string]'
function docker {
    $global:LASTEXITCODE=0
    $line=$args -join ' '
    $calls.Add($line)
    if ($line -like 'context inspect *') { return 'npipe:////./pipe/dockerDesktopLinuxEngine' }
    if ($line -like 'info --format *') { return 'linux 4 4294967296' }
    if ($line -like 'volume ls *') { return }
    if ($line -match ' cp db:/tmp/ezarch-[0-9a-f]{32}\.dump ') {
        $path=$args[-1]
        if (!$path.StartsWith($root)) { throw 'Unexpected backup destination' }
        [IO.File]::WriteAllText($path,'mock dump')
        return
    }
    if ($line -match '(^| )(down|rm|prune|unlink -|--volumes)( |$)') { throw 'Destructive Docker command' }
}
function Invoke-RestMethod {
    $calls.Add('ready '+($args -join ' '))
    return @{ok=1}
}
function Start-Process { throw 'Unexpected browser call' }
function Assert-Call([string]$Pattern) {
    if (!($calls | Where-Object { $_ -match $Pattern })) { throw "Missing invocation matching $Pattern" }
}
try {
    foreach ($name in 'Demo','Empty') {
        $calls.Clear()
        $profileName='ezarch-r14-'+$name.ToLowerInvariant()
        $expected=if ($name -eq 'Demo') { 'demo' } else { 'local' }
        $web=if ($name -eq 'Demo') { 56721 } else { 56722 }
        $folder=Join-Path $root "EzArch\$profileName"
        $local=Join-Path $folder 'local.env'
        & $driver -Mode $name -Action Start -NoBrowser
        $digest=(Get-FileHash -LiteralPath $local).Hash
        & $driver -Mode $name -Action Start -NoBrowser
        & $driver -Mode $name -Action Status
        & $driver -Mode $name -Action Backup
        $dump=Get-ChildItem -LiteralPath $folder -Filter '*.dump' | Select-Object -First 1
        & $driver -Mode $name -Action Restore -BackupFile $dump.FullName
        Assert-Call 'select quarantine_restore\(\)'
        Assert-Call ' pg_restore -U postgres --single-transaction --exit-on-error -d restore_'
        if ($name -eq 'Empty') { Assert-Call ' -f compose.standalone.yaml ' }
        & $driver -Mode $name -Action Stop
        if ((Get-FileHash -LiteralPath $local).Hash -ne $digest) { throw 'Profile overwritten' }
        if (@(Get-ChildItem -LiteralPath $folder -Filter '*.dump').Count -ne 1) { throw 'Missing backup' }
        Assert-Call "^compose -p $profileName -f compose.yaml --profile $expected .+ config --quiet$"
        Assert-Call ' up --no-build -d --wait --wait-timeout 240$'
        Assert-Call "^ready -Uri http://127\.0\.0\.1:$web/api/v1/ready "
        Assert-Call ' ps -a$'
        Assert-Call ' exec -T db pg_dump -U postgres -Fc '
        Assert-Call ' exec -T db pg_restore -l '
        Assert-Call ' stop$'
        Write-Output "PASS $name mock lifecycle"
    }
    try {
        & $driver -Mode Enterprise -Action Start -NoBrowser
        throw 'Missing OIDC accepted'
    } catch {
        if ($_.Exception.Message -notlike 'Set EZARCH_ENTERPRISE_ENV*') { throw }
    }
    $env:DOCKER_HOST='tcp://remote.invalid:2376'
    try {
        & $driver -Mode Demo -Action Start -NoBrowser
        throw 'Remote engine accepted'
    } catch {
        if ($_.Exception.Message -notlike 'Select a local Docker Desktop*') { throw }
    }
    Write-Output 'PASS disabled remote engine and missing Enterprise configuration'
} finally {
    # Only the disposable fixtures this script created.
    if ([IO.Directory]::Exists($root)) { [IO.Directory]::Delete($root,$true) }
}
