[CmdletBinding()]
param(
    [ValidateSet('Start','Stop','Status','Backup','Doctor','Check')] [string]$Action='Start',
    [ValidateSet('Demo','Empty','Enterprise')] [string]$Mode='Demo',
    [switch]$NoBrowser
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$project='ezarch-r122-'+$Mode.ToLowerInvariant()
$secure=$Mode -eq 'Enterprise'
$port=@{Demo=56721; Empty=56722; Enterprise=56723}[$Mode]
$dbPort=@{Demo=56571; Empty=56572; Enterprise=0}[$Mode]
$state=Join-Path $env:LOCALAPPDATA "EzArch\$project"
$config=Join-Path $state 'local.env'
function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker returned $LASTEXITCODE" }
}
function New-LocalSecret {
    $buffer=New-Object byte[] 32
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($buffer).Replace('-','')
}
function Assert-FreePort([int]$Number) {
    $listener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$Number)
    try { $listener.Start() } catch { throw "Port $Number is already occupied. Stop the conflicting application." }
    finally { $listener.Stop() }
}
if ($Action -eq 'Check') {
    if ((New-LocalSecret) -notmatch '^[A-F0-9]{64}$') { throw 'Secret generation failed' }
    Assert-FreePort 0
    if ($project -notmatch '^ezarch-r122-(demo|empty|enterprise)$') { throw 'Unexpected project name' }
    Write-Output "PASS $project / loopback $port"
    exit 0
}
if (!(Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install and start Docker Desktop (Linux containers).' }
# Never forward the build context, volume operations or credentials to a remote engine.
$endpoint=Invoke-Docker context inspect --format '{{.Endpoints.docker.Host}}'
if ($endpoint -notmatch '^npipe:////\./pipe/[a-zA-Z0-9._-]+$' -or
    ($env:DOCKER_HOST -and $env:DOCKER_HOST -notmatch '^npipe:////\./pipe/[a-zA-Z0-9._-]+$')) {
    throw 'Select a local Docker Desktop named pipe. Remote Docker hosts are not supported.'
}
Invoke-Docker compose version
$engine=Invoke-Docker info --format '{{.OSType}} {{.NCPU}} {{.MemTotal}}'
if ($engine -notmatch '^linux (\d+) (\d+)$') { throw 'Switch Docker Desktop to Linux containers.' }
Write-Output "Docker $engine"
if ([long]$Matches[2] -lt 2147483648) { Write-Warning 'Docker has less than 2 GB of RAM.' }
if ($Action -eq 'Doctor') { Get-PSDrive -PSProvider FileSystem | Select-Object Name,Free; exit 0 }
if (!(Test-Path -LiteralPath $config)) {
    if ($Action -ne 'Start') { throw "No local profile $Mode" }
    if (Invoke-Docker volume ls -q --filter "label=com.docker.compose.project=$project") {
        throw 'An existing database volume has no local profile. Restore local.env from your backup before starting.'
    }
    [void][IO.Directory]::CreateDirectory($state)
    $stream=[IO.File]::Open($config,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try {
        $text="DB_PASSWORD=$(New-LocalSecret)`nSESSION_SECRET=$(New-LocalSecret)`n"
        $bytes=[Text.Encoding]::ASCII.GetBytes($text)
        $stream.Write($bytes,0,$bytes.Length)
        $stream.Flush()
    } finally { $stream.Dispose() }
}
$env:DB_PASSWORD=$null
$env:SESSION_SECRET=$null
$env:COMPOSE_PROFILES=$null
$env:EZ_IMAGE="$project-local"
$env:EZ_PORT="$port"
$env:EZ_PG_PORT="$dbPort"
$env:EZ_FEEDS='[]'
$env:EZ_DATASET='enterprise'
$env:EZ_FACTORY_DEMO='1'
$env:LLM_URL=$null
$env:PROMETHEUS_URL=$null
$env:GRAFANA_URL=$null
$dc=@('compose','-p',$project)
if ($secure) {
    if (!$env:EZARCH_ENTERPRISE_ENV -or !(Test-Path -LiteralPath $env:EZARCH_ENTERPRISE_ENV)) { throw 'Set EZARCH_ENTERPRISE_ENV for OIDC and TLS.' }
    $dc+=@('-f','compose.oidc.yaml','--env-file',$env:EZARCH_ENTERPRISE_ENV)
    $base=$env:EZ_ORIGIN
    if (!$base -or $base -notmatch '^https://[a-zA-Z0-9.-]+:56723$') { throw 'Set EZ_ORIGIN to the local trusted HTTPS name, port 56723.' }
    if ($Action -eq 'Start') {
        $targets=[Net.Dns]::GetHostAddresses(([uri]$base).Host)
        if (!$targets -or ($targets | Where-Object { ![Net.IPAddress]::IsLoopback($_) })) {
            throw 'The local TLS hostname must resolve exclusively to loopback.'
        }
    }
} else {
    $profile=if ($Mode -eq 'Demo') { 'demo' } else { 'local' }
    $dc+=@('-f','compose.yaml','--profile',$profile)
    $base="http://127.0.0.1:$port"
}
$dc+=@('--env-file',$config)
Invoke-Docker @dc config --quiet
switch ($Action) {
    'Start' {
        if (!(Invoke-Docker @dc ps -q api)) { Assert-FreePort $port }
        if (!$secure -and !(Invoke-Docker @dc ps -q db)) { Assert-FreePort $dbPort }
        Invoke-Docker build -t $env:EZ_IMAGE .
        Invoke-Docker @dc up --no-build -d --wait --wait-timeout 240
        $ready=$false
        for ($i=0; $i -lt 45; $i++) {
            try {
                $response=Invoke-RestMethod -Uri "$base/api/v1/ready" -TimeoutSec 4 -MaximumRedirection 0
                if ($response.ok -eq 1) { $ready=$true; break }
            } catch { $ready=$false }
            Start-Sleep -Seconds 2
        }
        if (!$ready) { throw 'The API did not become ready. Run STATUS-EZARCH.bat.' }
        Write-Output "EzArch $Mode ready at $base"
        if (!$NoBrowser) {
            if ($Mode -eq "Demo") { Start-Process "$base/login" } else { Start-Process $base }
        }
    }
    'Stop' { Invoke-Docker @dc stop }
    'Status' { Invoke-Docker @dc ps -a }
    'Backup' {
        $file='ezarch-'+[guid]::NewGuid().ToString('N')+'.dump'
        $output=Join-Path $state $file
        Invoke-Docker @dc exec -T db pg_dump -U postgres -Fc -f "/tmp/$file" ezarch
        Invoke-Docker @dc exec -T db pg_restore -l "/tmp/$file" | Out-Null
        Invoke-Docker @dc cp "db:/tmp/$file" $output
        if ((Get-Item -LiteralPath $output).Length -lt 5) { throw 'Empty backup file.' }
        Invoke-Docker @dc exec -T db unlink "/tmp/$file"
        Write-Output "Backup: $output"
    }
}
