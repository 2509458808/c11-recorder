param([string]$BuildToolsPath = "$PSScriptRoot/android/build-tools/android-15")
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path "$PSScriptRoot/android" | Out-Null
if (!(Test-Path -LiteralPath "$PSScriptRoot/android/android-35/android.jar")) {
 & curl.exe -f -L --retry 2 -o "$PSScriptRoot/android/platform.zip" https://dl.google.com/android/repository/platform-35_r02.zip
 if ($LASTEXITCODE -ne 0) { throw 'Platform download failed' }
 Expand-Archive -LiteralPath "$PSScriptRoot/android/platform.zip" -DestinationPath "$PSScriptRoot/android" -Force
}
Write-Output 'Install Android build-tools 35.0.1 using Android SDK Manager, then pass that directory to build.ps1 -BuildToolsPath.'
& python -m pip install androguard
