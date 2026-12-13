# KratosForge DAX helper (dax_lab, WR-890). Started by daxlab.WindowsHost with Windows PowerShell's full
# path and no shell. Reads one JSON request on stdin, writes one JSON reply on stdout. Read-only:
# it runs only the DAX query daxlab.check_query already accepted, against the engine's loopback address.
#
# Request: {"mode": "catalogs" | "query", "dll": <Power BI Desktop's Microsoft.PowerBI.AdomdClient.dll>,
#           "connection": "Data Source=<127.0.0.1 or [::1]>:<port>[;Initial Catalog=<guid>[;Roles=<role>[;EffectiveUserName=<user>]]]",
#           "query"?, "timeout"?, "max_rows"?, "max_cells"?, "max_cell_text"?, "max_text_total"?}
# The caller has already checked the DLL's folder and its Microsoft signature; the helper checks again.
$ErrorActionPreference = 'Stop'

function Reply($obj) {
    [Console]::Out.Write(($obj | ConvertTo-Json -Depth 4 -Compress))
    exit 0
}

try {
    $req = [Console]::In.ReadToEnd() | ConvertFrom-Json
} catch {
    Reply @{ error = 'The helper got an unreadable request.' }
}

if ($req.connection -cnotmatch '^Data Source=(127\.0\.0\.1|\[::1\]):\d{1,5}(;Initial Catalog=[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}(;Roles=[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,98}[A-Za-z0-9_.-])?(;EffectiveUserName=[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63}){1,8})?)?)?$') {
    Reply @{ error = 'The helper refused the connection.' }
}

$dll = [string]$req.dll
if (-not ([IO.Path]::GetFileName($dll) -eq 'Microsoft.PowerBI.AdomdClient.dll') -or -not (Test-Path -LiteralPath $dll -PathType Leaf)) {
    Reply @{ error = 'The DAX client library was not found.' }
}
$sig = Get-AuthenticodeSignature -LiteralPath $dll
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -cnotmatch '(^|, )O=Microsoft Corporation(,|$)') {
    Reply @{ error = 'The DAX client library is not signed by Microsoft.' }
}

# Loading the library can report a type-load error for its cloud sign-in types (a dependency Power BI
# Desktop doesn't ship beside it). Continue only if every type used here loaded; never load another DLL.
try {
    $asm = [Reflection.Assembly]::LoadFrom($dll)
    $types = $asm.GetTypes()
} catch [Reflection.ReflectionTypeLoadException] {
    $types = $_.Exception.Types | Where-Object { $_ -ne $null }
} catch {
    Reply @{ error = 'The DAX client library could not be loaded.' }
}
$need = @('Microsoft.AnalysisServices.AdomdClient.AdomdConnection', 'Microsoft.AnalysisServices.AdomdClient.AdomdCommand',
          'Microsoft.AnalysisServices.AdomdClient.AdomdDataReader')
$byName = @{}
foreach ($t in $types) { $byName[$t.FullName] = $t }
foreach ($n in $need) {
    if (-not $byName.ContainsKey($n)) { Reply @{ error = 'The DAX client library is missing a type it needs.' } }
}

$conn = [Activator]::CreateInstance($byName[$need[0]], [object[]]@([string]$req.connection))
try {
    $conn.Open()
    if ($req.mode -eq 'catalogs') {
        $names = @()
        $set = $conn.GetSchemaDataSet('DBSCHEMA_CATALOGS', $null)
        foreach ($row in $set.Tables[0].Rows) { $names += [string]$row['CATALOG_NAME'] }
        Reply @{ catalogs = $names }
    }
    if ($req.mode -ne 'query') { Reply @{ error = 'The helper got an unknown request.' } }

    $maxRows = [int]$req.max_rows; $maxCells = [int]$req.max_cells; $maxText = [int]$req.max_cell_text
    $maxTotal = [long]$req.max_text_total; $textUsed = [long]0
    $cmd = [Activator]::CreateInstance($byName[$need[1]], [object[]]@([string]$req.query, $conn))
    $cmd.CommandTimeout = [int]$req.timeout
    $reader = $cmd.ExecuteReader()
    try {
        $cols = @()
        for ($i = 0; $i -lt $reader.FieldCount; $i++) { $cols += $reader.GetName($i) }
        $limit = [Math]::Min($maxRows, [Math]::Floor($maxCells / [Math]::Max(1, $cols.Count)))
        $rows = New-Object System.Collections.ArrayList
        $truncated = $false
        while ($reader.Read()) {
            if ($rows.Count -ge $limit) { $truncated = $true; break }
            $cells = @()
            for ($i = 0; $i -lt $reader.FieldCount; $i++) {
                $v = $reader.GetValue($i)
                if ($v -is [DBNull]) { $cells += ,$null }
                elseif ($v -is [bool]) { $cells += ,$v }
                elseif ($v -is [int] -or $v -is [long] -or $v -is [double] -or $v -is [decimal] -or $v -is [single]) { $cells += ,([double]$v) }
                elseif ($v -is [datetime]) { $cells += ,($v.ToString('s')) }
                else { $s = [string]$v; if ($s.Length -gt $maxText) { $s = $s.Substring(0, $maxText) }; $textUsed += $s.Length; $cells += ,$s }
            }
            # Stop before the reply grows past what the caller reads (text total, not just per cell).
            if ($textUsed -gt $maxTotal) { $truncated = $true; break }
            [void]$rows.Add($cells)
        }
    } finally {
        $reader.Close()
    }
    Reply @{ columns = $cols; rows = $rows; truncated = $truncated; server_version = [string]$conn.ServerVersion }
} catch {
    # The engine's message about the learner's own query; no paths or connection details are added.
    Reply @{ error = [string]$_.Exception.Message }
} finally {
    $conn.Close()
}
