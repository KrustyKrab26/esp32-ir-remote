# Chay server tro ly nha (app web + ASR + LLM). Mo http://127.0.0.1:8765 tren PC,
# hoac https://<ten-may>.<tailnet>.ts.net tren dien thoai (sau khi bat tailscale serve).
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
& "$here\.venv313\Scripts\python.exe" "$here\app.py"
