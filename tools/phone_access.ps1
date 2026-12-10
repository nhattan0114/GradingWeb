<#
  Truy cập từ điện thoại: kiểm tra / mở cổng 8000 trên tường lửa Windows và nhắc loại mạng.

  -Check   : thoát mã 0 nếu quy tắc tường lửa đã có, 1 nếu chưa.
  -Request : xin quyền Admin (hộp thoại UAC) để tạo quy tắc. Thoát 0 = thành công,
             2 = người dùng bấm "Không" ở hộp thoại UAC, 1 = lỗi khác.
  -Apply   : (chạy với quyền Admin, do -Request gọi) tạo quy tắc.
  -Status  : in nhắc nhở cho run_web.bat. Không thay đổi gì trên máy.

  Quy tắc chỉ cho phép cổng TCP 8000, chỉ trên mạng Riêng tư (Private).
  Script KHÔNG BAO GIỜ tự đổi loại mạng: chỉ giáo viên biết mạng nào đáng tin
  (hotspot riêng) và mạng nào không (WiFi chung của trường).
#>
param([switch]$Check, [switch]$Request, [switch]$Apply, [switch]$Status)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$RuleName = 'GradingWeb port 8000'
$Port = 8000

function Test-Rule {
    # Nhận mọi quy tắc "GradingWeb*" cho phép vào (kể cả quy tắc tạo tay theo hướng dẫn README cũ)
    [bool](Get-NetFirewallRule -DisplayName 'GradingWeb*' -ErrorAction SilentlyContinue |
        Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' })
}

if ($Check) { if (Test-Rule) { exit 0 } else { exit 1 } }

if ($Apply) {
    try {
        Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
        New-NetFirewallRule -DisplayName $RuleName `
            -Description 'GradingWeb: cho dien thoai cung mang Rieng tu truy cap he thong cham thi (co ma PIN).' `
            -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private | Out-Null
        exit 0
    } catch { exit 1 }
}

if ($Request) {
    if (Test-Rule) { exit 0 }
    try {
        Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Apply')
    } catch {
        exit 2   # bấm "Không" ở hộp thoại UAC
    }
    if (Test-Rule) { exit 0 } else { exit 1 }
}

function Get-WifiSsid([string]$Alias) {
    # Tên WiFi thật (SSID) như trên thanh tác vụ. Tên hồ sơ mạng của Windows có thể khác
    # (ví dụ 'WIFI 6 new_5G 3' cho WiFi 'WIFI 6 new'). Khoá 'SSID' của netsh không bị dịch theo ngôn ngữ.
    $lines = netsh wlan show interfaces 2>$null
    if (-not $lines) { return $null }
    $current = $null; $byAlias = $null
    foreach ($line in $lines) {
        if ($line -match '^\s+\S+\s*:\s(.+)$' -and $line -match [regex]::Escape($Alias) + '\s*$') { $current = $Alias }
        if ($line -match '^\s+SSID\s+:\s(.+)$') {
            if ($current -eq $Alias -and -not $byAlias) { $byAlias = $Matches[1].Trim() }
        }
    }
    # Chỉ trả SSID của đúng card mạng đang dùng (cắm dây Ethernet thì không lấy nhầm tên WiFi)
    return $byAlias
}

if ($Status) {
    $ErrorActionPreference = 'SilentlyContinue'
    # Mạng đang dùng chính = mạng của tuyến mặc định có metric nhỏ nhất (kể cả hotspot không có Internet)
    $route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
    $prof = $null
    if ($route) { $prof = Get-NetConnectionProfile -InterfaceIndex $route.InterfaceIndex }
    if (-not $prof) { $prof = Get-NetConnectionProfile | Select-Object -First 1 }

    if (-not $prof) {
        Write-Output '    [i] Máy tính chưa kết nối mạng nào: điện thoại chưa truy cập được.'
        exit 0
    }
    $ssid = Get-WifiSsid $prof.InterfaceAlias
    $shown = if ($ssid) { $ssid } else { $prof.Name }
    $label = "'$shown'"
    if ($ssid -and $prof.Name -ne $ssid) { $label = "'$ssid' (Windows lưu hồ sơ mạng tên '$($prof.Name)')" }
    if (-not (Test-Rule)) {
        Write-Output '    [i] Điện thoại: chưa mở cổng 8000 trên tường lửa.'
        Write-Output '        Muốn chấm bằng điện thoại: chạy setup_env.bat và chọn C.'
    }
    if ($prof.NetworkCategory -eq 'Public') {
        Write-Output "    [!] Mạng $label đang là Công cộng (Public): điện thoại sẽ KHÔNG vào được."
        Write-Output '        Nếu đây là hotspot hoặc WiFi riêng của thầy/cô: Cài đặt > Mạng & Internet >'
        Write-Output "        Wi-Fi > '$shown' > Loại hồ sơ mạng > Riêng tư."
        Write-Output '        KHÔNG làm việc này với WiFi chung của trường (học sinh cùng mạng sẽ thấy máy tính).'
    } elseif ($prof.NetworkCategory -eq 'DomainAuthenticated') {
        Write-Output "    [i] Mạng $label là mạng cơ quan (Domain): cổng 8000 chỉ mở cho mạng Riêng tư."
    } elseif (Test-Rule) {
        Write-Output "    [OK] Điện thoại cùng mạng $label có thể truy cập (cần mã PIN)."
    }
    exit 0
}

Write-Output 'Dùng: phone_access.ps1 -Check | -Request | -Status'
exit 1
