# Build irtool.exe (thu vien IRremoteESP8266 chay tren PC) bang g++ cua MSYS2 ucrt64.
#   pwsh -File tools\irtool\build.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$lib  = Join-Path $here '..\sketchbook\libraries\IRremoteESP8266\src' | Resolve-Path
$gxx  = 'C:\msys64\ucrt64\bin\g++.exe'
$env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"   # de g++ goi dung as/ld cua ucrt64, khong phai C:\MinGW
$obj  = Join-Path $here 'obj'
New-Item -ItemType Directory -Force $obj | Out-Null
$flags = @('-O2', '-std=gnu++14', '-DUNIT_TEST', '-w', "-I$here\shim", "-I$lib")

$srcs = @(Get-ChildItem "$lib\*.cpp") + @(Get-Item "$here\irtool.cpp")
$todo = $srcs | Where-Object {
  $o = Join-Path $obj ($_.BaseName + '.o')
  -not (Test-Path $o) -or (Get-Item $o).LastWriteTime -lt $_.LastWriteTime -or $_.Name -eq 'irtool.cpp'
}
$errs = $todo | ForEach-Object -ThrottleLimit ([Environment]::ProcessorCount) -Parallel {
  $o = Join-Path $using:obj ($_.BaseName + '.o')
  $out = & $using:gxx @using:flags -c $_.FullName -o $o 2>&1
  if ($LASTEXITCODE -ne 0) { "== $($_.Name)`n$($out -join "`n")" }
}
if ($errs) { $errs; throw 'Bien dich loi' }
& $gxx -static -O2 -o (Join-Path $here 'irtool.exe') (Get-ChildItem "$obj\*.o").FullName
if ($LASTEXITCODE -ne 0) { throw 'Link loi' }
"OK: $(Join-Path $here 'irtool.exe') ($([math]::Round((Get-Item (Join-Path $here 'irtool.exe')).Length/1MB,1)) MB, $($todo.Count) file bien dich lai)"
