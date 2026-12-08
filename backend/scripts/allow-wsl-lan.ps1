<#
.SYNOPSIS
    允许内网网段访问 WSL2（mirrored 模式）的所有端口。

.DESCRIPTION
    WSL2 开了 networkingMode=mirrored 时，WSL 里的监听端口直接出现在 Windows 主机上，
    能不能被局域网访问只取决于 Windows 防火墙。这个脚本在 Windows 防火墙里加两条入站
    放行规则（TCP + UDP，任意本地端口，来源限定在内网网段），并可选做清理。

    脚本幂等：重复运行会先删掉自己以前加的规则再加，不会产生重复项。

.PARAMETER Subnet
    允许的来源网段，默认 192.168.22.0/23（本实验室）。可传多个：
      .\allow-wsl-lan.ps1 -Subnet 192.168.22.0/23,10.0.0.0/24

.PARAMETER Prefix
    规则名前缀，默认 WSL-LAN-ALL。删除时按这个前缀匹配。

.PARAMETER Remove
    只删除本脚本加的规则，不加新的。

.EXAMPLE
    # 允许 192.168.22.0/23 访问所有 WSL 端口
    .\allow-wsl-lan.ps1

.EXAMPLE
    # 只删掉本脚本的规则
    .\allow-wsl-lan.ps1 -Remove

.NOTES
    需要管理员权限。管理员 PowerShell 里运行，或从 WSL 里：
      powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w ~/scripts/allow-wsl-lan.ps1)"
#>
[CmdletBinding()]
param(
    [string[]]$Subnet = @("192.168.22.0/23"),
    [string]$Prefix = "WSL-LAN-ALL",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

# ---- 1. 管理员检查 ----------------------------------------------------------
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($id)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "需要管理员权限：请用「以管理员身份运行」打开 PowerShell 再执行。"
    exit 1
}

# ---- 2. 先清掉本脚本以前加的规则（幂等） ------------------------------------
$old = Get-NetFirewallRule -DisplayName "$Prefix*" -ErrorAction SilentlyContinue
if ($old) {
    $old | Remove-NetFirewallRule
    Write-Host "[clean] removed $($old.Count) old rule(s): $Prefix*"
}

if ($Remove) {
    Write-Host "[clean] done, no new rules added."
    exit 0
}

# ---- 3. 加规则：任意本地端口，来源限定内网 ----------------------------------
$desc = "Allow LAN subnet to reach all WSL2 ports (mirrored networking)"
foreach ($proto in @("TCP", "UDP")) {
    $name = "$Prefix-$proto"
    New-NetFirewallRule `
        -DisplayName $name `
        -Direction Inbound `
        -Action Allow `
        -Protocol $proto `
        -LocalPort Any `
        -RemoteAddress $Subnet `
        -Profile Any `
        -Description $desc | Out-Null
    Write-Host "[add] $name  proto=$proto localport=Any remote=$($Subnet -join ',')"
}

# ---- 4. 回显结果 ------------------------------------------------------------
Write-Host ""
Get-NetFirewallRule -DisplayName "$Prefix*" |
    Select-Object DisplayName, Enabled, Direction, Action, Profile |
    Format-Table -AutoSize

# ---- 5. 提示怎么验证 --------------------------------------------------------
$ips = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -ExpandProperty IPAddress
Write-Host "host IPv4: $($ips -join ', ')"
Write-Host "verify from another machine:"
foreach ($ip in $ips) {
    Write-Host "  curl -s --max-time 3 http://${ip}:8005/health"
}
