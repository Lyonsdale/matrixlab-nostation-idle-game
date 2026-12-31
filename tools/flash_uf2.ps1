# Copy one UF2 to the NOSTATION bootloader drive, with checks. ASCII only (PowerShell 5.1).
# Check only : powershell -ExecutionPolicy Bypass -File tools\flash_uf2.ps1 -File <x.uf2> -Sha256 <hash> -Serial <bootloader serial>
# Write      : add -Go   (needs the user's consent, see AGENTS.md)
param([Parameter(Mandatory=$true)][string]$File,[Parameter(Mandatory=$true)][string]$Sha256,[string]$Serial,[switch]$Go)
$ErrorActionPreference='Stop'
if(-not $Serial){ 'STOP: pass -Serial <bootloader serial of YOUR keyboard>. Bootloaders connected now:'; Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_4D58&PID_4266\*' } | ForEach-Object { $_.InstanceId.Split('\')[-1] }; exit 2 }   # other Matrix keyboards use the same VID:PID
$path=(Resolve-Path -LiteralPath $File).Path; $b=[IO.File]::ReadAllBytes($path)
$h=([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($b))) -replace '-',''
if($h -ne $Sha256.ToUpper()){ 'STOP: hash mismatch'; exit 2 }
if($b.Length -eq 0 -or $b.Length % 512){ 'STOP: not a UF2 file'; exit 2 }
$n=$b.Length/512
for($i=0;$i -lt $n;$i++){
  $o=$i*512; $a=[BitConverter]::ToUInt32($b,$o+12)
  if([BitConverter]::ToUInt32($b,$o) -ne 0x0A324655 -or [BitConverter]::ToUInt32($b,$o+28) -ne 0x57755A57){ "STOP: bad block $i"; exit 2 }
  if($a -ne 0x08020000+256*$i -or $a+256 -gt 0x08058000){ "STOP: block $i outside the allowed range"; exit 2 }
}
"file OK: $n blocks from 0x08020000"
$usb=@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_4D58&PID_4266\*' })
if($usb.Count -ne 1){ "STOP: bootloader devices found = $($usb.Count)"; exit 3 }
if($usb[0].InstanceId -ne "USB\VID_4D58&PID_4266\$Serial"){ 'STOP: this is another keyboard'; exit 3 }
$disk=@(Get-CimInstance Win32_DiskDrive | Where-Object { $_.PNPDeviceID -eq "USBSTOR\DISK&VEN_ASTRO&PROD_BOOTLOADER&REV_1.0\$Serial&0" })
if($disk.Count -ne 1){ "STOP: matching disks = $($disk.Count)"; exit 3 }
$vol=@(Get-CimInstance Win32_LogicalDisk | Where-Object { $_.VolumeName -eq 'BOOT' -and $_.DriveType -eq 2 -and $_.Size -lt 40MB })
if($vol.Count -ne 1){ "STOP: BOOT volumes = $($vol.Count)"; exit 3 }
$root=$vol[0].DeviceID+'\'
if(-not (Test-Path ($root+'DOCS.HTM'))){ 'STOP: DOCS.HTM missing'; exit 3 }
"target OK: $root"
if(-not $Go){ 'check only, nothing written'; exit 0 }
$t=[Diagnostics.Stopwatch]::StartNew()
try{
  $fs=New-Object IO.FileStream(($root+[IO.Path]::GetFileName($path)),[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None,65536,[IO.FileOptions]::WriteThrough)
  try{ $fs.Write($b,0,$b.Length); $fs.Flush($true); "written at $($t.ElapsedMilliseconds) ms" } finally { $fs.Dispose() }
}catch{ "write ended with: $($_.Exception.Message)" }
while($t.Elapsed.TotalSeconds -lt 40){
  if(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'HID\VID_4D58&PID_5748&MI_02*' }){ "keyboard is back after $([int]$t.Elapsed.TotalSeconds) s"; exit 0 }
  Start-Sleep -Milliseconds 700
}
'keyboard did not come back within 40 s'; exit 4
