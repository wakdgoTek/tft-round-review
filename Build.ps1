param(
    [string]$Python = 'python',
    [string]$OutDir = (Join-Path $PSScriptRoot 'dist'),
    [string]$WorkDir = (Join-Path $PSScriptRoot 'build')
)

$ErrorActionPreference = 'Stop'
$OutDir = [System.IO.Path]::GetFullPath($OutDir)
$WorkDir = [System.IO.Path]::GetFullPath($WorkDir)

Push-Location -LiteralPath $PSScriptRoot
try {
    & $Python -c "import platform,sys; assert sys.platform == 'win32' and platform.machine().upper() == 'AMD64' and sys.maxsize > 2**32, 'Use Windows x64 Python'"
    if ($LASTEXITCODE -ne 0) { throw 'Windows x64 Python is required.' }

    $bundle = @('index.html', 'style.css', 'review-mascot.webp', 'ui.js', 'battle.js', 'lab.js', 'app-update.js', 'recording.js', 'hub.js', 'demo.json', 'catalog.json', 'armory.json', 'TFT-Round-Review.ico', 'VERSION')
    $arguments = @('--noconfirm', '--clean', '--onefile', '--windowed', '--noupx', '--name', 'TFT-Round-Review',
        '--collect-submodules', 'winrt',
        '--icon', (Join-Path $PSScriptRoot 'TFT-Round-Review.ico'), '--distpath', $OutDir, '--workpath', $WorkDir, '--specpath', $WorkDir)
    foreach ($file in $bundle) { $arguments += @('--add-data', "$(Join-Path $PSScriptRoot $file):.") }
    & $Python -m PyInstaller @arguments (Join-Path $PSScriptRoot 'desktop.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed to build the application.' }

    $binary = Join-Path $OutDir 'TFT-Round-Review.exe'
    $version = (Get-Content -Raw VERSION).Trim()
    $verification = Start-Process -FilePath $binary -ArgumentList @('--smoke-test', '--expected-version', $version) -PassThru -Wait -WindowStyle Hidden
    if ($verification.ExitCode -ne 0) { throw "EXE smoke test failed with exit code $($verification.ExitCode)." }

    $hash = (Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash.ToLowerInvariant()
    [System.IO.File]::WriteAllText((Join-Path $OutDir 'SHA256SUMS.txt'), "$hash  TFT-Round-Review.exe`n", [System.Text.Encoding]::ASCII)

    $pythonHome = (& $Python -c 'import sys; print(sys.base_prefix)').Trim()
    $licenses = @(
        (Join-Path $pythonHome 'LICENSE.txt'),
        (Join-Path $pythonHome 'tcl/tk8.6/license.terms')
    )
    $licenseText = foreach ($license in $licenses) {
        if (Test-Path -LiteralPath $license -PathType Leaf) { Get-Content -Raw -LiteralPath $license }
    }
    $packageLicenses = & $Python -c "from importlib import metadata; names=('windows-capture','numpy','opencv-python','pillow','winrt-runtime','winrt-Windows.Foundation','winrt-Windows.Globalization','winrt-Windows.Graphics.Imaging','winrt-Windows.Media.Ocr','winrt-Windows.Storage.Streams'); [print(d.locate_file(f)) for n in names for d in (metadata.distribution(n),) for f in (d.files or ()) if '.dist-info/licenses/' in str(f) and d.locate_file(f).is_file()]"
    foreach ($license in $packageLicenses) { $licenseText += Get-Content -Raw -LiteralPath $license }
    [System.IO.File]::WriteAllText((Join-Path $OutDir 'RUNTIME-LICENSES.txt'), ($licenseText -join "`n`n"), [System.Text.Encoding]::UTF8)
    Write-Host "Verified Windows x64 build: $binary"
} finally {
    Pop-Location
}
