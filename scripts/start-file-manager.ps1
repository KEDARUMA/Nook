[CmdletBinding()]
param(
    [string]$ListenAddress = '127.0.0.1',
    [ValidateRange(1, 65535)]
    [int]$Port = 8766,
    [ValidateSet('Normal', 'Demo')]
    [string]$Mode = 'Normal',
    [switch]$Recovery
)

$ErrorActionPreference = 'Stop'

# 定数: 専用WSLディストリビューションとプロジェクトの場所。
. (Join-Path $PSScriptRoot 'nook-mode.ps1')
$ModeConfig = Get-NookMode $Mode
$DistroName = $ModeConfig.Distro
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'wsl.exe が見つかりません。先にWindowsのWSL 2を利用可能にしてください。'
}

if ($ProjectRoot -notmatch '^[A-Za-z]:\\') {
    throw "WSLから参照できるドライブ文字のパスが必要です: $ProjectRoot"
}

$DriveLetter = $ProjectRoot.Substring(0, 1).ToLowerInvariant()
$RelativePath = $ProjectRoot.Substring(3).Replace('\', '/')
$WslProjectRoot = "/mnt/$DriveLetter/$RelativePath"
Assert-NookPeerStopped $ModeConfig.Peer
if (-not $PSBoundParameters.ContainsKey('Port')) { $Port = $ModeConfig.Port }

$LinuxEnvironment = @()
$ServerOptions = @()
if ($Recovery -and $Mode -ne 'Demo') {
    throw '復旧先はデモモードでのみ指定できます。'
}
if ($Mode -eq 'Demo') {
    if ($ListenAddress -ne '127.0.0.1') {
        throw 'デモ用は 127.0.0.1 のみで起動できます。'
    }
    if ($Recovery) {
        # 復旧先は空の台帳と登録状態を使い、既存デモのデータを維持する。
        $ConfigPath = Get-NookConfigPath $ProjectRoot 'output/demo/nook.recovery.config.json' 'output/demo/.env.recovery'
        $RecoveryRuntime = '/home/nook/runtime/demo-recovery'
        $ServerOptions = @('--ledger', "$RecoveryRuntime/file_ledger.sqlite3", '--stars', "$RecoveryRuntime/ui_stars.json",
            '--rag-state', "$RecoveryRuntime/explorer_rag_gemma2_256.sqlite3", '--comic-cache', "$RecoveryRuntime/comics")
    } else {
        $ConfigPath = Get-NookConfigPath $ProjectRoot $ModeConfig.Config $ModeConfig.LegacyConfig
    }
    $LinuxEnvironment = @("NOOK_CONFIG_FILE=$WslProjectRoot/$ConfigPath", "NOOK_QDRANT_PORT=$($ModeConfig.QdrantPort)")
}

Write-Host "ファイルマネージャーを起動します: http://localhost:$Port/"
Write-Host '停止するには Ctrl+C を押してください。'

# ファイルマネージャーの検索・登録ワーカーは専用仮想環境を共有する。
$FileManagerPython = '/home/nook/runtime/.venv-file-manager-rag/bin/python'
& wsl.exe --distribution $DistroName --cd $WslProjectRoot --user nook --exec bash scripts/prepare-file-manager-rag.sh
if ($LASTEXITCODE -ne 0) {
    Write-Warning '内容検索の実行環境を準備できませんでした。ファイル一覧とファイル名検索は使用できます。'
    $FileManagerPython = '/home/nook/runtime/.venv/bin/python'
}
& wsl.exe --distribution $DistroName --cd $WslProjectRoot --user nook --exec `
    /usr/bin/env @LinuxEnvironment $FileManagerPython src/file_manager/server.py --host $ListenAddress --port $Port @ServerOptions

$WslExitCode = $LASTEXITCODE
if ($WslExitCode -ne 0) {
    throw "ファイルマネージャーサーバーが異常終了しました。終了コード: $WslExitCode"
}
