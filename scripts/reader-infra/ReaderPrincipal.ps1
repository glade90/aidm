# AIDM-DES-037.1 — compare account identity by Windows SID, never display name.
function Resolve-ReaderPrincipalSid {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory=$true)][string]$Identity,
        [Parameter(Mandatory=$true)][string]$ComputerName,
        [scriptblock]$ResolveName = {
            param([string]$Name)
            ([Security.Principal.NTAccount]::new($Name)).Translate(
                [Security.Principal.SecurityIdentifier]).Value
        }
    )
    if ($Identity -match '^S-1-[0-9]+(-[0-9]+)+$') {
        return ([Security.Principal.SecurityIdentifier]::new($Identity)).Value
    }
    if ($Identity -notmatch '[\\@]') { $Identity = "$ComputerName\$Identity" }
    $sid = & $ResolveName $Identity
    if ($sid -isnot [string] -or $sid -notmatch '^S-1-[0-9]+(-[0-9]+)+$') {
        throw 'BLOCKED: SCHEDULED_TASK_PRINCIPAL_SID_UNVERIFIED'
    }
    return ([Security.Principal.SecurityIdentifier]::new($sid)).Value
}
