$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$stageDir = Join-Path $PSScriptRoot "lambda-package"
$zipPath = Join-Path $PSScriptRoot "lambda/incident-handler.zip"

if (Test-Path $stageDir) {
    Remove-Item -Recurse -Force $stageDir
}

New-Item -ItemType Directory -Force $stageDir | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "lambda/incident_handler.py") -Destination $stageDir
Copy-Item -Path (Join-Path $PSScriptRoot "diagnosis-cache.json") -Destination $stageDir

Compress-Archive -Path (Join-Path $stageDir "*") -DestinationPath $zipPath -Force
Remove-Item -Recurse -Force $stageDir

Write-Host "Packaged $zipPath"
