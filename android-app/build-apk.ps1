param(
    [string]$SdkRoot = 'D:\AndroidSDK',
    [string]$JdkRoot = 'C:\Program Files\Eclipse Adoptium\jdk-21.0.12.101-hotspot'
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

function Invoke-Tool([string]$Tool, [string[]]$Argv) {
    $display = @($Tool) + $Argv
    Write-Host ('> ' + (($display | ForEach-Object { '"' + $_ + '"' }) -join ' '))
    & $Tool @Argv | Out-Host
    $code = $LASTEXITCODE
    Write-Host "exit=$code"
    if ($code -ne 0) { throw "Build tool failed ($code): $Tool" }
}

function Assert-NotReparse([string]$Path) {
    if ((Test-Path -LiteralPath $Path) -and
        ((Get-Item -LiteralPath $Path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing to write through a reparse point: $Path"
    }
}

$root = (Get-Item -LiteralPath $PSScriptRoot).FullName
$bt = Join-Path $SdkRoot 'build-tools\34.0.0'
$androidJar = Join-Path $SdkRoot 'platforms\android-34\android.jar'
$aapt = Join-Path $bt 'aapt2.exe'
$zipalign = Join-Path $bt 'zipalign.exe'
$d8 = Join-Path $bt 'd8.bat'
$signer = Join-Path $bt 'apksigner.bat'
$java = Join-Path $JdkRoot 'bin\java.exe'
$javac = Join-Path $JdkRoot 'bin\javac.exe'
$jar = Join-Path $JdkRoot 'bin\jar.exe'
$keytool = Join-Path $JdkRoot 'bin\keytool.exe'
foreach ($tool in @($androidJar,$aapt,$zipalign,$d8,$signer,$java,$javac,$jar,$keytool)) {
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) { throw "Missing: $tool" }
}

$private = Join-Path $root '.local'
$build = Join-Path $root 'build'
$main = Join-Path $root 'app\src\main'
$manifest = Join-Path $main 'AndroidManifest.xml'
$res = Join-Path $main 'res'
$sourceRoot = Join-Path $main 'java'
$config = Join-Path $private 'start-url.txt'
$ks = Join-Path $private 'debug.keystore'
$apk = Join-Path $build 'agybridge-debug.apk'
$gen = Join-Path $build 'gen'
$genJava = Join-Path $gen 'java'
$packageRoot = Join-Path $genJava 'com\kingkiritozed\agybridge'
$pageJava = Join-Path $packageRoot 'StartPage.java'
$id = [Guid]::NewGuid().ToString('N')
$backup = Join-Path $private "agybridge-debug-$id.apk.bak"
$pageBackup = Join-Path $private "StartPage-$id.java.bak"
foreach ($path in @($private,$build,$gen,$genJava,
        (Join-Path $genJava 'com'),(Join-Path $genJava 'com\kingkiritozed'),
        $packageRoot,$config,$ks,$apk,$pageJava)) { Assert-NotReparse $path }

if (-not (Test-Path -LiteralPath $config -PathType Leaf)) { throw 'Missing .local\start-url.txt.' }
$url = [IO.File]::ReadAllText($config).Trim()
# Pin the exact requested URL without storing a second plaintext copy in this script.
$sha = [Security.Cryptography.SHA256]::Create()
try { $urlHash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($url))).Replace('-','') }
finally { $sha.Dispose() }
if ($urlHash -cne '689F43518F86D1ADE1E9CB4EF8A879F214DC569A3063AF5D60FDD292D483CB3C') {
    throw 'Startup URL does not match the expected private build configuration.'
}
Write-Host 'Startup URL: matched the requested value (not displayed).'

$work = Join-Path $build "work-$id"
$resourceJava = Join-Path $work 'resource-java'
$classes = Join-Path $work 'classes'
$dex = Join-Path $work 'dex'
$localTmp = Join-Path $work 'tmp'
$savedTmp = $env:TMP
$savedTemp = $env:TEMP
$savedJavaHome = $env:JAVA_HOME
try {
    foreach ($dir in @($resourceJava,$classes,$dex,$localTmp,$packageRoot)) {
        $null = [IO.Directory]::CreateDirectory($dir)
    }
    $env:TMP = $localTmp
    $env:TEMP = $localTmp
    $env:JAVA_HOME = $JdkRoot

    $pageStage = Join-Path $work 'StartPage.java'
    $escaped = $url.Replace('\','\\').Replace('"','\"')
    [IO.File]::WriteAllText($pageStage,
        ('package com.kingkiritozed.agybridge; final class StartPage { static final String URL = "' +
            $escaped + '"; private StartPage() {} }' + [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
    if ([IO.File]::Exists($pageJava)) { [IO.File]::Replace($pageStage,$pageJava,$pageBackup) }
    else { [IO.File]::Move($pageStage,$pageJava) }

    $resourceZip = Join-Path $work 'resources.zip'
    $baseApk = Join-Path $work 'base.apk'
    $aligned = Join-Path $work 'aligned.apk'
    $signed = Join-Path $work 'signed.apk'
    $classJar = Join-Path $work 'classes.jar'
    $rJava = Join-Path $resourceJava 'com\kingkiritozed\agybridge\R.java'
    Invoke-Tool $aapt @('compile','--dir',$res,'-o',$resourceZip)
    Invoke-Tool $aapt @('link','-I',$androidJar,'--manifest',$manifest,'--java',$resourceJava,'-o',$baseApk,$resourceZip)
    $sources = @(Get-ChildItem -LiteralPath $sourceRoot -Filter '*.java' -File -Recurse |
        Sort-Object FullName | ForEach-Object FullName)
    if (-not $sources.Count) { throw 'No application Java sources found.' }
    Invoke-Tool $javac (@('--release','8','-encoding','UTF-8','-classpath',$androidJar,'-d',$classes) +
        $sources + @($rJava,$pageJava))
    Invoke-Tool $jar @('--create','--file',$classJar,'-C',$classes,'.')
    Invoke-Tool $d8 @('--min-api','23','--lib',$androidJar,'--output',$dex,$classJar)

    $dexFile = Join-Path $dex 'classes.dex'
    if (-not [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes($dexFile)).Contains($url)) {
        throw 'Compiled DEX did not contain the configured startup URL.'
    }
    Write-Host 'DEX startup URL: matched private configuration (not displayed).'
    Invoke-Tool $jar @('--update','--file',$baseApk,'--no-manifest','-C',$dex,'classes.dex')
    Invoke-Tool $zipalign @('4',$baseApk,$aligned)

    if (-not (Test-Path -LiteralPath $ks)) {
        # Conventional Android debug-keystore defaults; not an application credential.
        $ksStage = Join-Path $work 'debug.keystore'
        Invoke-Tool $keytool @('-genkeypair','-keystore',$ksStage,'-storetype','JKS',
            '-storepass','android','-keypass','android','-alias','androiddebugkey',
            '-dname','CN=Android Debug,O=Android,C=US','-keyalg','RSA','-keysize','2048',
            '-validity','10000','-noprompt')
        [IO.File]::Move($ksStage,$ks)
    }
    Invoke-Tool $signer @('sign','--ks',$ks,'--ks-key-alias','androiddebugkey',
        '--ks-pass','pass:android','--key-pass','pass:android','--v4-signing-enabled','false','--out',$signed,$aligned)
    $hadApk = [IO.File]::Exists($apk)
    if ($hadApk) { [IO.File]::Replace($signed,$apk,$backup) }
    else { [IO.File]::Move($signed,$apk) }
    try {
        Invoke-Tool $aapt @('dump','badging',$apk)
        Invoke-Tool $aapt @('dump','xmltree','--file','AndroidManifest.xml',$apk)
        Invoke-Tool $zipalign @('-c','4',$apk)
        Invoke-Tool $signer @('verify','--verbose',$apk)
    } catch {
        if ($hadApk) { [IO.File]::Replace($backup,$apk,[NullString]::Value) }
        else { [IO.File]::Delete($apk) }
        throw
    }
    $size = (Get-Item -LiteralPath $apk).Length
    Write-Host "APK: $apk ($size bytes)"
} finally {
    $env:TMP = $savedTmp
    $env:TEMP = $savedTemp
    $env:JAVA_HOME = $savedJavaHome
    if (Test-Path -LiteralPath $work) {
        $resolvedBuild = (Resolve-Path -LiteralPath $build).ProviderPath
        $resolved = (Resolve-Path -LiteralPath $work).ProviderPath
        $expected = Join-Path $resolvedBuild "work-$id"
        if (-not [string]::Equals($resolved,$expected,[StringComparison]::OrdinalIgnoreCase)) {
            throw 'Refusing to remove scratch files: path is not the expected build work directory.'
        }
        Assert-NotReparse $build
        Assert-NotReparse $resolved
        Remove-Item -LiteralPath $resolved -Recurse -Force
        Write-Host "Removed: $resolved"
    }
}
