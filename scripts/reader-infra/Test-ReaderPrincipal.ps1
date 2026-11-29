# Offline Windows regression; never creates accounts or tasks.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ReaderPrincipal.ps1')
$expected = 'S-1-5-21-100-200-300-1001'
$resolve = {
    param($name)
    if ($name -ieq 'PEQUOD\AIDM_Reader') { return 'S-1-5-21-100-200-300-1001' }
    if ($name -ieq 'OTHER\AIDM_Reader') { return 'S-1-5-21-400-500-600-1001' }
    throw 'Unknown test account'
}
foreach ($identity in @('AIDM_Reader','PEQUOD\AIDM_Reader',$expected)) {
    $actual = Resolve-ReaderPrincipalSid -Identity $identity -ComputerName PEQUOD -ResolveName $resolve
    if ($actual -ne $expected) { throw 'Reader SID normalization failed' }
}
if ((Resolve-ReaderPrincipalSid -Identity 'OTHER\AIDM_Reader' -ComputerName PEQUOD -ResolveName $resolve) -eq $expected) {
    throw 'Different account incorrectly matched'
}
$rejected = $false
try { Resolve-ReaderPrincipalSid -Identity 'missing' -ComputerName PEQUOD -ResolveName $resolve | Out-Null }
catch { $rejected = $true }
if (-not $rejected) { throw 'Unknown account accepted' }
Write-Output 'PASS: reader principal SID normalization and rejection'
