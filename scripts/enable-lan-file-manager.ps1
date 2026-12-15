#Requires -RunAsAdministrator
<#
.SYNOPSIS
    共有フォルダーファイルマネージャー（WSL上のlocalhost:8766）をLAN内のスマホなどから開けるようにする。

.DESCRIPTION
    RAG検索（8765）と同じく、Windowsのportproxyで「LANのIP:ポート → 127.0.0.1:ポート」へ転送し、
    同じサブネットからの受信だけを許可するファイアウォール規則を追加する。認証はないため、信頼できるLANでのみ使う。
    -Remove を付けると、追加した転送と規則を削除する。

.EXAMPLE
    & .\scripts\enable-lan-file-manager.ps1
    & .\scripts\enable-lan-file-manager.ps1 -ListenAddress 192.168.0.20 -Port 8766
    & .\scripts\enable-lan-file-manager.ps1 -Remove
#>
[CmdletBinding()]
param(
    [string]$ListenAddress = '',
    [ValidateRange(1, 65535)]
    [int]$Port = 8766,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

# 定数: 追加するファイアウォール規則の表示名。
$RuleName = "RAG PoC Explorer (TCP $Port)"

# 関数: 既定ゲートウェイを持つLAN側のIPv4アドレスを1つ選ぶ。
function Get-LanAddress {
    $configuration = Get-NetIPConfiguration |
        Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
        Select-Object -First 1
    if (-not $configuration) {
        throw 'LANのIPアドレスが見つかりません。-ListenAddress で指定してください。'
    }
    return $configuration.IPv4Address.IPAddress
}

if (-not $ListenAddress) {
    $ListenAddress = Get-LanAddress
}

if ($Remove) {
    & netsh interface portproxy delete v4tov4 listenaddress=$ListenAddress listenport=$Port | Out-Null
    Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Host "LAN公開を解除しました: http://${ListenAddress}:$Port/"
    return
}

# 転送: LANのIP:ポート → WSLのlocalhost転送で届く127.0.0.1:ポート。
& netsh interface portproxy add v4tov4 listenaddress=$ListenAddress listenport=$Port `
    connectaddress=127.0.0.1 connectport=$Port
if ($LASTEXITCODE -ne 0) {
    throw 'portproxyの追加に失敗しました。'
}

# 受信許可: 同じサブネットからのTCPだけを許可する（既にあれば作り直さない）。
if (-not (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Protocol TCP -LocalPort $Port `
        -RemoteAddress LocalSubnet -Action Allow | Out-Null
}

& netsh interface portproxy show v4tov4
Write-Host ''
Write-Host "スマホから開くURL: http://${ListenAddress}:$Port/"
Write-Host 'ファイルマネージャーのサーバー（start-file-manager.ps1）を起動しておく必要があります。'
