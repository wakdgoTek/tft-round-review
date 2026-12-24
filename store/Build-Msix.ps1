[CmdletBinding(DefaultParameterSetName='Store')]
param(
    [Parameter(Mandatory, ParameterSetName='Preview')][switch]$Preview,
    [Parameter(Mandatory, ParameterSetName='Store')][ValidateNotNullOrEmpty()][string]$Name,
    [Parameter(Mandatory, ParameterSetName='Store')][ValidateNotNullOrEmpty()][string]$Publisher,
    [Parameter(Mandatory, ParameterSetName='Store')][ValidateNotNullOrEmpty()][string]$PublisherDisplayName,
    [Parameter(Mandatory, ParameterSetName='Store')][ValidateNotNullOrEmpty()][string]$DisplayName,
    [Parameter(Mandatory, ParameterSetName='Store')][ValidateNotNullOrEmpty()][string]$PackageVersion
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$dist = Join-Path $root 'dist'
$version = (Get-Content -Raw -LiteralPath (Join-Path $root 'VERSION')).Trim()
$binary = Join-Path $dist 'TFT-Round-Review.exe'
$info = [Diagnostics.FileVersionInfo]::GetVersionInfo($binary)
if ($info.ProductName -cne 'HexNote' -or $info.ProductVersion -cne $version) { throw 'Rebuild with Build.ps1 first.' }
[xml]$manifest = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot 'AppxManifest.xml')
$package = $manifest.Package
if ($Preview) {
    $fileName = 'HexNote-PREVIEW-x64.msix'
} else {
    if ($Name -cnotmatch '^[a-zA-Z0-9.-]{3,50}$' -or $Name -eq 'HexNote.PackageTest' -or
        $Publisher -notmatch '^CN=.+' -or $Publisher -eq 'CN=HexNote.PackageTest' -or
        $PackageVersion -cnotmatch '^[1-9][0-9]{0,4}(\.(0|[1-9][0-9]{0,4})){2}\.0$' -or
        ($PackageVersion.Split('.') | Where-Object { [int]$_ -gt 65535 })) { throw 'Invalid Partner Center identity or package version.' }
    $package.Identity.SetAttribute('Name', $Name)
    $package.Identity.SetAttribute('Publisher', $Publisher)
    $package.Identity.SetAttribute('Version', $PackageVersion)
    $package.Properties.PublisherDisplayName = $PublisherDisplayName
    $package.Properties.DisplayName = $DisplayName
    $package.Applications.Application.VisualElements.SetAttribute('DisplayName', $DisplayName)
    $fileName = "HexNote-$PackageVersion-x64.msix"
}
$kit = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits/10/bin'
$tool = Get-ChildItem -Path "$kit/10.*/x64/makeappx.exe" -File |
    Sort-Object { [version]$_.Directory.Parent.Name } -Descending | Select-Object -First 1
if (-not $tool) { throw 'Windows 10 or 11 SDK with MakeAppx.exe is required.' }
$stage = Join-Path $root ('build/msix-' + [guid]::NewGuid().ToString('N'))
$images = Join-Path $stage 'Assets'
$null = New-Item -ItemType Directory -Path $images -Force
$manifest.Save((Join-Path $stage 'AppxManifest.xml'))
Copy-Item -LiteralPath $binary,(Join-Path $dist 'RUNTIME-LICENSES.txt'),(Join-Path $root 'NOTICE.md') -Destination $stage
Add-Type -AssemblyName System.Drawing
$icon = [Drawing.Icon]::new((Join-Path $root 'TFT-Round-Review.ico'),256,256)
$image = $icon.ToBitmap()
try {
    foreach ($item in @{StoreLogo=50;Tile=150;App=44}.GetEnumerator()) {
        $bitmap = [Drawing.Bitmap]::new($image, $item.Value, $item.Value)
        try { $bitmap.Save((Join-Path $images ($item.Key+'.png')), [Drawing.Imaging.ImageFormat]::Png) }
        finally { $bitmap.Dispose() }
    }
} finally { $image.Dispose(); $icon.Dispose() }
$out = Join-Path $dist $fileName
& $tool.FullName pack /d $stage /p $out /o
if ($LASTEXITCODE -ne 0) { throw 'MSIX validation or packaging failed.' }
$unpacked = "$stage-verified"
& $tool.FullName unpack /p $out /d $unpacked /o
if ($LASTEXITCODE -ne 0) { throw 'MSIX extraction failed.' }
foreach ($file in Get-ChildItem -LiteralPath $stage -Recurse -File) {
    $relative = [IO.Path]::GetRelativePath($stage, $file.FullName)
    if ($relative -eq 'AppxManifest.xml') { continue }
    if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath (Join-Path $unpacked $relative)).Hash) {
        throw "MSIX payload mismatch in $relative"
    }
}
[xml]$check = Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $unpacked 'AppxManifest.xml')
foreach ($key in 'Name','Publisher','Version','ProcessorArchitecture') {
    if ($check.Package.Identity.GetAttribute($key) -cne $package.Identity.GetAttribute($key)) { throw "Identity mismatch in $key" }
}
Write-Host "Verified unsigned package $out"
