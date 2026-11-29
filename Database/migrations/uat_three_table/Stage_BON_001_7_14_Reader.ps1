# BON independent reader staging, DES-001.7.14. Elevated owner only.
# No database grants, no secrets, no source approval. New isolated RX directory.
param(
    [string]$Repo = 'C:\Development\aidm-bon-001714',
    [string]$Runtime = 'C:\ProgramData\AIDM\Reader0714\Runtime-61a6972'
)
$ErrorActionPreference = 'Stop'
$sha = '61a697259bd6d5c0e6b701b23782e40985a1a76b'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Elevated owner PowerShell required' }
$head = (& git -C $Repo rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $head -ne $sha) { throw 'Exact candidate checkout required' }
$dirty = & git -C $Repo status --porcelain
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Candidate worktree must be clean' }
if (Test-Path -LiteralPath $Runtime) { throw 'Runtime exists; preserve it and choose a fresh directory' }
New-Item -ItemType Directory -Path $Runtime -Force | Out-Null
& icacls $Runtime /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' 'PEQUOD\AIDM_Reader:(OI)(CI)RX'
if ($LASTEXITCODE -ne 0) { throw 'Protected runtime ACL failed' }
$zip = Join-Path $Runtime 'candidate.zip'
& git -C $Repo archive --format=zip -o $zip $sha aidm braider
if ($LASTEXITCODE -ne 0) { throw 'Candidate archive failed' }
Expand-Archive -LiteralPath $zip -DestinationPath $Runtime
Remove-Item -LiteralPath $zip
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'bon_des_001_7_14_verify.py') -Destination $Runtime
$files = @{}
Get-ChildItem -LiteralPath $Runtime -File -Recurse -Filter '*.py' | ForEach-Object {
    $rel = $_.FullName.Substring($Runtime.Length+1).Replace('\','/')
    $files[$rel] = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
}
@{source_sha=$sha;files=$files} | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $Runtime 'BON_manifest.json')
& icacls $Runtime
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect runtime ACL' }
Write-Output "STAGED $sha PYTHON_FILES=$($files.Count) PATH=$Runtime"
