param(
 [string]$BuildToolsPath = '',
 [string]$AndroidJar = ""
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskSdkRoot = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } elseif ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $PSScriptRoot 'tools/android' }
if (!$BuildToolsPath) { $BuildToolsPath = Join-Path $taskSdkRoot 'build-tools/35.0.1' }
if (!$AndroidJar) {
 $AndroidJar = Join-Path $taskSdkRoot 'platforms/android-35/android.jar'
 if (!(Test-Path -LiteralPath $AndroidJar)) { $AndroidJar = Join-Path $taskSdkRoot 'android-35/android.jar' }
}
& python tools/check_native_assets.py
if ($LASTEXITCODE -ne 0) { throw 'External native dependencies are missing or incompatible. See docs/NATIVE_DEPENDENCIES.md.' }
if (!(Test-Path -LiteralPath $AndroidJar)) { throw 'Missing Android platform android.jar. Run tools/bootstrap.ps1 or pass -AndroidJar.' }
foreach ($tool in @('aapt2.exe','d8.bat','zipalign.exe','apksigner.bat')) {
 if (!(Test-Path -LiteralPath (Join-Path $BuildToolsPath $tool))) { throw "Missing $tool in BuildToolsPath" }
}
New-Item -ItemType Directory -Force -Path build/classes,build/dex,dist,private | Out-Null
$sources = @(Get-ChildItem -LiteralPath app/src -Recurse -Filter '*.java' | ForEach-Object FullName)
$sourceArgs = @('-encoding','UTF-8','-source','8','-target','8','-classpath',$AndroidJar,'-d','build/classes') + $sources
& javac @sourceArgs
if ($LASTEXITCODE -ne 0) { throw 'Java compilation failed' }
& jar cf build/classes.jar -C build/classes .
if ($LASTEXITCODE -ne 0) { throw 'Class jar failed' }
& (Join-Path $BuildToolsPath 'd8.bat') --min-api 28 --lib $AndroidJar --output build/dex build/classes.jar
if ($LASTEXITCODE -ne 0) { throw 'DEX compilation failed' }
& (Join-Path $BuildToolsPath 'aapt2.exe') link -o build/resources.apk --manifest app/AndroidManifest.xml -I $AndroidJar --min-sdk-version 28 --target-sdk-version 28
if ($LASTEXITCODE -ne 0) { throw 'Manifest packaging failed' }
& python tools/package_apk.py
if ($LASTEXITCODE -ne 0) { throw 'APK packaging failed' }
& (Join-Path $BuildToolsPath 'zipalign.exe') -f -p 4 build/unsigned.apk build/aligned.apk
if ($LASTEXITCODE -ne 0) { throw 'APK alignment failed' }
if (!(Test-Path -LiteralPath private/signing.p12)) {
 & python -c "import secrets,pathlib; pathlib.Path('private/signing-password.txt').write_text(secrets.token_urlsafe(48),encoding='ascii')"
 & keytool -genkeypair -keystore private/signing.p12 -storetype PKCS12 -storepass:file private/signing-password.txt -alias personal-c11 -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=Personal C11 Recorder'
 if ($LASTEXITCODE -ne 0) { throw 'Signing key generation failed' }
}
& (Join-Path $BuildToolsPath 'apksigner.bat') sign --v4-signing-enabled false --ks private/signing.p12 --ks-key-alias personal-c11 --ks-pass file:private/signing-password.txt --out dist/c11-personal-0.1.9.apk build/aligned.apk
if ($LASTEXITCODE -ne 0) { throw 'APK signing failed' }
& (Join-Path $BuildToolsPath 'apksigner.bat') verify --verbose dist/c11-personal-0.1.9.apk
if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed' }
& python tools/verify_apk.py
if ($LASTEXITCODE -ne 0) { throw 'APK content verification failed' }
Get-FileHash -Algorithm SHA256 -LiteralPath dist/c11-personal-0.1.9.apk | Select-Object Hash,Path
