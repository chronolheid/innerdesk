# Puts together what the guest needs next to the system image: the bridge, the guest programs and QEMU.
#   ./pack.ps1 [-Out out] [-Overlay your\folder] [-Qemu "C:\Program Files\qemu"]
# Works in Windows PowerShell and in PowerShell on Linux. On Linux QEMU comes from the system.
param([string]$Out = "$PSScriptRoot/out", [string[]]$Overlay = @(), [string]$Qemu = '')
$ErrorActionPreference = 'Stop'
$windows = $env:OS -eq 'Windows_NT'
$exe = if ($windows) { '.exe' } else { '' }
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path

if (Get-Command cargo -ErrorAction SilentlyContinue) {
    & cargo build --release -q --manifest-path "$PSScriptRoot/bridge/Cargo.toml"
    if ($LASTEXITCODE) { throw 'The bridge did not build' }
    $target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { "$PSScriptRoot/bridge/target" }
    Copy-Item "$target/release/innerdesk-bridge$exe" $Out -Force
} else { Write-Host 'Rust not found: the bridge was not built' }

# Guest programs come in layers: the emulator, the translator, yours. The last one wins.
$layers = Join-Path $Out 'layers'
if (Test-Path $layers) { Remove-Item $layers -Recurse -Force }
foreach ($from in @("$PSScriptRoot/guest", "$PSScriptRoot/translator/guest") + $Overlay) {
    foreach ($part in 'bin', 'python', 'share', 'xdg') {
        if (-not (Test-Path "$from/$part")) { continue }
        New-Item -ItemType Directory -Force "$layers/$part" | Out-Null
        Copy-Item "$from/$part/*" "$layers/$part" -Recurse -Force
    }
}
$tar = if ($windows) { "$env:SystemRoot\System32\tar.exe" } else { 'tar' }
& $tar '--exclude=__pycache__' -cf "$Out/apps.tar" -C $layers .
if ($LASTEXITCODE) { throw 'The guest programs were not packed' }
Remove-Item $layers -Recurse -Force

if ($windows -and -not (Test-Path "$Out/qemu/qemu-system-x86_64.exe")) {
    $from = @($Qemu, $env:QEMU_HOME, "$env:ProgramFiles\qemu") | Where-Object { $_ -and (Test-Path "$_\qemu-system-x86_64.exe") } | Select-Object -First 1
    if ($from) {
        # Only what this guest uses: the rest of QEMU is hundreds of megabytes.
        New-Item -ItemType Directory -Force "$Out/qemu/share/keymaps" | Out-Null
        Copy-Item "$from\qemu-system-x86_64.exe", "$from\qemu-img.exe", "$from\*.dll", "$from\COPYING*" "$Out/qemu"
        foreach ($f in 'bios-256k.bin', 'vgabios-virtio.bin', 'kvmvapic.bin', 'linuxboot_dma.bin') { Copy-Item "$from\share\$f" "$Out/qemu/share" }
        Copy-Item "$from\share\keymaps\en-us" "$Out/qemu/share/keymaps"
    }
}
$need = @('bzImage', 'rootfs.squashfs', 'apps.tar', "innerdesk-bridge$exe") + $(if ($windows) { 'qemu/qemu-system-x86_64.exe' })
foreach ($m in $need) { if (-not (Test-Path "$Out/$m")) { Write-Host "missing: $m" } }
