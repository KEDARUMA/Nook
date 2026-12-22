#Requires -Version 7.2
[CmdletBinding()]
param(
    [switch]$Preflight,
    [string]$TestSid,
    [string]$WorkRoot,
    [string]$ShareName,
    [string]$GitExe
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

# 関数: 外部コマンドの終了コードを呼び出し元へ伝える。
function Invoke-CheckedCommand {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$(Split-Path -Leaf $Executable) が失敗しました (終了コード $LASTEXITCODE)。"
    }
}

# 関数: 現在のアカウントにある Nook の WSL 登録先を返す。
function Get-NookRegistration {
    $registry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    if (Test-Path -LiteralPath $registry) {
        Get-ChildItem -LiteralPath $registry | Get-ItemProperty |
            Where-Object DistributionName -eq 'nook'
    }
}

# 関数: パスがリンクを経由せず、削除対象が実行時に確保した場所か確認する。
function Assert-LocalPath {
    param([string]$Path)
    for ($entry = Get-Item -LiteralPath $Path -Force; $null -ne $entry; $entry = $entry.Parent) {
        if ($entry -isnot [IO.DirectoryInfo] -or $entry.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
            throw "通常のディレクトリではありません: $($entry.FullName)"
        }
    }
}

# 関数: 照合済みの作業領域で、読み取り専用の Git ファイルも回収する。
function Remove-TestDirectory {
    param([string]$Path)
    Assert-LocalPath $Path
    $entries = Get-ChildItem -LiteralPath $Path -Force -Recurse
    foreach ($entry in $entries) {
        if ($entry.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
            if ($entry -is [IO.DirectoryInfo]) {
                [IO.Directory]::Delete($entry.FullName)
            } else {
                [IO.File]::Delete($entry.FullName)
            }
        } elseif ($entry -is [IO.FileInfo] -and $entry.IsReadOnly) {
            $entry.IsReadOnly = $false
        }
    }
    [IO.Directory]::Delete($Path, $true)
}

# 関数: テスト領域のアクセス権を作業者、管理者、SYSTEM に限定する。
function Grant-TestAccess {
    param([string]$Path, [Security.Principal.SecurityIdentifier]$Sid, [string]$Rights)
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($account in @('S-1-5-18', 'S-1-5-32-544', $Sid.Value)) {
        $access = 'FullControl'
        if ($account -eq $Sid.Value) { $access = $Rights }
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($account),
            $access, 'ContainerInherit,ObjectInherit', 'None', 'Allow'
        )
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}

# 関数: 現行環境と共用する GPU と Windows の空きメモリを確認する。
function Assert-FreeMemory {
    param([int]$MinimumHostMemoryMiB)
    $minimumGpuMemoryMiB = 4096
    $availableMemoryMiB = [math]::Floor((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1KB)
    $gpuMemory = @(Invoke-CheckedCommand nvidia-smi.exe @('--query-gpu=memory.free', '--format=csv,noheader,nounits'))
    $availableGpuMemoryMiB = ($gpuMemory | ForEach-Object { [int]$_.Trim() } | Measure-Object -Minimum).Minimum
    if ($availableGpuMemoryMiB -lt $minimumGpuMemoryMiB -or $availableMemoryMiB -lt $MinimumHostMemoryMiB) {
        throw "現行環境の負荷を避けるため停止しました。空き VRAM: $availableGpuMemoryMiB/$minimumGpuMemoryMiB MiB、空き RAM: $availableMemoryMiB/$MinimumHostMemoryMiB MiB。"
    }
}

# 関数: 同梱サンプルを同期し、テスト用 WSL 内から画面と検索を検証する。
function Test-FileManager {
    param([string]$Clone)
    # 定数: Windows 側への転送を無効にしたテスト用ポート。
    $port = 18766
    $startScript = Join-Path $Clone 'scripts\start-file-manager.ps1'
    $server = Start-Process -FilePath (Join-Path $PSHOME 'pwsh.exe') -PassThru -WindowStyle Hidden `
        -ArgumentList "-NoProfile -NonInteractive -File `"$startScript`" -Port $port" `
        -RedirectStandardOutput (Join-Path $WorkRoot 'server.stdout.log') `
        -RedirectStandardError (Join-Path $WorkRoot 'server.stderr.log')
    try {
        $probe = @'
import json
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = f"http://127.0.0.1:{sys.argv[1]}"
for attempt in range(60):
    try:
        with urlopen(base + "/", timeout=2) as response:
            if not response.headers.get_content_type() == "text/html" or b"Nook" not in response.read():
                raise RuntimeError("The response was not the Nook page")
        break
    except (URLError, TimeoutError):
        time.sleep(1)
else:
    raise RuntimeError("The file manager did not start")

with urlopen(Request(base + "/api/sync", method="POST"), timeout=10) as response:
    json.load(response)
deadline = time.monotonic() + 600
while time.monotonic() < deadline:
    with urlopen(base + "/api/sync", timeout=10) as response:
        state = json.load(response)
    if not state["running"]:
        if state["error"] or state["result"] is None:
            raise RuntimeError(f"Sync failed: {state}")
        break
    time.sleep(2)
else:
    raise RuntimeError("Sync did not finish in 10 minutes")

with urlopen(base + "/api/search/name?q=beach.jpg", timeout=10) as response:
    entries = json.load(response)["entries"]
if not any(entry["name"] == "beach.jpg" for entry in entries):
    raise RuntimeError(f"Sample file not found: {entries}")
print("File manager page, sample sync, and filename search passed")
'@
        $probe | & wsl.exe --distribution nook --user nook --exec /home/nook/runtime/.venv/bin/python - $port
        if ($LASTEXITCODE -ne 0) { throw 'ファイルマネージャーの検証に失敗しました。' }
    } finally {
        if (-not $server.HasExited) { $server.Kill() }
        $server.WaitForExit()
        Get-Content -LiteralPath (Join-Path $WorkRoot 'server.stdout.log'), (Join-Path $WorkRoot 'server.stderr.log')
    }
}

# 関数: テストユーザーとして公開版をクローンし、今回登録した WSL を回収する。
function Invoke-TestWorker {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($identity.User.Value -ne $TestSid -or @(Get-NookRegistration).Count -ne 0) {
        throw 'テストユーザーの SID または WSL の初期状態が一致しません。'
    }

    $clone = Join-Path $WorkRoot 'Nook'
    $expectedDistroPath = Join-Path $clone '.wsl\nook'
    $profileKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$TestSid"
    $profilePath = (Get-ItemProperty -LiteralPath $profileKey).ProfileImagePath
    $env:USERPROFILE = [Environment]::ExpandEnvironmentVariables($profilePath)
    $wslConfig = Join-Path $env:USERPROFILE '.wslconfig'

    try {
        Assert-LocalPath $env:USERPROFILE
        if (Test-Path -LiteralPath $wslConfig) { throw '新規プロファイルに .wslconfig が既に存在します。' }
        Set-Content -LiteralPath $wslConfig -Encoding ascii -Value '[wsl2]', 'networkingMode=nat', 'localhostForwarding=false'

        Get-ChildItem Env:GIT_* | Remove-Item
        $env:GIT_CONFIG_NOSYSTEM = '1'
        $env:GIT_CONFIG_GLOBAL = 'NUL'
        $env:GIT_TERMINAL_PROMPT = '0'
        Invoke-CheckedCommand $GitExe @('clone', '--branch', 'main', 'https://github.com/KEDARUMA/Nook.git', $clone)
        Assert-LocalPath $clone
        Invoke-CheckedCommand $GitExe @('-C', $clone, 'rev-parse', 'HEAD')

        $sharePath = "\\localhost\$ShareName"
        $mount = '/mnt/nook-clone-samples'
        Copy-Item -LiteralPath (Join-Path $clone 'data\rag-test-data') -Destination $sharePath -Recurse
        if (-not (Test-Path -LiteralPath "$sharePath\rag-test-data\beach.jpg" -PathType Leaf)) {
            throw 'テストユーザーから一時共有上のサンプルを確認できません。'
        }
        if (Test-Path -LiteralPath (Join-Path $clone 'nook.config.example.json')) {
            [ordered]@{
                STORAGE_CONNECTIONS = @([ordered]@{
                    kind = 'smb'
                    source = "//localhost/$ShareName"
                    mount = $mount
                    roots = @('rag-test-data')
                })
            } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $clone 'nook.config.json') -Encoding utf8
        } else {
            Copy-Item -LiteralPath (Join-Path $clone '.env.example') -Destination (Join-Path $clone '.env')
            Add-Content -LiteralPath (Join-Path $clone '.env') -Encoding ascii -Value @(
                '', "SHARE_DEVICES=//localhost/$ShareName", "SHARE_MOUNTS=$mount",
                "SEARCH_ROOTS=$mount/rag-test-data", "EXPLORER_ROOTS=$mount/rag-test-data"
            )
        }
        & (Join-Path $clone 'scripts\recreate.ps1')
        Assert-FreeMemory 4096
        $wslClone = '/mnt/' + $clone.Substring(0, 1).ToLowerInvariant() + '/' + $clone.Substring(3).Replace('\', '/')
        Invoke-CheckedCommand wsl.exe @(
            '--distribution', 'nook', '--cd', $wslClone, '--user', 'nook', '--exec',
            '/home/nook/runtime/.venv/bin/python', 'scripts/smoke-test.py'
        )
        Test-FileManager $clone
    } finally {
        $registrations = @(Get-NookRegistration)
        if ($registrations.Count -gt 0) {
            $registeredPath = ([string]$registrations[0].BasePath).TrimEnd('\') -replace '^\\\\\?\\', ''
            if ($registrations.Count -ne 1 -or $registeredPath -ne $expectedDistroPath) {
                throw "WSL の登録先が一致しません。削除を停止しました: $registeredPath"
            }
            Assert-LocalPath $expectedDistroPath
            Invoke-CheckedCommand wsl.exe @('--unregister', 'nook')
            if (@(Get-NookRegistration).Count -ne 0) { throw 'テスト用 WSL の登録が残っています。' }
        }
        Write-Output "NOOK_WSL_CLEAN $TestSid"
    }
}

if ($TestSid) {
    Invoke-TestWorker
    exit 0
}

# 新規 WSL を起動する余裕があることを作成前に確認する。
Assert-FreeMemory 8192
Invoke-CheckedCommand wsl.exe @('--version') | Out-Null
foreach ($service in Get-Service LanmanServer, seclogon) {
    if ($service.Status -ne 'Running') { throw "必要な Windows サービスが停止しています: $($service.Name)" }
}
$GitExe = (Get-Command git.exe -CommandType Application | Select-Object -First 1).Source
if ($Preflight) {
    Write-Output 'ハードウェアとサービスの事前確認が完了しました。'
    exit 0
}

$operator = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $operator.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'アカウントと SMB 共有を作成するため、管理者権限の PowerShell で実行してください。'
}

# 定数: 実行ごとに生成するアカウント名、共有名、作業領域とログ保存先。
$runId = [guid]::NewGuid().ToString('N').Substring(0, 12)
$userName = "NookT-$runId"
$ShareName = "$userName`$"
$runRoot = Join-Path $env:ProgramData $userName
$WorkRoot = Join-Path $runRoot 'work'
$shareDirectory = Join-Path $WorkRoot 'samples'
$outputRoot = Join-Path (Split-Path -Parent $PSScriptRoot) 'output'
$logDirectory = Join-Path $outputRoot "clone-test-$runId"
$stdout = Join-Path $logDirectory 'stdout.log'
$stderr = Join-Path $logDirectory 'stderr.log'

Assert-LocalPath $env:ProgramData
Assert-LocalPath $outputRoot
if ((Test-Path -LiteralPath $runRoot) -or (Test-Path -LiteralPath $logDirectory) -or
    (Get-LocalUser | Where-Object Name -eq $userName) -or (Get-SmbShare | Where-Object Name -eq $ShareName)) {
    throw 'テスト用の名前が既に使われています。'
}
New-Item -ItemType Directory -Path $logDirectory | Out-Null
Write-Host "ログ保存先: $logDirectory"

$testUser = $null
$share = $null
$createdRoot = $false
$worker = $null
$password = ConvertTo-SecureString ("Aa1!" + [guid]::NewGuid().ToString('N')) -AsPlainText -Force
try {
    $testUser = New-LocalUser -Name $userName -Password $password -Description 'Nook clean-clone test' `
        -AccountExpires (Get-Date).AddDays(1)
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $testUser
    $TestSid = $testUser.SID.Value
    New-Item -ItemType Directory -Path $runRoot | Out-Null
    $createdRoot = $true
    Grant-TestAccess $runRoot $testUser.SID 'ReadAndExecute'
    New-Item -ItemType Directory -Path $WorkRoot, $shareDirectory | Out-Null
    Grant-TestAccess $WorkRoot $testUser.SID 'Modify'
    $workerScript = Join-Path $runRoot 'test-clean-clone.ps1'
    Copy-Item -LiteralPath $PSCommandPath -Destination $workerScript
    $localAccount = "$env:COMPUTERNAME\$userName"
    $share = New-SmbShare -Name $ShareName -Path $shareDirectory -ChangeAccess $localAccount -Temporary
    $credential = [pscredential]::new($localAccount, $password)
    $arguments = "-NoProfile -NonInteractive -File `"$workerScript`" -TestSid $TestSid -WorkRoot `"$WorkRoot`" -ShareName `"$ShareName`" -GitExe `"$GitExe`""
    $worker = Start-Process -FilePath (Join-Path $PSHOME 'pwsh.exe') -ArgumentList $arguments `
        -Credential $credential -LoadUserProfile -UseNewEnvironment -WorkingDirectory $WorkRoot `
        -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    $worker.WaitForExit()
    if ($worker.ExitCode -ne 0) { throw "クローン直後の動作確認に失敗しました。$stderr を参照してください。" }
} finally {
    $password.Dispose()
    if ($worker -and (-not $worker.HasExited -or -not (Select-String -LiteralPath $stdout -SimpleMatch "NOOK_WSL_CLEAN $TestSid"))) {
        throw "WSL の回収を確認できません。作業領域とアカウントを保持しました: $runRoot ($userName)"
    }
    if ($share) {
        $registeredShare = Get-SmbShare | Where-Object Name -eq $ShareName
        if (@($registeredShare).Count -ne 1 -or $registeredShare.Path -ne $shareDirectory) {
            throw "SMB 共有の名前または登録先が一致しません: $ShareName"
        }
        Assert-LocalPath $shareDirectory
        Remove-SmbShare -InputObject $registeredShare -Force -Confirm:$false
    }
    if ($testUser) {
        $registeredUser = Get-LocalUser -SID $testUser.SID
        if ($registeredUser.Name -ne $userName) { throw "アカウントの名前と SID が一致しません: $TestSid" }
        $profile = Get-CimInstance Win32_UserProfile -Filter "SID='$TestSid'"
        $deadline = [DateTime]::UtcNow.AddSeconds(15)
        while ($profile.Loaded -and [DateTime]::UtcNow -lt $deadline) {
            Start-Sleep -Seconds 1
            $profile = Get-CimInstance Win32_UserProfile -Filter "SID='$TestSid'"
        }
        if ($profile) {
            if ($profile.Special -or $profile.Loaded) { throw "プロファイルを削除できません: $($profile.LocalPath)" }
            Assert-LocalPath $profile.LocalPath
            Remove-CimInstance -InputObject $profile
        }
        Remove-LocalUser -SID $testUser.SID -Confirm:$false
    }
    if ($createdRoot) {
        $expectedRoot = Join-Path (Get-Item -LiteralPath $env:ProgramData -Force).FullName $userName
        if ((Get-Item -LiteralPath $runRoot -Force).FullName -ne $expectedRoot) { throw '作業領域の削除先が一致しません。' }
        Remove-TestDirectory $expectedRoot
    }
    Write-Host 'テスト用アカウント、WSL、共有、作業領域の後片付けが完了しました。'
}
Write-Host 'クローン直後の動作確認に成功しました。'
