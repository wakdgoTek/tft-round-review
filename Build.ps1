param(
    [string]$Python = 'python',
    [string]$OutDir = (Join-Path $PSScriptRoot 'dist'),
    [string]$WorkDir = (Join-Path $PSScriptRoot 'build'),
    [switch]$Installer,
    [ValidatePattern('^[a-fA-F0-9]{40}$')][string]$SigningThumbprint,
    [uri]$TimestampUrl
)

$ErrorActionPreference = 'Stop'
$OutDir = [System.IO.Path]::GetFullPath($OutDir)
$WorkDir = [System.IO.Path]::GetFullPath($WorkDir)

# Opt in with a code-signing certificate in the builder's CurrentUser store.
# Never export private key material into the source tree or distribution.
if ($PSBoundParameters.ContainsKey('SigningThumbprint') -or $PSBoundParameters.ContainsKey('TimestampUrl')) {
    if (-not $SigningThumbprint -or -not $TimestampUrl -or -not $TimestampUrl.IsAbsoluteUri -or
        $TimestampUrl.Scheme -notin @('http', 'https')) { throw 'Provide both SigningThumbprint and an RFC 3161 TimestampUrl.' }
    $certificate = Get-ChildItem -Path Cert:\CurrentUser\My -CodeSigningCert |
        Where-Object { $_.Thumbprint -eq $SigningThumbprint -and $_.HasPrivateKey }
    if (-not $certificate -or -not $certificate.Verify()) { throw 'Valid trusted signing certificate with private key required.' }
    $signTool = (Get-Command signtool.exe -CommandType Application -ErrorAction Stop).Source
}

function Set-HexNoteSignature([string]$FilePath) {
    if (-not $SigningThumbprint) { return }
    & $signTool sign /sha1 $SigningThumbprint /fd SHA256 /tr $TimestampUrl.AbsoluteUri /td SHA256 $FilePath
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode signing or timestamping failed.' }
    & $signTool verify /pa /all /tw $FilePath
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode verification failed.' }
    $signature = Get-AuthenticodeSignature -LiteralPath $FilePath
    if ($signature.Status -ne 'Valid' -or -not $signature.TimeStamperCertificate -or
        $signature.SignerCertificate.Thumbprint -ne $SigningThumbprint) { throw 'Unexpected signer or timestamp.' }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    & $Python -c "import platform,sys; assert sys.platform == 'win32' and platform.machine().upper() == 'AMD64' and sys.maxsize > 2**32, 'Use Windows x64 Python'"
    if ($LASTEXITCODE -ne 0) { throw 'Windows x64 Python is required.' }

    $version = (Get-Content -Raw VERSION).Trim()
    if ($version -cnotmatch '^(0|[1-9][0-9]{0,4})(\.(0|[1-9][0-9]{0,4})){2}$' -or
        ($version.Split('.') | Where-Object { [int]$_ -gt 65535 })) {
        throw 'VERSION must contain three Windows version numbers from 0 to 65535.'
    }
    $null = New-Item -ItemType Directory -Path $WorkDir -Force
    $versionFile = Join-Path $WorkDir 'hexnote-version.txt'
    $numbers = $version.Replace('.', ',') + ',0'
    $resource = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($numbers), prodvers=($numbers), mask=63, flags=0,
                    OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', 'HexNote'),
    StringStruct('CompanyName', 'wakdgoTek'),
    StringStruct('FileDescription', 'HexNote Windows Desktop'),
    StringStruct('OriginalFilename', 'TFT-Round-Review.exe'),
    StringStruct('FileVersion', '$version'),
    StringStruct('ProductVersion', '$version')
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@
    [IO.File]::WriteAllText($versionFile, $resource, [Text.Encoding]::ASCII)
    & $Python (Join-Path $PSScriptRoot 'overlay_portraits.py')
    if ($LASTEXITCODE -ne 0) { throw 'Could not prepare deck guide portraits.' }
    $bundle = @('index.html', 'hexnote-core.js', 'style.css', 'review-mascot.webp', 'ui.js', 'review-board.js', 'match-summary.js', 'lesson-guide.js', 'lesson-guide.css', 'review-board.css', 'battle-set19.js', 'battle-items19.js', 'battle.js', 'trial-review.js', 'planner19.js', 'deck-code.js', 'deck-library.js', 'deck-study.js', 'battle-study.js', 'battle-coach.js', 'deck-worker.js', 'deck-library.css', 'lab.js', 'experiment-demo.json', 'experiment-core.js', 'experiment-worker.js', 'experiment.js', 'experiment.css', 'advice.js', 'item-signatures.json', 'trait-signatures.json', 'augment-signatures.json', 'pose-weights.json', 'silhouette-weights.json', 'opponent-weights.json', 'track-weights.json', 'part-weights.json', 'formation-weights.json', 'appearance-weights.json', 'item-icons.zip', 'studio.css', 'studio.js', 'beta-check.js', 'app-update.js', 'recording.js', 'hub.js', 'demo.json', 'catalog.json', 'armory.json', 'overlay-portraits.png', 'TFT-Round-Review.ico', 'VERSION')
    $arguments = @('--noconfirm', '--clean', '--onefile', '--windowed', '--noupx', '--name', 'TFT-Round-Review',
        '--collect-submodules', 'winrt', '--version-file', $versionFile,
        '--icon', (Join-Path $PSScriptRoot 'TFT-Round-Review.ico'), '--distpath', $OutDir, '--workpath', $WorkDir, '--specpath', $WorkDir)
    foreach ($file in $bundle) { $arguments += @('--add-data', "$(Join-Path $PSScriptRoot $file):.") }
    $watcher = Join-Path $WorkDir 'HexNoteWatcher.exe'
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    & $compiler /nologo /target:winexe /optimize+ "/out:$watcher" (Join-Path $PSScriptRoot 'TftWatcher.cs')
    if ($LASTEXITCODE -ne 0) { throw 'TFT launcher compilation failed.' }
    Set-HexNoteSignature $watcher
    $arguments += @('--add-data', "$($watcher):.")
    & $Python -m PyInstaller @arguments (Join-Path $PSScriptRoot 'desktop.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed to build the application.' }

    $binary = Join-Path $OutDir 'TFT-Round-Review.exe'
    Set-HexNoteSignature $binary
    $verification = Start-Process -FilePath $binary -ArgumentList @('--smoke-test', '--expected-version', $version) -PassThru -Wait -WindowStyle Hidden
    if ($verification.ExitCode -ne 0) { throw "EXE smoke test failed with exit code $($verification.ExitCode)." }

    $pythonHome = (& $Python -c 'import sys; print(sys.base_prefix)').Trim()
    $licenses = @(
        (Join-Path $pythonHome 'LICENSE.txt'),
        (Join-Path $pythonHome 'tcl/tk8.6/license.terms')
    )
    $licenseText = foreach ($license in $licenses) {
        if (Test-Path -LiteralPath $license -PathType Leaf) { Get-Content -Raw -LiteralPath $license }
    }
    $packageLicenses = & $Python -c "from importlib import metadata; names=('windows-capture','numpy','opencv-python','pillow','winrt-runtime','winrt-Windows.Foundation','winrt-Windows.Globalization','winrt-Windows.Graphics.Imaging','winrt-Windows.Media.Ocr','winrt-Windows.Storage.Streams','pywebview','pythonnet','clr_loader','cffi','pycparser','bottle','proxy_tools'); [print(d.locate_file(f)) for n in names for d in (metadata.distribution(n),) for f in (d.files or ()) if '.dist-info/licenses/' in str(f) or ('.dist-info/' in str(f) and f.name.lower().startswith(('license','copying','notice')))]"
    foreach ($license in $packageLicenses) { $licenseText += Get-Content -Raw -LiteralPath $license }
    [System.IO.File]::WriteAllText((Join-Path $OutDir 'RUNTIME-LICENSES.txt'), ($licenseText -join "`n`n"), [System.Text.Encoding]::UTF8)
    $artifacts = @($binary)
    if ($Installer) {
        $compiler = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
        if (-not $compiler) {
            $compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe'
        }
        if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Inno Setup 6 is required to build the installer.' }
        & $compiler "/DAppVersion=$version" "/DBuildDir=$OutDir" "/O$OutDir" (Join-Path $PSScriptRoot 'Setup.iss')
        if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed to build the installer.' }
        $setupFile = Join-Path $OutDir 'TFT-Round-Review-Setup.exe'
        Set-HexNoteSignature $setupFile
        # Preserve legacy download links. Both names must be byte-identical.
        $branded = Join-Path $OutDir 'HexNote-Setup.exe'
        Copy-Item -LiteralPath $setupFile -Destination $branded
        $artifacts += $setupFile
        $artifacts += $branded
    }

    $checksums = foreach ($artifact in $artifacts) {
        $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($artifact)
        # Inno Setup pads its fixed-width string resources with spaces.
        if ($info.ProductName.Trim() -cne 'HexNote' -or $info.ProductVersion.Trim() -cne $version -or
            $info.FileVersion.Trim() -cne $version) {
            throw "Unexpected product name or version in $artifact"
        }
        $hash = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $(Split-Path $artifact -Leaf)"
    }
    [System.IO.File]::WriteAllText((Join-Path $OutDir 'SHA256SUMS.txt'), (($checksums -join "`n") + "`n"), [System.Text.Encoding]::ASCII)
    Write-Host "Verified Windows x64 build: $binary"
} finally {
    Pop-Location
}
