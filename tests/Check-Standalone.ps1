param([Parameter(Mandatory)][string]$Installer, [switch]$FromWeb)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Use a disposable CI machine.' }
if (!$env:EXPECT_VERSION -or $env:EXPECT_SHA -notmatch '^[0-9a-f]{64}$') { throw 'Expected a verified payload' }
$bin = Join-Path $env:LOCALAPPDATA 'Programs\TFT Round Review\TFT-Round-Review.exe'
if ((Test-Path $bin) -or (Get-AppxPackage -Name 'HexNote.255526932DAE1') -or
    (Get-Process -Name 'TFT-Round-Review' -ErrorAction SilentlyContinue)) { throw 'App already installed' }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root = [Windows.Automation.AutomationElement]::RootElement
$any = [Windows.Automation.Condition]::TrueCondition
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Write-Host "Fresh machine: $($os.Caption) $($cpu.Name) $env:PROCESSOR_ARCHITECTURE"
$begin = Get-Date
$file = Get-Item -LiteralPath $Installer
if ($FromWeb) {
    $marked = (Get-Content -LiteralPath $file.FullName -Stream Zone.Identifier) -contains 'ZoneId=3'
    Write-Host "InternetZone=$marked Signature=$((Get-AuthenticodeSignature -FilePath $file.FullName).Status) Bytes=$($file.Length)"
    if (!$marked -or $file.Name -cne 'HexNote-Setup.exe' -or
        (Get-FileHash -LiteralPath $file.FullName).Hash -ne $env:EXPECT_SETUP_SHA) { throw 'Unexpected download' }
    Write-Host 'Opening the verified, Internet-marked installer via Explorer'
    Start-Process -FilePath "$env:WINDIR\explorer.exe" -ArgumentList ('"' + $file.FullName + '"')
} else {
    $process = Start-Process -FilePath $file.FullName -PassThru
}
$observed = @{}
$desktop = @{}
$ready = $false
do {
    foreach ($w in $root.FindAll([Windows.Automation.TreeScope]::Children,$any)) {
        try {
            $windowPid = $w.Current.ProcessId
            if (!$windowPid) {continue}
            $owner = Get-Process -Id $windowPid -ErrorAction SilentlyContinue
            if (!$owner) {continue}
            $title = $w.Current.Name
            $offscreen = $w.Current.IsOffscreen
            if ($FromWeb) {
                $class = $w.Current.ClassName
                $key = "$windowPid/$class/$offscreen"
                if (!$desktop.ContainsKey($key)) {
                    $desktop[$key] = $true
                    Write-Host "Desktop window: $($owner.ProcessName) class=$class offscreen=$offscreen"
                }
                # Some native warnings have no window title, or belong to a
                # Windows host process. Only record matching warning phrases.
                if (!$offscreen -and $owner.ProcessName -notmatch '^(chrome|msedge|TFT-Round-Review|HexNote-Setup)$') {
                    $names = ($w.FindAll([Windows.Automation.TreeScope]::Descendants,$any) | ForEach-Object { $_.Current.Name }) -join ' '
                    if ($names -match "Windows protected your PC|Microsoft Defender SmartScreen|Smart App Control|unrecognized app|could not be verified|Do you want to run this file|has been blocked|Run anyway|Unknown publisher|can.t run on your PC") {
                        throw "Windows prompt: $($owner.ProcessName) - $($Matches[0])"
                    }
                }
            }
            if ($offscreen) {continue}
            if ($owner.ProcessName -match '^(smartscreen|WinStore.App|AppInstaller)$' -or $title -match 'SmartScreen|Security Warning|Windows protected|Unknown publisher|User Account Control|Microsoft Store') {
                throw "Unexpected security or Store dialog: $($owner.ProcessName) / $title"
            }
            if ($owner.ProcessName -like '*Setup*' -or $owner.ProcessName -eq 'TFT-Round-Review') {
                $text = ($w.FindAll([Windows.Automation.TreeScope]::Descendants,$any) | ForEach-Object { $_.Current.Name }) -join ' '
                $state = $text.Substring(0,[Math]::Min(38,$text.Length))
                if ($observed[$windowPid] -ne $state) {
                    $observed[$windowPid] = $state
                    Write-Host "Window: $title $($text.Substring(0,[Math]::Min(100,$text.Length)))"
                }
                if ($text -match 'Ready to Install|Click Install to' -and ((Get-Date)-$begin).TotalSeconds -gt 30) {
                    throw 'The installer is waiting for an extra click.'
                }
                if ($owner.Path -eq $bin -and $title -and $text -match 'TFT|\uBCF5\uAE30|\uC5F0\uAD6C\uC2E4') { $ready=$true }
            }
        } catch [Windows.Automation.ElementNotAvailableException] {continue}
    }
    if (!$FromWeb -and $process.HasExited -and $process.ExitCode -ne 0) {throw "Installer exit $($process.ExitCode)"}
    if ($ready -and ($FromWeb -or $process.HasExited)) {break}
    Start-Sleep -Milliseconds 500
} while (((Get-Date)-$begin).TotalSeconds -lt 115)
if ((!$FromWeb -and !$process.HasExited) -or !$ready) {
    if ($FromWeb) {
        Write-Host "After launch: download present=$(Test-Path -LiteralPath $file.FullName) app present=$(Test-Path -LiteralPath $bin)"
        Get-Process -Name 'HexNote-Setup*','TFT-Round-Review','SmartScreen' -ErrorAction SilentlyContinue |
            Select-Object ProcessName,Responding | Format-Table
    }
    throw 'No automatic first launch within 115s'
}
if ((Get-Item -LiteralPath $bin).VersionInfo.ProductVersion -ne $env:EXPECT_VERSION -or
    (Get-FileHash -LiteralPath $bin -Algorithm SHA256).Hash -ne $env:EXPECT_SHA) { throw 'Payload differs from the release' }
Write-Host "PASS v$env:EXPECT_VERSION exact hash, automatic install and visible application, no Store handoff."
