# Resource efficiency

The low-memory reference profile is an amd64 VM with two vCPUs, 2 GiB RAM, 2D VirtIO graphics, one virtual disk and the NIC disconnected. Record the exact ISO digest, accelerator, CPU model and firmware with every comparison. Results under software emulation apply to that VM profile. They establish neither a physical hardware minimum nor a measured speed-up on old GPUs and disks.

## What the retained image contains

The `clockfix-003` ISO is 3,579,805,696 bytes. Its compressed SquashFS is 2,770,438,310 bytes. The image's package database lists 214,826 KiB for the optional Noto CJK weight expansion and 1,047 KiB for the GTK printer interface. Plasma Print Manager recommends the shared printer configuration and USB discovery helpers. Chromium Common recommends the separate GTK interface, so deleting its explicit package-list entry alone would leave that recommendation in place. [Debian Noto CJK weight expansion](https://packages.debian.org/trixie/fonts-noto-cjk-extra) · [Debian Plasma Print Manager](https://packages.debian.org/trixie/print-manager)

The next build retains both packages. It excludes only preloaded source package index caches when creating the SquashFS. The cached files occupied 65,014,998 bytes in the retained live filesystem. Binary package indexes, AppStream metadata and source repository configuration stay available. An APT refresh regenerates the source indexes. Measure the new compressed image before attributing ISO savings, and measure both installed guests after the same update sequence to compare steady storage use. [Debian Live SquashFS build](https://github.com/debian-live/live-build/blob/debian/scripts/build/binary_rootfs)

A SquashFS fixture using the recipe's exact patterns omitted plain and compressed source indexes and retained the binary index, AppStream data, signature metadata and source configuration. A first refresh can fetch the omitted indexes again.

The rebuilt Preview5 ISO measured 3,570,057,216 bytes, down 9,748,480 bytes from `clockfix-003`. The real SquashFS was 12,200,102 bytes smaller. Its listing contains no cached source indexes and retains binary indexes, AppStream data, signed Release metadata and `/etc/apt/sources.list`. The package name set differs only by the new kernel name. Fifty-three shared package versions changed, so this is a whole-image comparison. [Build evidence](../HANDOFF.md#preview5-iso-export-and-audit--2026-11-29)

Ark's recommended `unar` backend pulls in GNUstep. Debian already tracked GNUstep's build-tool dependency and removed it in version `1.31.1-4`. Keep the archive backend and verify the dependency closure when a fixed package is available from the target release. [Debian bug #1112161](https://bugs-devel.debian.org/cgi-bin/bugreport.cgi?bug=1112161)

## Measured reference boots

Both graphical tests used the unchanged `clockfix-003` ISO and 2D VirtIO graphics. A 2 GiB OVMF Secure Boot TCG guest and a 3 GiB SeaBIOS TCG guest with the Nehalem CPU profile reached SDDM startup and then showed a black framebuffer. The first guest's EFI stub logs Secure Boot enabled. Neither test reached a reviewed desktop. The earlier BIOS and plain UEFI KVM installation evidence remains the reference for graphical use. [VM quickstart](VM_QUICKSTART.md)

A separate 2 GiB Nehalem TCG run booted the ISO's kernel and initramfs directly to `multi-user.target`, with a serial console, no guest NIC, and no installed disk. Guest startup reached the target in about 124 seconds. `live-config.service` spent 74.7 seconds on the critical chain and `ldconfig.service` took 33.9 seconds, with overlapping work. After login, the base OS reported 252 MiB RAM used and 1,720 MiB available, zero configured swap, and about 24 MiB used in the live overlay. These are live headless measurements. The installed desktop still needs its own startup, memory and idle samples. Raw evidence is in `artifacts/efficiency-headless-clockfix-003/serial.log`.

Across twelve five-second samples, guest CPU idle rounded to 100%. The virtual CD recorded one additional 36 KiB read and no writes across the sampling window. The guest reported 252 MiB used and 1,721 MiB available at the end. NetworkManager, CUPS browsing, WirePlumber and ModemManager were resident. Their individual RSS includes shared memory, so it does not establish a removable cost by itself.

## Preview5 installed with 2 GiB RAM

An ISO-free KVM Secure Boot child of the sealed Calamares disk reached the graphical target in 15.9 seconds, as measured by guest systemd. Plasma Wayland signed in with the network disconnected. The root filesystem used 7.83 GB. With one Konsole window open and Welcome Center dismissed, the guest used 1,340 MiB RAM and had 595 MiB available, with zero swap. Across twelve five-second samples, guest CPU idle was 96–98% and block input was zero. Tests of the two offline guides and Dolphin were run after that window.

The automatic Welcome Center used about 215 MiB of proportional memory in one first-login sample. Available memory rose from 450 MiB to 595 MiB after it was dismissed. Preview6 seeds the bundled Welcome Center version for new accounts, so opening it becomes a user action and significant upgrades can still show their notes. Its launcher and the taskbar's Windows12 Guide remain available. [KDE's first-login and upgrade behavior](https://github.com/KDE/plasma-welcome/blob/v6.3.4/src/kded/daemon.cpp#L15-L58)

## Preview6 installed at the same memory setting

The network-free, two-vCPU KVM Secure Boot guest with 2 GiB RAM reached the graphical target in 38.2 seconds from kernel startup. With one Konsole window and no automatic Welcome Center, it reported 1,258 MiB used, 677 MiB available and no swap. CPU idle was 99–100% over twelve five-second samples. These are single runs from separate sessions. Compare three clean boots under the same host load before attributing the startup or memory differences to Preview6. The raw sample is in `artifacts/installed-secure-2g-preview6/serial.log`. [Installed test evidence](../HANDOFF.md#preview6-iso-export-and-audit--2026-11-29)

## Compare installed guests

Use three clean boots per image with the same firmware, emulated CPU, vCPU count, RAM, virtual display, disk model and network mode. Record host elapsed time to SDDM and an interactive Plasma desktop. Compare first login on a new profile and subsequent login separately. Allow background activity to settle, then collect a fixed 60-second idle window. Keep live media and installed results separate.

Run these from inside each guest:

```sh
systemd-analyze time
systemd-analyze critical-chain graphical.target
systemd-analyze blame | head -20
free -m
swapon --show
vmstat -y 5 12
cat /proc/pressure/cpu /proc/pressure/memory /proc/pressure/io
df -B1 /
journalctl --disk-usage
sudo du -x -B1 -s /var/lib/apt/lists /var/cache/apt/archives
```

Record startup steps on the critical chain and measure available memory and swap at login, after two minutes, and after ten minutes. Use per-process PSS when attributing shared libraries to applications. Keep disk scans outside the idle window. Compare actual filesystem usage with `df` and guest disk I/O with `/proc/diskstats`. A qcow2 file's length also includes virtual disk allocation history and container metadata.

Compare Baloo scans with a representative document tree before changing indexing defaults. Test Wi-Fi and cellular access, accessibility, printer discovery, an ordinary browser and LibreOffice workflow, and Discover security updates before changing background services. Use the same image digest and repeatability checks for each result.

## Preview7 resource experiments

The disposable Preview6 child used 7,824,039,936 bytes on ext4 before the browser experiment and 7,515,639,808 bytes after APT removed only Firefox ESR. Chromium became the system browser and opened the local Guide and the Word app window. The lab was offline. The fresh build still needs an ISO size measurement and a manifest check for the browser and office changes.

The 2 GiB guest activated LZ4 compressed swap with a 967 MiB virtual device. A bounded synthetic page-out experiment recorded 514,150,400 stored bytes and 145,584,128 bytes of allocated zram memory, with a successful page readback. This sample measures the behavior of those pages. It does not measure idle RAM savings or app responsiveness under pressure. Check the generator on first live and installed boot and run the browser and office workload while recording memory pressure. [Debian zram generator configuration](https://manpages.debian.org/trixie/systemd-zram-generator/zram-generator.conf.5.en.html)

A 107-file, 36.47 MB fixture from the authenticated Preview6 SquashFS compared compression with identical decoded file hashes. Relative to XZ at 128 KiB, XZ with x86 BCJ at 256 KiB was 2.28% smaller and raised small-file p95 from 7.21 to 10.56 ms. Zstd at 256 KiB, level 19, was 6.09% larger and reduced median sequential userspace decode from 0.480 to 0.039 seconds. The warm fixture shortlists profiles for a matched live boot and installer test. Preview7 keeps XZ. The raw report is `.work/preview6-compression/result.json`.

Use the [desktop benchmark protocol](DESKTOP_BENCHMARK.md) for peer comparisons and report results by metric and by edition.
