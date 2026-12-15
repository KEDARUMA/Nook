[CmdletBinding()]
param(
    [string]$ListenAddress = '127.0.0.1',
    [ValidateRange(1, 65535)]
    [int]$Port = 8766
)

$ErrorActionPreference = 'Stop'

# 定数: 専用WSLディストリビューションとプロジェクトの場所。
$DistroName = 'RAG-Ubuntu'
$RagRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'wsl.exe が見つかりません。先にWindowsのWSL 2を利用可能にしてください。'
}

if ($RagRoot -notmatch '^[A-Za-z]:\\') {
    throw "WSLから参照できるドライブ文字のパスが必要です: $RagRoot"
}

$DriveLetter = $RagRoot.Substring(0, 1).ToLowerInvariant()
$RelativePath = $RagRoot.Substring(3).Replace('\', '/')
$WslRagRoot = "/mnt/$DriveLetter/$RelativePath"

Write-Host "共有フォルダーエクスプローラーを起動します: http://localhost:$Port/"
Write-Host '停止するには Ctrl+C を押してください。'

# 一覧・操作は標準ライブラリのみで動く。モデルとQdrantは内容検索・RAG登録を初めて使ったときに起動する。
& wsl.exe --distribution $DistroName --cd $WslRagRoot --user rag --exec `
    /home/rag/rag-runtime/.venv/bin/python explorer_server.py --host $ListenAddress --port $Port

$WslExitCode = $LASTEXITCODE
if ($WslExitCode -ne 0) {
    throw "エクスプローラーサーバーが異常終了しました。終了コード: $WslExitCode"
}
