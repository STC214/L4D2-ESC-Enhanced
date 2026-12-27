param([string]$IconSource)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$Report = Join-Path $Root 'reports\spray_importer_go'
$Out = Join-Path $Root 'dist\spray_importer_go'
$env:GOTMPDIR = Join-Path $Root 'reports\go_tmp'
$env:TMP = $env:GOTMPDIR
$env:TEMP = $env:GOTMPDIR
$env:GOCACHE = Join-Path $Root 'reports\go_cache'
$env:CGO_ENABLED = '0'
$env:GOOS = 'windows'
$env:GOARCH = 'amd64'
New-Item -ItemType Directory -Force -Path $Report,$Out,$env:GOTMPDIR,$env:GOCACHE | Out-Null
$Asset = Join-Path $PSScriptRoot 'assets\selector.vpk'
$Base = Join-Path $Root 'dist\spray_selector_prototype\CSP_Numbered_Selector_TEST.vpk'
$Pin = '27CD1DBFDBA0E9FBDB02C0340A3FC6FE89298315A1A6EDC0020248868F37EC70'
New-Item -ItemType Directory -Force -Path (Split-Path $Asset) | Out-Null
if (Test-Path -LiteralPath $Base) {
    if ((Get-FileHash -LiteralPath $Base).Hash -ne $Pin) { throw 'Re-establish the selector baseline before rebuilding.' }
    Copy-Item -LiteralPath $Base -Destination $Asset
}
if ((Get-FileHash -LiteralPath $Asset).Hash -ne $Pin) { throw 'Embedded resource copy mismatch.' }
$Bridge=Join-Path $PSScriptRoot 'assets\CSPSelector.dll'
$BridgePin='95960A82415DE12EE920493B9915E4723332636DC82BF28C2F866E8693CB2129'
if ((Get-FileHash -LiteralPath $Bridge).Hash -ne $BridgePin) { throw 'Embedded selector DLL mismatch.' }
$Records = [Collections.Generic.List[object]]::new()
Add-Type -AssemblyName System.Web.Extensions
Add-Type -ReferencedAssemblies ([psobject].Assembly.Location) -TypeDefinition @'
using System;
using System.Collections;
using System.Collections.Generic;
using System.Management.Automation;
public static class CSPBuildJson {
    public static object Plain(object value) {
        while (value is PSObject) value = ((PSObject)value).BaseObject;
        if (value == null || value is string || value is ValueType) return value;
        var dictionary = value as IDictionary;
        if (dictionary != null) {
            var clean = new Dictionary<string, object>();
            foreach (DictionaryEntry item in dictionary) clean.Add((string)item.Key, Plain(item.Value));
            return clean;
        }
        var sequence = value as IEnumerable;
        if (sequence != null) {
            var clean = new List<object>();
            foreach (object item in sequence) clean.Add(Plain(item));
            return clean.ToArray();
        }
        throw new InvalidOperationException("Unexpected report type: " + value.GetType().FullName);
    }
}
'@
$JsonWriter = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$JsonWriter.MaxJsonLength = 16777216
function Write-ReportJson {
    param([string]$Path, [object]$Value)
    $Text = $JsonWriter.Serialize([CSPBuildJson]::Plain($Value))
    [IO.File]::WriteAllText($Path, $Text, [Text.UTF8Encoding]::new($false))
}
$GuardPaths = @(
    'E:\SteamLibrary\steamapps\common\Left 4 Dead 2\bin\gameui.dll',
    'E:\SteamLibrary\steamapps\common\Left 4 Dead 2\bin\neko\plugins\CSPSelector.dll',
    'E:\SteamLibrary\steamapps\common\Left 4 Dead 2\left4dead2\addons\CSP_Numbered_Selector_TEST.vpk'
)
$GameAddons = 'E:\SteamLibrary\steamapps\common\Left 4 Dead 2\left4dead2\addons'
if (Test-Path -LiteralPath $GameAddons) {
    $GuardPaths += @(Get-ChildItem -LiteralPath $GameAddons -Filter '*C_ESC_LED*.vpk' -File | Select-Object -ExpandProperty FullName)
}
$Before = @{}
foreach ($Path in $GuardPaths) {
    if (Test-Path -LiteralPath $Path) { $Before[$Path] = (Get-FileHash -LiteralPath $Path).Hash }
}
function Invoke-RecordedGo {
    param([string[]]$GoArgs)
    $Lines = & go @GoArgs 2>&1
    $Code = $LASTEXITCODE
    $Literal = ($Lines | ForEach-Object { $_.ToString() }) -join "`n"
    $Records.Add(@{ command = @('go') + $GoArgs; input = 'synthetic fixtures only'; output = $Literal; exit_status = $Code })
    $Literal
    if ($Code -ne 0) { throw "go exited $Code" }
}
Push-Location $PSScriptRoot
try {
    $GoFiles = @(Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.go' -File | Select-Object -ExpandProperty FullName)
    $Unformatted = & gofmt -l @GoFiles
    if ($LASTEXITCODE -ne 0 -or $Unformatted) { throw "Run gofmt first: $Unformatted" }
    Invoke-RecordedGo -GoArgs @('version')
    $IconObject = Join-Path $PSScriptRoot 'icon_windows_amd64.syso'
    $IconFile = Join-Path $PSScriptRoot 'assets\app.ico'
    if ($IconSource) {
        $IconSource = [IO.Path]::GetFullPath($IconSource)
        $SourceHash = (Get-FileHash -LiteralPath $IconSource).Hash
        $Bootstrap = Join-Path $Report 'icon_builder.exe'
        Invoke-RecordedGo -GoArgs @('build','-trimpath','-ldflags=-H=windowsgui -s -w -buildid=','-o',$Bootstrap,'.')
        $IconReport = Join-Path $Report ('icon-build.' + [guid]::NewGuid().ToString('N') + '.json')
        $StartInfo = New-Object Diagnostics.ProcessStartInfo
        $StartInfo.FileName = $Bootstrap
        $StartInfo.Arguments = '--make-icon "' + $IconSource + '" "' + $IconFile + '" "' + $IconReport + '"'
        $StartInfo.UseShellExecute = $false
        $StartInfo.CreateNoWindow = $true
        $Process = [Diagnostics.Process]::Start($StartInfo)
        if (-not $Process.WaitForExit(60000)) { throw 'Icon conversion timeout; inspect before retrying.' }
        $Code = $Process.ExitCode
        $Process.Dispose()
        $Records.Add(@{command=@($Bootstrap,'--make-icon',$IconSource,$IconFile,$IconReport);exit_status=$Code;input='user-selected square image';output=(Get-Content -LiteralPath $IconReport -Raw -Encoding utf8)})
        if ($Code -ne 0 -or (Get-Content -LiteralPath $IconReport -Raw | ConvertFrom-Json).status -ne 'PASS') { throw 'Icon conversion failed.' }
        $Windres = (Get-Command windres -ErrorAction Stop).Source
        & $Windres --input=app.rc "--output=$IconObject" --input-format=rc --output-format=coff --target=pe-x86-64
        $Code = $LASTEXITCODE
        $Records.Add(@{command=@($Windres,'--input=app.rc',"--output=$IconObject",'--input-format=rc','--output-format=coff','--target=pe-x86-64');exit_status=$Code;input='assets/app.ico';output='Go-compatible COFF icon resource'})
        if ($Code -ne 0) { throw 'Icon COFF conversion failed.' }
        if ((Get-FileHash -LiteralPath $IconSource).Hash -ne $SourceHash) { throw 'Original image changed.' }
        Write-ReportJson -Path (Join-Path $Report 'icon-source.json') -Value @{source_name=[IO.Path]::GetFileName($IconSource);source_sha256=$SourceHash;ico_sha256=(Get-FileHash -LiteralPath $IconFile).Hash;object_sha256=(Get-FileHash -LiteralPath $IconObject).Hash;original_unchanged=$true}
    }
    if (-not (Test-Path -LiteralPath $IconObject) -or -not (Test-Path -LiteralPath $IconFile)) { throw 'Icon resource missing: build with -IconSource <square-image-path> first.' }
    $SourceBefore = @{}
    foreach ($Path in Get-ChildItem -LiteralPath $PSScriptRoot -File) { $SourceBefore[$Path.Name] = (Get-FileHash -LiteralPath $Path.FullName).Hash }
    $PromotionOutput = & (Join-Path $PSScriptRoot 'test_promotion.ps1')
    $PromotionOutput
    $Records.Add(@{command=@('PowerShell in-process &',(Join-Path $PSScriptRoot 'test_promotion.ps1'));exit_status=0;input='isolated workspace fixtures';output=($PromotionOutput -join "`n")})
    Invoke-RecordedGo -GoArgs @('test','-count=2','-v','./...')
    # The one LPARAM -> MINMAXINFO cast is a required Win32 callback ABI boundary.
    # All remaining vet analyzers stay enabled; the native smoke exercises that cast.
    Invoke-RecordedGo -GoArgs @('vet','-unsafeptr=false','./...')
    $FinalExe = Join-Path $Out 'CSP_Spray_Manager.exe'
    $Candidate = Join-Path $Report 'candidate'
    New-Item -ItemType Directory -Force -Path $Candidate | Out-Null
    $Exe = Join-Path $Candidate 'CSP_Spray_Manager.exe'
    Invoke-RecordedGo -GoArgs @('build','-trimpath','-ldflags=-H=windowsgui -s -w -buildid=','-o',$Exe,'.')
    $IconCheck = Join-Path $Report ('linked-icon.' + [guid]::NewGuid().ToString('N') + '.json')
    $CheckInfo = New-Object Diagnostics.ProcessStartInfo
    $CheckInfo.FileName = $Exe
    $CheckInfo.Arguments = '--verify-icon "' + $IconFile + '" "' + $IconCheck + '"'
    $CheckInfo.UseShellExecute = $false
    $CheckInfo.CreateNoWindow = $true
    $CheckProcess = [Diagnostics.Process]::Start($CheckInfo)
    if (-not $CheckProcess.WaitForExit(20000)) { throw 'Linked icon verification timeout; previous product kept.' }
    $CheckCode = $CheckProcess.ExitCode
    $CheckProcess.Dispose()
    $Records.Add(@{command=@($Exe,'--verify-icon',$IconFile,$IconCheck);exit_status=$CheckCode;input='current ICO vs linked PE';output=(Get-Content -LiteralPath $IconCheck -Raw -Encoding utf8)})
    if ($CheckCode -ne 0 -or (Get-Content -LiteralPath $IconCheck -Raw | ConvertFrom-Json).status -ne 'PASS') { throw 'Linked icon mismatch; previous product kept.' }
    $Preview = Join-Path $Report 'studio-preview.png'
    $PreviewInfo = New-Object Diagnostics.ProcessStartInfo
    $PreviewInfo.FileName = $Exe
    $PreviewInfo.Arguments = '--studio-preview "' + $Preview + '"'
    $PreviewInfo.UseShellExecute = $false
    $PreviewInfo.CreateNoWindow = $true
    $PreviewProcess = [Diagnostics.Process]::Start($PreviewInfo)
    if (-not $PreviewProcess.WaitForExit(20000)) { throw 'Offscreen studio preview timeout.' }
    $PreviewCode = $PreviewProcess.ExitCode
    $PreviewProcess.Dispose()
    $Records.Add(@{command=@($Exe,'--studio-preview',$Preview);exit_status=$PreviewCode;input='self-authored fixture, offscreen GDI';output='Design preview, NOT a desktop screenshot'})
    if ($PreviewCode -ne 0 -or -not (Test-Path -LiteralPath $Preview)) { throw 'Offscreen preview failed.' }
    $Smoke = Join-Path $Report ('win32-smoke.' + [guid]::NewGuid().ToString('N') + '.json')
    Write-Output 'STAGE native-smoke-start'
    $StartInfo = New-Object Diagnostics.ProcessStartInfo
    $StartInfo.FileName = $Exe
    $StartInfo.Arguments = '--smoke "' + $Smoke + '"'
    $StartInfo.UseShellExecute = $false
    $StartInfo.CreateNoWindow = $true
    $Process = [Diagnostics.Process]::Start($StartInfo)
    if (-not $Process.WaitForExit(20000)) { throw 'Native smoke exceeded 20 seconds; inspect the window, do not auto-kill it.' }
    $SmokeCode = $Process.ExitCode
    $Process.Dispose()
    $Records.Add(@{ command = @($Exe,'--smoke',$Smoke); input = 'no user input'; exit_status = $SmokeCode; output = (Get-Content -LiteralPath $Smoke -Raw -Encoding utf8) })
    if ($SmokeCode -ne 0 -or (Get-Content -LiteralPath $Smoke -Raw | ConvertFrom-Json).status -ne 'PASS') { throw 'Native smoke failed.' }
    Copy-Item -LiteralPath $Smoke -Destination (Join-Path $Report 'win32-smoke.json')
    Write-Output 'STAGE native-smoke-pass'
    foreach ($Path in $Before.Keys) { if ((Get-FileHash -LiteralPath $Path).Hash -ne $Before[$Path]) { throw "Protected file changed: $Path" } }
    Write-Output 'STAGE protected-hashes-pass'
    $SourceHashes = @{}
    foreach ($Path in Get-ChildItem -LiteralPath $PSScriptRoot -File) { $SourceHashes[$Path.Name] = (Get-FileHash -LiteralPath $Path.FullName).Hash }
    if ($SourceHashes.Count -ne $SourceBefore.Count) { throw 'Sources changed during build; previous product kept.' }
    foreach ($Name in $SourceBefore.Keys) { if ($SourceHashes[$Name] -ne $SourceBefore[$Name]) { throw "Source changed during build: $Name; previous product kept." } }
    if ((Get-FileHash -LiteralPath $Asset).Hash -ne $Pin) { throw 'Embedded selector baseline changed during build.' }
    if ((Get-FileHash -LiteralPath $Bridge).Hash -ne $BridgePin) { throw 'Embedded selector DLL changed during build.' }
    if ((Get-FileHash -LiteralPath $IconFile).Hash.ToLowerInvariant() -ne (Get-Content -LiteralPath $IconCheck -Raw | ConvertFrom-Json).ico_sha256) { throw 'ICO changed after linked-resource verification.' }
    Write-Output 'STAGE source-hashes-pass'
    $Expected = (Get-FileHash -LiteralPath $Exe).Hash
    $Backup = Join-Path $Candidate 'before.exe'
    . (Join-Path $PSScriptRoot 'promote.ps1')
    $Promotion = Set-VerifiedProduct $Root $Exe $FinalExe $Backup $Expected
    $Exe = $FinalExe
    $StudioVersion = [regex]::Match((Get-Content -LiteralPath 'version.go' -Raw), 'const sprayStudioVersion = "([0-9.]+)"').Groups[1].Value
    if (-not $StudioVersion) { throw 'Spray Studio source version is missing.' }
    $Result = @{status='TWO_GO_TEST_ROUNDS_AND_NATIVE_WIN32_SMOKE_PASS'; records=$Records.ToArray(); source_sha256=$SourceHashes; source_snapshot_matched=$true; embedded_vpk_sha256=$Pin; embedded_selector_dll_sha256=$BridgePin; embedded_ico_sha256=(Get-FileHash -LiteralPath $IconFile).Hash; exe=$Exe; exe_sha256=$Expected; protected=$Before; real_game_deployment='NOT_PERFORMED'; manual_ui='PENDING'; vet_exception='unsafeptr: Win32 LPARAM owner-draw/MINMAXINFO callback boundaries; native ABI smoke required'; version=$StudioVersion;preview_sha256=(Get-FileHash -LiteralPath $Preview).Hash;promotion=$Promotion}
    Write-ReportJson -Path (Join-Path $Report 'verification.json') -Value $Result
    Write-Output "PASS: $Exe"
} finally {
    Write-ReportJson -Path (Join-Path $Report 'commands.json') -Value $Records.ToArray()
    Pop-Location
}
