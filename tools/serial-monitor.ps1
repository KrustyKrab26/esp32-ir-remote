# Serial monitor cho ESP32: ghi log ra file, nhan lenh qua file cmd.
# Dung: pwsh -File serial-monitor.ps1 -Port COM5 -Seconds 900
param(
  [string]$Port = 'COM5',
  [int]$Baud = 115200,
  [int]$Seconds = 900,
  [string]$Log = "$PSScriptRoot\serial.log",
  [string]$CmdFile = "$PSScriptRoot\serial-cmd.txt",
  [switch]$Reset
)

$sp = New-Object System.IO.Ports.SerialPort $Port, $Baud, 'None', 8, 'One'
$sp.DtrEnable = $false
$sp.RtsEnable = $false
$sp.ReadTimeout = 200
$sp.Open()

if ($Reset) {
  # RTS noi vao chan EN: keo xuong roi tha ra de reset board.
  $sp.RtsEnable = $true;  Start-Sleep -Milliseconds 150
  $sp.RtsEnable = $false
}

"[{0}] --- mo {1} @ {2} ---" -f (Get-Date -Format 'HH:mm:ss'), $Port, $Baud | Add-Content $Log -Encoding utf8
$deadline = (Get-Date).AddSeconds($Seconds)
$buf = ''
try {
  while ((Get-Date) -lt $deadline) {
    if (Test-Path $CmdFile) {
      $cmd = (Get-Content $CmdFile -Raw).Trim()
      Remove-Item $CmdFile -Force
      if ($cmd) {
        $sp.Write($cmd)
        "[{0}] >>> gui lenh '{1}'" -f (Get-Date -Format 'HH:mm:ss'), $cmd | Add-Content $Log -Encoding utf8
      }
    }
    $data = $sp.ReadExisting()
    if ($data) {
      $buf += $data
      while ($buf.Contains("`n")) {
        $i = $buf.IndexOf("`n")
        $line = $buf.Substring(0, $i).TrimEnd("`r")
        $buf = $buf.Substring($i + 1)
        "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $line | Add-Content $Log -Encoding utf8
      }
    }
    Start-Sleep -Milliseconds 50
  }
} finally {
  $sp.Close()
  "[{0}] --- dong cong ---" -f (Get-Date -Format 'HH:mm:ss') | Add-Content $Log -Encoding utf8
}
