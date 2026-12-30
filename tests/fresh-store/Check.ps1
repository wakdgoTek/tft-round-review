param([switch]$Preflight, [switch]$UseExplorer, [switch]$DirectOnly, [switch]$Standalone)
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
    if ($Standalone) {
        $setup = @($release.assets | Where-Object name -eq 'HexNote-Setup.exe')
        if ($setup.Count -ne 1 -or $setup[0].digest -notmatch '^sha256:[A-Fa-f0-9]{64}$') { throw 'Missing installer digest' }
        "EXPECT_SETUP_SHA=$($setup[0].digest.Substring(7))" | Out-File $env:GITHUB_ENV -Encoding utf8 -Append
        return
    }
    $products = (Invoke-RestMethod -Uri 'https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds=9NLNQMSBPKJ3&market=US&languages=en-us' -TimeoutSec 20).Products
    $sku = @($products | Where-Object { $_.ProductId -eq '9NLNQMSBPKJ3' -and $_.Properties.PackageIdentityName -eq $name } |
        ForEach-Object { $_.DisplaySkuAvailabilities } | Where-Object { $_.Sku.SkuType -eq 'full' -and $_.Sku.Properties.IsTrial -eq $false })
    $offers = @($sku.Availabilities | Where-Object { $_.Actions -contains 'Purchase' -and $_.Markets -contains 'US' -and
        $_.OrderManagementData.Price.CurrencyCode -eq 'USD' -and $_.OrderManagementData.Price.ListPrice -eq 0 -and
        $_.OrderManagementData.Price.IsPIRequired -eq $false })
    if (!$offers.Count) { throw 'No free Store offer verified.' }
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
$krName = -join (0xD5E5,0xC2A4,0xB178,0xD2B8 | ForEach-Object { [char]$_ })
$job = $null
if ($UseExplorer) {
    # Open the marked file through the logged-in desktop, as a Downloads double click.
    Write-Host 'Opening downloaded EXE through the Windows desktop shell.'
    Start-Process -FilePath "$env:WINDIR\explorer.exe" -ArgumentList ('"' + $file.FullName + '"')
} else {
$job = Start-Job -ArgumentList $file.FullName -ScriptBlock {
    param($path)
    $s = New-Object Diagnostics.ProcessStartInfo
    $s.FileName = $path
    $s.UseShellExecute = $true
    $s.Verb = 'open'
    $launch = [Diagnostics.Process]::Start($s)
    if ($launch) { $launch.WaitForExit(); "Installer exited $($launch.ExitCode)" }
}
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
            # The redirect closes the stub window between enumeration and lookup.
            $windowPid = $w.Current.ProcessId
            if (!$windowPid) { continue }
            $process = Get-Process -Id $windowPid -ErrorAction SilentlyContinue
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
                $nodes = $w.FindAll($descendants,$any)
                $txt = ($nodes | ForEach-Object {$_.Current.Name}) -join ' '
                $txt = ($txt -replace '\s+',' ' -replace 'https?://\S+','[link]' -replace '[\w.-]+@[\w.-]+','[account]').Trim()
                $txt = $txt -replace '^.*?Library ','' -replace 'Redirecting [ .]+$','Redirecting'
                if ($txt -match 'taking you to the Microsoft Store|Redirecting' -or
                    ($pn -eq 'WinStore.App' -and $txt -match "$krName published by HexNote")) {
                    if (!$seen.redirect) { $seen['redirect'] = Get-Date; Write-Host 'Redirect to Store observed' }
                }
                if ($txt -and $txt -ne $lastMessage) {
                    $lastMessage = $txt
                    Write-Host ('Store UI: ' + $txt.Substring(0,[Math]::Min($txt.Length,600)))
                }
                if (!$DirectOnly -and $txt -match "$krName published by HexNote" -and !$installed -and !$seen.storeClick) {
                    $buttons = @($nodes | Where-Object {
                        $_.Current.ControlType -eq [Windows.Automation.ControlType]::Button -and
                        $_.Current.IsEnabled -and !$_.Current.IsOffscreen -and
                        ([string]$_.Current.Name).Trim() -match "^(Get|Install|Download)( $krName)?( for free)?[.]?$"
                    })
                    $readyLabel = $txt -match 'PdpInstallControl (Get|Install|Download)'
                    if (!$seen.buttons -or (!$seen.label -and $readyLabel) -or (!$seen.enabled -and $buttons.Count -ge 1)) {
                        $seen['buttons']=$true
                        $seen['label']=$readyLabel
                        $seen['enabled']=$buttons.Count -ge 1
                        $nodes | Where-Object { $_.Current.ControlType -eq [Windows.Automation.ControlType]::Button -and !$_.Current.IsOffscreen } |
                            Select-Object -First 20 | ForEach-Object { Write-Host "Button: $($_.Current.AutomationId) [$($_.Current.Name)] enabled=$($_.Current.IsEnabled)" }
                    }
                    if ($buttons.Count -eq 1) {
                        $button = $buttons[0]
                        $buttonPid = $button.Current.ProcessId
                        if (!$buttonPid) {continue}
                        $owner = Get-Process -Id $buttonPid -ErrorAction SilentlyContinue
                        Write-Host "Install button owner $($owner.ProcessName)"
                        if ($owner.ProcessName -eq 'WinStore.App') {
                            Write-Host "Store fallback: invoking $($button.Current.Name) for the verified free HexNote listing"
                            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
                            $seen['storeClick'] = Get-Date
                        }
                    }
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
        if ($DirectOnly -and $seen.redirect) { throw 'Unexpected Store handoff.' }
        Write-Host "PASS store install and visible application content, no warning observed. Store fallback=$([bool]$seen.storeClick) Start menu=$([bool]$seen.open)"
        return
    }
    if ($job -and !$seen.exit -and $job.State -ne 'Running') {
        Receive-Job $job
        $seen['exit'] = Get-Date
    }
    if (!$DirectOnly -and $installed -and !$seen.app -and !$seen.open -and ((Get-Date)-$installed).TotalSeconds -gt 20) {
        $seen['open']=$true
        Write-Host 'Starting the verified package using its Start menu ID'
        Start-Process explorer.exe -ArgumentList 'shell:AppsFolder\HexNote.255526932DAE1_sm52p2jxd8ep0!HexNote'
    }
    if ($seen.exit -and !$seen.storeClick -and !$installed -and ((Get-Date)-$seen.exit).TotalSeconds -gt 36) { break }
    if ($DirectOnly -and $seen.redirect -and ((Get-Date)-$seen.redirect).TotalSeconds -gt 12) { break }
    if ($UseExplorer -and !$seen.redirect -and !$lastMessage -and !$installed -and ((Get-Date)-$start).TotalSeconds -gt 70) { break }
    if ($seen.storeClick -and !$installed -and ((Get-Date)-$seen.storeClick).TotalSeconds -gt 95) {
        $activity = Get-DeliveryOptimizationStatus -ErrorAction SilentlyContinue | Where-Object Status -eq 'Downloading'
        if (!$activity -and $lastMessage -notmatch 'Installing|Downloading|Acquiring|Pending') {break}
    }
    if ($installed -and ((Get-Date)-$installed).TotalSeconds -gt 85) { break }
    Start-Sleep -Milliseconds 600
} while (((Get-Date)-$start).TotalMinutes -lt 9)
foreach ($log in 'Microsoft-Windows-Store/Operational','Microsoft-Windows-AppXDeploymentServer/Operational') {
    Get-WinEvent -FilterHashtable @{LogName=$log;StartTime=$start} -ErrorAction SilentlyContinue |
        Where-Object {$_.ToXml() -match '9NLNQMSBPKJ3|HexNote|255526932DAE1'} |
        ForEach-Object { [regex]::Matches($_.Message,'0x[8A-Fa-f][a-fA-F0-9]{7}').Value } |
        Where-Object {$_} | Group-Object | Select-Object Name,Count | Format-Table
}
if ($seen.redirect) { throw 'Web installer redirected to Microsoft Store.' }
throw 'Installation or visible first launch not confirmed.'
