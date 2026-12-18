param(
    [string]$Python = "python",
    [string]$Destination = (Join-Path $PSScriptRoot "release"),
    [switch]$SkipFrontend
)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (-not $SkipFrontend) {
        npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    }
    $build = Join-Path $PSScriptRoot ".build"
    New-Item -Type Directory -Force -Path $build | Out-Null
    $arguments = @(
      '--noconfirm', '--name', 'FileMind', '--onefile', '--windowed', '--noupx',
      '--icon', "$PSScriptRoot\dist\FileMind.ico", '--workpath', $build, '--specpath', $build, '--distpath', $Destination,
      '--add-data', "$PSScriptRoot\dist;dist", '--add-data', "$PSScriptRoot\examples;examples",
      '--add-data', "$PSScriptRoot\LICENSE;.", '--add-data', "$PSScriptRoot\THIRD-PARTY-NOTICES.txt;.",
      '--collect-data', 'webview',
      "$PSScriptRoot\desktop.py"
    )
    & $Python -m PyInstaller @arguments
    if ($LASTEXITCODE -ne 0) { throw "Desktop build failed" }
} finally {
    Pop-Location
}
