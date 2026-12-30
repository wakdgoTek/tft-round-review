param([switch]$Preflight)
# Disposable VM only. Do not handle or dismiss any security prompts.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Requires a fresh GitHub-hosted Windows VM.' }
$name = 'HexNote.255526932DAE1'
$downloads = Join-Path $env:USERPROFILE 'Downloads'
if (Get-AppxPackage -AllUsers -Name $name) { throw 'Not clean: Store app present.' }
if (Get-Process -Name 'TFT-Round-Review' -ErrorAction SilentlyContinue) { throw 'Not clean: app running.' }

if ($Preflight) {
    foreach ($key in @('TftRoundReview','Programs\TFT Round Review','Packages\HexNote.255526932DAE1_sm52p2jxd8ep0')) {
        if (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA $key)) { throw 'Existing installation or app data.' }
    }
    if (!(Test-Path $downloads)) { $null = New-Item -ItemType Directory -Path $downloads }
    if (Get-ChildItem -LiteralPath $downloads -Filter '*.exe') { throw 'Not clean: downloads.' }
    $os = Get-CimInstance Win32_OperatingSystem
    Write-Host "No HexNote package/data. $($os.Caption) $($os.Version) $env:PROCESSOR_ARCHITECTURE interactive=$([Environment]::UserInteractive)"
    foreach ($component in 'Microsoft.WindowsStore','Microsoft.DesktopAppInstaller','Microsoft.StorePurchaseApp') {
        $found = Get-AppxPackage -Name $component
        Write-Host "$component version=$($found.Version)"
    }
    foreach ($reg in @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer',
            'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System','HKLM:\SOFTWARE\Policies\Microsoft\Edge',
            'HKCU:\SOFTWARE\Policies\Microsoft\Edge','HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System')) {
        Get-ItemProperty -LiteralPath $reg -ErrorAction SilentlyContinue |
            ForEach-Object { foreach($field in 'SmartScreenEnabled','EnableSmartScreen','EnableLUA') {
                if ($null -ne $_.$field) { Write-Host "$reg $field=$($_.$field)" }
            }}
    }
    Get-Service -Name InstallService,AppXSvc,ClipSVC -ErrorAction SilentlyContinue | Format-Table Name,Status,StartType
    $release = Invoke-RestMethod 'https://api.github.com/repos/wakdgoTek/tft-round-review/releases/latest' -TimeoutSec 25
    $exe = @($release.assets | Where-Object name -eq 'TFT-Round-Review.exe')
    if ($release.tag_name -notmatch '^v\d+\.\d+\.\d+$' -or $exe.Count -ne 1 -or $exe[0].digest -notmatch '^sha256:[A-Fa-f0-9]{64}$') { throw 'Missing public release metadata' }
    Write-Host "Target $($release.tag_name)"
    "EXPECT_VERSION=$($release.tag_name.Substring(1))" | Out-File $env:GITHUB_ENV -Encoding utf8 -Append
    "EXPECT_SHA=$($exe[0].digest.Substring(7))" | Out-File $env:GITHUB_ENV -Encoding utf8 -Append
    return
}

$files = @(Get-ChildItem -LiteralPath $downloads -Filter '*.exe' -File)
if ($files.Count -ne 1) { throw 'Expected only the downloaded installer.' }
$file = $files[0]
$signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
$signer = $signature.SignerCertificate.GetNameInfo('SimpleName',$false)
$internet = (Get-Content -LiteralPath $file.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue) -contains 'ZoneId=3'
Write-Host "EXE bytes=$($file.Length) InternetZone=$internet signature=$($signature.Status) publisher=$signer product=$($file.VersionInfo.ProductName)"
if (!$internet -or $signature.Status -ne 'Valid' -or $signer -ne 'Microsoft Corporation' -or $file.VersionInfo.ProductName -ne 'Store Installer') {
    throw 'Expected an Internet-marked, Microsoft-signed Store web installer.'
}

Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root = [Windows.Automation.AutomationElement]::RootElement
$any = [Windows.Automation.Condition]::TrueCondition
$children = [Windows.Automation.TreeScope]::Children
$descendants = [Windows.Automation.TreeScope]::Descendants
$start = Get-Date
$lastMessage = ''
$seen = @{}
$job = Start-Job -ArgumentList $file.FullName -ScriptBlock {
    param($path)
    $s = New-Object Diagnostics.ProcessStartInfo
    $s.FileName = $path
    $s.UseShellExecute = $true
    $s.Verb = 'open'
    $launch = [Diagnostics.Process]::Start($s)
    if ($launch) { $launch.WaitForExit(); "Installer exited $($launch.ExitCode)" }
}
$installed = $false
do {
    $windows = $root.FindAll($children,$any)
    if (!$seen['monitoring']) {
        Write-Host "Observer connected: $($windows.Count) top-level windows"
        $seen['monitoring'] = $true
    }
    foreach ($w in $windows) {
        try {
            $process = Get-Process -Id $w.Current.ProcessId -ErrorAction SilentlyContinue
            if (!$process) { continue }
            $pn = $process.ProcessName
            $title = $w.Current.Name
            if ($pn -eq 'smartscreen' -or $title -match 'SmartScreen|Security Warning|Windows protected|Unknown publisher|User Account Control') {
                throw "Security prompt observed: $pn / $title"
            }
            if ($pn -eq 'TFT-Round-Review' -and $title -and !$w.Current.IsOffscreen) {
                $ui = ($w.FindAll($descendants,$any) | ForEach-Object { $_.Current.Name }) -join ' '
                if (!$seen['app']) { Write-Host "App window $title"; $seen['app'] = $true }
                if ($ui -match 'TFT|HexNote|\uBCF5\uAE30|\uC5F0\uAD6C\uC2E4') { $seen['content'] = $true }
            }
            if ($pn -match 'Installer$|WinStore.App|AppInstaller|^StoreInstaller' -or $title -match 'Microsoft Store') {
                $txt = ($w.FindAll($descendants,$any) | ForEach-Object {$_.Current.Name}) -join ' '
                $txt = ($txt -replace '\s+',' ' -replace 'https?://\S+','[link]' -replace '[\w.-]+@[\w.-]+','[account]').Trim()
                if ($txt -and $txt -ne $lastMessage) {
                    $lastMessage = $txt
                    Write-Host ('Store UI: ' + $txt.Substring(0,[Math]::Min($txt.Length,240)))
                }
            }
        } catch [Windows.Automation.ElementNotAvailableException] { continue }
    }
    if (!$installed) {
        $pkg = Get-AppxPackage -Name $name
        if ($pkg) {
            $appExe = Join-Path $pkg.InstallLocation 'TFT-Round-Review.exe'
            $appFile = Get-Item -LiteralPath $appExe
            $hash = (Get-FileHash -LiteralPath $appExe -Algorithm SHA256).Hash
            Write-Host "Store package=$($pkg.Version) status=$($pkg.Status) signature=$($pkg.SignatureKind) app=$($appFile.VersionInfo.ProductVersion) matches release=$($hash -eq $env:EXPECT_SHA)"
            if ($pkg.Status -ne 'Ok' -or $pkg.SignatureKind -ne 'Store' -or $hash -ne $env:EXPECT_SHA -or $appFile.VersionInfo.ProductVersion -ne $env:EXPECT_VERSION) { throw 'Installed app does not match the stable release' }
            $installed = Get-Date
        }
    }
    if ($installed -and $seen.content) {
        Write-Host 'PASS store install and visible application content, no warning observed.'
        return
    }
    if (!$seen.exit -and $job.State -ne 'Running') {
        Receive-Job $job
        $seen['exit'] = Get-Date
    }
    if ($seen.exit -and !$installed -and ((Get-Date)-$seen.exit).TotalSeconds -gt 25) { break }
    if ($installed -and ((Get-Date)-$installed).TotalSeconds -gt 60) { break }
    Start-Sleep -Milliseconds 600
} while (((Get-Date)-$start).TotalMinutes -lt 9)
throw 'Installation or visible first launch not confirmed.'
