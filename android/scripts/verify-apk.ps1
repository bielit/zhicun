[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Apk,
    [ValidateSet('arm64','universal')][string]$Abi = 'arm64'
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$workspace = Split-Path -Parent $project
$product = Get-Content -LiteralPath (Join-Path $workspace 'version.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($product.version -isnot [string] -or $product.version -notmatch '\A[0-9]+\.[0-9]+\.[0-9]+\z' -or
    $product.versionCode -isnot [int] -or $product.versionCode -lt 1) {
    throw 'version.json 中的 version 或 versionCode 无效。'
}
# Certificate SHA-256 of the original signed release APK.
$releaseSigner = 'd7b2b44ece184d894d704fbc15b574ca3d08b29da85bd8e62d18daabc465f89c'
$sdk = $env:ANDROID_HOME
if ([string]::IsNullOrWhiteSpace($sdk)) { $sdk = $env:ANDROID_SDK_ROOT }
if ([string]::IsNullOrWhiteSpace($sdk)) { $sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$tools = Join-Path $sdk 'build-tools\36.1.0'
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-17.0.17'
$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk
$runId = (Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8)
$evidence = Join-Path $project ".local\evidence\$runId"
$reportPath = Join-Path $evidence 'verify-apk.json'
$checks = New-Object 'System.Collections.Generic.List[object]'
$report = [ordered]@{
    runId = $runId; apk = [IO.Path]::GetFileName($Apk); sizeBytes = $null; sha256 = $null
    versionName = $null; versionCode = $null; signerSha256 = $null
    packageName = $null; minSdk = $null; targetSdk = $null; abiMode = $Abi; abis = @(); passed = $false
    checks = $checks; tools = [ordered]@{}
}

function Add-Check([string]$Name, [bool]$Passed, [string]$Detail = '') {
    $checks.Add([pscustomobject]@{ name = $Name; passed = $Passed; detail = $Detail })
}

function Test-ZipExtraFields($Archive) {
    # Commons Compress 1.12 ExtraFieldUtils.register calls Class.newInstance().
    # Check the actual post-R8 DEX, even on devices with Python already unpacked.
    $required = @(
        'AsiExtraField', 'X5455_ExtendedTimestamp', 'X7875_NewUnix', 'JarMarker',
        'UnicodePathExtraField', 'UnicodeCommentExtraField', 'Zip64ExtendedInformationExtraField',
        'X000A_NTFS', 'X0014_X509Certificates', 'X0015_CertificateIdForFile',
        'X0016_CertificateIdForCentralDirectory', 'X0017_StrongEncryptionHeader',
        'X0019_EncryptionRecipientCertificateList'
    )
    $found = @()
    New-Item -ItemType Directory -Path $evidence -Force | Out-Null
    foreach ($entry in $Archive.Entries) {
        if ($entry.FullName -cnotmatch '^classes[0-9]*\.dex$') { continue }
        # Windows dexdump needs a standalone DEX file, not a compressed APK entry.
        $dex = Join-Path $evidence $entry.Name
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dex)
        $process = New-Object System.Diagnostics.Process
        try {
            $process.StartInfo.FileName = Join-Path $tools 'dexdump.exe'
            $process.StartInfo.WorkingDirectory = $evidence
            $process.StartInfo.Arguments = '-e -l xml ' + $entry.Name
            $process.StartInfo.UseShellExecute = $false
            $process.StartInfo.CreateNoWindow = $true
            $process.StartInfo.RedirectStandardOutput = $true
            $null = $process.Start()
            $output = $process.StandardOutput.ReadToEnd()
            $process.WaitForExit()
            if ($process.ExitCode -ne 0) { throw "dexdump 检查 $($entry.Name) 失败。" }
            $api = [xml]$output
            $query = '/api/package[@name="org.apache.commons.compress.archivers.zip"]' +
                '/class[@abstract="false" and @visibility="public"]' +
                '[constructor[@visibility="public" and not(parameter)]]'
            $found += @($api.SelectNodes($query) | ForEach-Object { $_.GetAttribute('name') })
        } finally {
            $process.Dispose()
            Remove-Item -LiteralPath $dex
        }
    }
    $missing = @($required | Where-Object { $_ -cnotin $found })
    Add-Check '解析器解压所需的 ZIP 类及公开无参构造函数' ($missing.Count -eq 0) ($missing -join ', ')
}

function Find-ManifestElements([string]$Tree, [int]$Indent, [string]$Name) {
    $space = ' ' * $Indent
    $child = $space + '  '
    $pattern = "(?m)^${space}E: $Name\s+\(line=[0-9]+\)\r?\n(?:^$child[^\r\n]*\r?\n?)*"
    [regex]::Matches($Tree, $pattern) | ForEach-Object Value
}

function Format-Evidence([string]$Value) {
    foreach ($root in @($Apk, $workspace, $sdk, $env:USERPROFILE)) {
        if (![string]::IsNullOrWhiteSpace($root)) {
            $Value = $Value -replace [regex]::Escape($root), '<path>'
            $Value = $Value -replace [regex]::Escape($root.Replace('\', '/')), '<path>'
        }
    }
    return $Value
}

function Invoke-ApkTool([string]$Name, [string]$Command, [string[]]$ToolArgs) {
    $result = [ordered]@{ file = [IO.Path]::GetFileName($Command); exitCode = $null; stdout = ''; stderr = '' }
    if (!(Test-Path -LiteralPath $Command -PathType Leaf)) {
        $result.stderr = '找不到工具。'
    } else {
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $records = @(& $Command @ToolArgs 2>&1)
            $result.exitCode = $LASTEXITCODE
            $result.stdout = ($records | Where-Object { $_ -isnot [Management.Automation.ErrorRecord] }) -join [Environment]::NewLine
            $result.stderr = ($records | Where-Object { $_ -is [Management.Automation.ErrorRecord] }) -join [Environment]::NewLine
        } catch {
            $result.stderr = $_.Exception.Message
        } finally { $ErrorActionPreference = $previous }
    }
    $stdout = $result.stdout
    $result.stdout = Format-Evidence $result.stdout
    $result.stderr = Format-Evidence $result.stderr
    $report.tools[$Name] = $result
    $detail = if ($null -eq $result.exitCode) { $result.stderr } else { "退出码 $($result.exitCode)" }
    Add-Check $Name ($null -ne $result.exitCode -and $result.exitCode -eq 0) $detail
    return $stdout
}

try {
    $file = Get-Item -LiteralPath $Apk -ErrorAction SilentlyContinue
    $exists = $null -ne $file -and !$file.PSIsContainer
    Add-Check 'APK 文件存在' $exists
    if ($exists) {
        $Apk = $file.FullName
        $report.apk = $file.Name
        $report.sizeBytes = $file.Length
        $report.sha256 = (Get-FileHash -LiteralPath $Apk -Algorithm SHA256).Hash.ToLowerInvariant()
        $signature = Invoke-ApkTool '签名验证' (Join-Path $tools 'apksigner.bat') @('verify','--verbose','--print-certs',$Apk)
        $signers = @([regex]::Matches($signature, '(?m)^Signer #[0-9]+ certificate SHA-256 digest: ([a-fA-F0-9]{64})\r?$') |
            ForEach-Object { $_.Groups[1].Value.ToLowerInvariant() })
        $report.signerSha256 = $signers -join ', '
        $badging = Invoke-ApkTool '读取 APK 信息' (Join-Path $tools 'aapt.exe') @('dump','badging',$Apk)
        $null = Invoke-ApkTool 'ZIP 对齐检查' (Join-Path $tools 'zipalign.exe') @('-c','-P','16','-v','4',$Apk)

        $manifestTree = Invoke-ApkTool '读取合并清单' (Join-Path $tools 'aapt.exe') @('dump','xmltree',$Apk,'AndroidManifest.xml')
        $abis = @('arm64-v8a')
        if ($Abi -eq 'universal') { $abis += @('armeabi-v7a','x86_64','x86') }
        $report.packageName = [regex]::Match($badging, "(?m)^package: name='([^']+)'").Groups[1].Value
        $report.versionName = [regex]::Match($badging, "(?m)^package:[^\r\n]* versionName='([^']*)'").Groups[1].Value
        $report.versionCode = [regex]::Match($badging, "(?m)^package:[^\r\n]* versionCode='([0-9]+)'").Groups[1].Value
        $report.minSdk = [regex]::Match($badging, "(?m)^sdkVersion:'([0-9]+)'").Groups[1].Value
        $report.targetSdk = [regex]::Match($badging, "(?m)^targetSdkVersion:'([0-9]+)'").Groups[1].Value
        $abiLine = [regex]::Match($badging, '(?m)^native-code:[^\r\n]*').Value
        $report.abis = @([regex]::Matches($abiLine, "'([^']+)'") | ForEach-Object { $_.Groups[1].Value })
        Add-Check '应用包名' ($report.packageName -in @('cn.zhicun.app','cn.zhicun.app.debug')) $report.packageName
        Add-Check '应用版本名称' ($report.versionName -ceq $product.version) $report.versionName
        Add-Check '应用版本代码' ($report.versionCode -eq [string]$product.versionCode) $report.versionCode
        if ($report.packageName -eq 'cn.zhicun.app') {
            Add-Check '正式发布仅限 arm64' ($Abi -eq 'arm64') $Abi
            Add-Check '与原发布证书一致' ($signers.Count -eq 1 -and $signers[0] -ceq $releaseSigner) $report.signerSha256
        }
        Add-Check '最低 Android API 33' ($report.minSdk -eq '33') $report.minSdk
        Add-Check '目标 Android API 36' ($report.targetSdk -eq '36') $report.targetSdk
        $exactAbis = $report.abis.Count -eq $abis.Count -and @(Compare-Object $abis $report.abis).Count -eq 0
        Add-Check "ABI 范围（$Abi）" $exactAbis ($report.abis -join ', ')

        $application = @(Find-ManifestElements $manifestTree 4 'application')
        if ($application.Count -ne 1) { throw '清单中缺少唯一的 application 节点。' }
        Add-Check '安装时提取原生库' ($application[0] -match '(?m)^ {6}A: android:extractNativeLibs\(0x[0-9a-f]+\)=\(type 0x12\)0xffffffff\r?$')
        $share = @(Find-ManifestElements $application[0] 6 'activity' | ForEach-Object {
            Find-ManifestElements $_ 8 'intent-filter'
        } | Where-Object {
            $_ -match '(?m)^ {10}E: action[^\r\n]*\r?\n {12}A: android:name\([^)]*\)="android\.intent\.action\.SEND"' -and
            $_ -match '(?m)^ {10}E: category[^\r\n]*\r?\n {12}A: android:name\([^)]*\)="android\.intent\.category\.DEFAULT"' -and
            $_ -match '(?m)^ {10}E: data[^\r\n]*\r?\n {12}A: android:mimeType\([^)]*\)="text/plain"'
        })
        Add-Check 'ACTION_SEND 文本分享入口' ($share.Count -gt 0)
        $service = @(Find-ManifestElements $application[0] 6 'service' | Where-Object {
            $_ -match '(?m)^ {8}A: android:name\([^)]*\)="(?:[^"\r\n]*\.)?MediaTaskService"'
        })
        Add-Check 'MediaTaskService 已注册' ($service.Count -eq 1)

        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($Apk)
        try {
            if ($report.packageName -eq 'cn.zhicun.app') { Test-ZipExtraFields $zip }
            $zipAbis = @($zip.Entries | ForEach-Object {
                if ($_.FullName -match '^lib/([^/]+)/[^/]+') { $Matches[1] }
            } | Sort-Object -Unique)
            $exactZipAbis = $zipAbis.Count -eq $abis.Count -and @(Compare-Object $abis $zipAbis).Count -eq 0
            Add-Check 'ZIP 原生库 ABI 范围' $exactZipAbis ($zipAbis -join ', ')
            $entries = @(
                foreach ($abiName in $abis) {
                    foreach ($lib in @('libpython.so','libffmpeg.so','libffprobe.so','libpython.zip.so','libffmpeg.zip.so')) {
                        "lib/$abiName/$lib"
                    }
                }
                'assets/shiying_shared/contracts/presets.v1.json'
                'assets/shiying_shared/engine/worker.py'
                'assets/shiying_shared/wheels/yt_dlp.whl'
            )
            foreach ($name in $entries) {
                $entry = $zip.GetEntry($name)
                Add-Check $name ($null -ne $entry -and $entry.Length -gt 0)
            }
        } finally { $zip.Dispose() }
    }
} catch {
    Add-Check '验包执行' $false (Format-Evidence $_.Exception.Message)
} finally {
    $failed = @($checks | Where-Object { !$_.passed })
    $report.passed = $failed.Count -eq 0
    New-Item -ItemType Directory -Path $evidence -Force | Out-Null
    $report | ConvertTo-Json -Depth 8 | Out-File -LiteralPath $reportPath -Encoding UTF8
    if ($report.sha256) {
        Write-Host "文件大小：$($report.sizeBytes) 字节"
        Write-Host "SHA-256：$($report.sha256)"
    }
    foreach ($item in $failed) { Write-Host "未通过：$($item.name) $($item.detail)" }
    Write-Host "验包：$($checks.Count - $failed.Count)/$($checks.Count) 项通过"
    Write-Host "报告：.local/evidence/$runId/verify-apk.json"
}
if (!$report.passed) { exit 1 }
exit 0
