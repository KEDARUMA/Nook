# 関数: 起動モードごとのWSLディストリビューションと設定を返す。
function Get-NookMode {
    param([ValidateSet('Normal', 'Demo')][string]$Mode)

    if ($Mode -eq 'Demo') {
        return @{ Distro = 'nook-demo'; Peer = 'nook'; Config = 'output/demo/.env'; Port = 18766; QdrantPort = 16333 }
    }
    return @{ Distro = 'nook'; Peer = 'nook-demo'; Config = '.env'; Port = 8766 }
}

# 関数: 現在のWindowsユーザーに登録されたWSLの情報を返す。
function Get-RegisteredDistro {
    param([Parameter(Mandatory)][string]$Name)

    $registry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    if (Test-Path -LiteralPath $registry) {
        Get-ChildItem -LiteralPath $registry |
            ForEach-Object { Get-ItemProperty -LiteralPath $_.PSPath } |
            Where-Object DistributionName -eq $Name |
            Select-Object -First 1
    }
}

# 関数: 切り替え先の起動前に、もう一方のWSLが停止済みか確認する。
function Assert-NookPeerStopped {
    param([string]$Peer)

    if (-not (Get-RegisteredDistro $Peer)) { return }
    $running = & wsl.exe --list --running --quiet
    if ($LASTEXITCODE -ne 0) {
        throw '稼働中のWSLディストリビューションを確認できません。'
    }
    $running = ($running -join "`n").Replace([string][char]0, '') -split '\r?\n'
    if (($running | ForEach-Object { $_.Trim() }) -contains $Peer) {
        throw "${Peer} が稼働中です。処理の完了後に停止してから起動してください。"
    }
}
