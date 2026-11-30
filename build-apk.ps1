$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$toolsRoot = Join-Path $projectRoot ".android-tools"
$jdkRoot = Join-Path $toolsRoot "jdk\jdk-17.0.20.1+1"
$sdkRoot = Join-Path $toolsRoot "sdk"
$pythonRoot = Join-Path $toolsRoot "python310-nuget\tools"

$env:JAVA_HOME = $jdkRoot
$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$env:Path = "$pythonRoot;$env:Path"

$portableGradle = Join-Path $toolsRoot "gradle\gradle-8.9\bin\gradle.bat"
$gradle = if (Test-Path -LiteralPath $portableGradle) { $portableGradle } else { Join-Path $projectRoot "gradlew.bat" }
Push-Location $projectRoot
try {
    & $gradle :app:assembleDebug
} finally {
    Pop-Location
}
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$apk = Join-Path $projectRoot "app\build\outputs\apk\debug\app-debug.apk"
Write-Host "APK: $apk"
