# Ép Youtube Suite AI TA lên bản mới nhất. Không đụng thư mục data (tài khoản, dữ liệu).
param([string]$ThuMuc = "", [switch]$KhongMo)
$ErrorActionPreference = "Continue"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$web = "https://youtubesuiteta.github.io"
Write-Host "`n  YOUTUBE SUITE AI TA - ÉP CẬP NHẬT`n" -ForegroundColor Cyan

$ds = New-Object System.Collections.ArrayList
function Them-Cho($p) {
    if (-not $p) { return }
    $p = $p.TrimEnd('\')
    if ((Test-Path -LiteralPath "$p\YoutubeSuiteAI.exe") -and (Test-Path -LiteralPath "$p\cap_nhat.json") -and -not ($ds -contains $p)) { [void]$ds.Add($p) }
}
if ($ThuMuc) { Them-Cho $ThuMuc }
else {
    Write-Host "  Đang tìm app trên máy..."
    Get-Process YoutubeSuiteAI -ErrorAction SilentlyContinue | ForEach-Object { if ($_.Path) { Them-Cho (Split-Path $_.Path) } }
    try {
        $sh = New-Object -ComObject WScript.Shell
        foreach ($k in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('CommonDesktopDirectory'))) {
            Get-ChildItem -LiteralPath $k -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {
                $d = $sh.CreateShortcut($_.FullName).TargetPath
                if ($d) { Them-Cho (Split-Path $d -ErrorAction SilentlyContinue) } }
        }
    } catch {}
    $goc = @([Environment]::GetFolderPath('Desktop'), "$env:USERPROFILE\Downloads", [Environment]::GetFolderPath('MyDocuments'))
    $goc += (Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Free -ne $null } | ForEach-Object { $_.Root })
    foreach ($g in $goc) {
        Them-Cho $g
        Get-ChildItem -LiteralPath $g -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch '^(Windows|Program|\$)' } | ForEach-Object {
            Them-Cho $_.FullName
            Get-ChildItem -LiteralPath $_.FullName -Directory -ErrorAction SilentlyContinue | ForEach-Object { Them-Cho $_.FullName }
        }
    }
}
if ($ds.Count -eq 0) {
    Write-Host "  KHÔNG TÌM THẤY app. Chép tệp này vào thư mục app (cạnh YoutubeSuiteAI.exe) rồi bấm lại." -ForegroundColor Red
    exit 1
}
try { $moi = (Invoke-RestMethod "$web/kho/manifest.json?t=$(Get-Random)" -TimeoutSec 60).phien_ban }
catch { Write-Host "  KHÔNG VÀO ĐƯỢC WEB CẬP NHẬT: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
Write-Host "  Bản mới nhất trên web: $moi"
$hong = 0
foreach ($p in $ds) {
    Write-Host "`n  App ở: $p" -ForegroundColor Yellow
    $chay = @(Get-Process YoutubeSuiteAI -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq "$p\YoutubeSuiteAI.exe" })
    if ($chay.Count) {
        Write-Host "  Đang tắt app..."
        $chay | ForEach-Object { [void]$_.CloseMainWindow() }
        for ($i = 0; $i -lt 20 -and @($chay | Where-Object { -not $_.HasExited }).Count; $i++) { Start-Sleep 1 }
        $chay | Where-Object { -not $_.HasExited } | Stop-Process -Force
        Start-Sleep 2
    }
    try {
        # bộ cập nhật mới: chạy từ tệp tạm cạnh app, bộ cũ trong máy có hỏng cũng không sao
        $cn = "$p\cap_nhat.py"
        Invoke-WebRequest "$web/kho/files/cap_nhat.py?t=$(Get-Random)" -OutFile "$cn.tai" -UseBasicParsing -TimeoutSec 120
        if ((Get-Item -LiteralPath "$cn.tai").Length -lt 10000) { throw "tệp bộ cập nhật tải về không đủ" }
        Move-Item -LiteralPath "$cn.tai" -Destination $cn -Force
        $py = "$p\python\python.exe"
        if (-not (Test-Path -LiteralPath $py)) { throw "thiếu thư mục python của app" }
        $env:PYTHONIOENCODING = "utf-8"; $env:YTS_KHONG_HOP = "1"
        & $py -I $cn --khong-mo --bo-kiem-app --soat | ForEach-Object { Write-Host "    $_" }
    } catch { Write-Host "  LỖI: $($_.Exception.Message)" -ForegroundColor Red }
    $co = ""
    try { $co = ([IO.File]::ReadAllText("$p\.phien_ban.json") | ConvertFrom-Json).phien_ban } catch {}
    if ($co -eq $moi) { Write-Host "  XONG: đã là bản mới nhất ($co)" -ForegroundColor Green }
    else { Write-Host "  CHƯA LÊN ĐƯỢC (đang $co). Chụp màn hình này gửi anh Thế Anh." -ForegroundColor Red; $hong++ }
}
if ($ds.Count -gt 1) { Write-Host "`n  Máy này có $($ds.Count) chỗ cài app, đã xử lý hết. Nên chỉ mở một chỗ có tài khoản của bạn." -ForegroundColor Yellow }
if (-not $ThuMuc -and -not $KhongMo -and -not $hong) { Remove-Item Env:YTS_KHONG_HOP -ErrorAction SilentlyContinue; Write-Host "  Đang mở app..."; Start-Process "$($ds[0])\YoutubeSuiteAI.exe" -WorkingDirectory $ds[0] }
exit $hong
