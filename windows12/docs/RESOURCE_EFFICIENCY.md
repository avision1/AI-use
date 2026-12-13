# Resource efficiency

## Preview14 live trial — 2026-12-12

Same 2 GiB guest RAM, two vCPUs, BIOS, standard VGA and offline optical media as the Preview13 trial below. Preview14 had four host CPU threads available instead of two and a blank virtual disk attached. Different host loads and cache states also limit causal comparisons. The installer was closed during the memory sample.

| Observation | Preview13 live Plasma | Preview14 live IceWM |
| --- | ---: | ---: |
| Kernel plus userspace to graphical target | 25.192 s | 9.332 s |
| Used memory with Dolphin, Chromium and Konsole | 1,374 MiB | 665 MiB |
| Used swap | 482 MiB | 0 MiB |
| Wallet setup dialogs before browser use | 2 | 0 |

The single memory reading fell 51.6%. IceWM was visible in a screenshot 24.9 s after the menu selection. The graphical target excludes the bootloader and desktop login. The two taskbar launches worked. Precise launch times, CPU gains and VirtualBox behavior remain unmeasured. Preview14 showed an empty home folder on first launch. Calamares completed on 20 GiB BIOS KVM. Disk-only boot was deferred. Per the shutdown request all raw logs, measurements and historical media mentioned below were removed locally. Only the Preview14 ISO remains.

## Preview13 low-memory live baseline

KVM, two host CPUs, standard VGA, legacy BIOS, 2 GiB, offline optical boot, low process and I/O priority. Plasma Wayland reached graphical.target in 25.19 seconds including kernel time. That excludes firmware, ISO loader and desktop login. ldconfig took 12.887 seconds and live-config 10.742 seconds, partly in parallel. Clicking Dolphin then Chromium reproduced two wallet prompts from Chromium and the desktop portal. After cancelling both, with Dolphin, Chromium and Konsole visible, free reported 1,374 MiB used and 482 MiB swap used. Evidence in artifacts/live-speed-preview13. This single sample differs from the earlier idle installed test.

## Preview13 installed session tests — 2026-12-12 UTC

Project allocation via `du -sx -B1 .` fell from the recorded 11.40 GB Preview11b checkpoint to 3.78 GB after cleanup (67% smaller). The earlier checkout retained a disposable installation disk. The current checkout retains the verified ISO, tools and QA records without that disk. This is a workspace saving. The ISO shrank 21% from Preview10 and the installed filesystem still uses about 6.3 GB.

Two fresh children of the same offline installation used two host-model KVM CPUs, Secure Boot, VirtIO 2D and 2 GiB RAM. Each ran twelve five-second samples with Konsole open starting at roughly 105 seconds uptime. Memory used is MemTotal minus median MemAvailable. Startup is systemd kernel plus userspace time, excluding firmware and interactive login.

| Measure | Plasma Wayland | IceWM X11 |
| --- | ---: | ---: |
| Startup | 7.692 s | 7.622 s |
| Root filesystem used | 6,274,220,032 bytes | 6,252,179,456 bytes |
| Median RAM used | 1,159 MiB | 440 MiB |
| Median idle CPU | 99.80% | 99.45% |
| Median swap used | 256 KiB | 0 |
| Eight separate exports (s) | 4.558, 3.811 | 3.907, 3.603 |
| Eight together (s) | 1.621, 1.626 | 1.542, 1.599 |
| Throughput ratio | 2.58× | 2.39× |

Choosing IceWM reduced measured idle RAM by 62%. Plasma retains the richer desktop and slightly higher CPU idle fraction. One boot per desktop limits the comparison.

For each desktop, create eight text files numbered 1 to 8 using seq from ten times the file number through 1010 inclusive. Time separate headless LibreOffice PDF conversions, then two runs of `windows12-export-pdf *.txt`, then separate conversions again. Ratios divide the mean individual-loop time by the mean batch time. Both desktops preserved all eight source hashes. All 32 timed batch outputs matched the separate conversions via pdftotext. IceWM also exported from Dolphin before the timed runs and opened a 17-page PDF directly in Okular. Those eight extracted texts matched too. This tests text content and throughput on this workload only. It does not establish visual fidelity for complex documents or a system-wide speedup.

Local evidence remains under artifacts/installed-light-preview13 and artifacts/installed-plasma-preview13 (idle JSON, serial.log, screenshots and result.json). Both baseline checks passed. The disposable disks have been removed.

## Preview13 graphical edition — 2026-12-12 UTC

The 2,351,726,592-byte ISO is 21.0% smaller than Preview10 (2,977,595,392 bytes). Reaching 50% requires another 862,928,896 bytes. SquashFS occupies 2,131,087,360 bytes, so even removing every byte outside the compressed filesystem would miss that target. Track project storage, ISO size and installed disk space separately.

The build passed 144 guest tests and the expanded content audit. Frozen source SHA-256 `c2babeb31da1959144addd131109d41e6e1bcd887709027634d9b98aa4b09d95`, desktop package `7d0654b88aed12a494759fc77fc495f362a372912d723de451b1052a02c7d9ba`, ISO `ea75915474b13f82a86dc8c17c1407225cffbc04e5578505ac8767a2fbb5d319`. The stopped builder disk was retired after verification.

## Preview12b installed desktop comparison — 2026-12-11

Two disposable children of the same offline installation ran with Secure Boot, two host-model KVM CPUs, 2 GiB RAM and 2D VirtIO graphics. Both booted from disk, reported a 135 MiB initrd and used manual login. Each sample used twelve five-second intervals with a terminal open. Used RAM is MemTotal minus median MemAvailable.

| Settled pilot | Plasma Wayland | IceWM X11 |
| --- | ---: | ---: |
| Used RAM | 1,190 MiB | 439 MiB |
| Idle CPU | 99.90% | 99.50% |
| Median swap | 256 KiB | 0 |
| First PDF export | 1.360 s | 1.227 s |
| Median of three subsequent exports | 0.596 s | 0.392 s |

IceWM used 63.1% less RAM. Warm export throughput was 1.52× higher. The clocks measured LibreOffice converting a 1,000-line text file to a 17-page PDF. All eight extracted-text digests matched. IceWM ran first and only one boot per session was sampled. Cache state, the compositor and the desktop environment differ. The CPU sample favored Plasma. These numbers apply to the two choices on the same ISO.

In a separate Plasma pilot, converting eight different text documents one at a time took 4.702 seconds. One LibreOffice invocation with all eight and a fresh profile took 1.803 seconds (2.61× throughput). All eight extracted-text hashes matched between methods. This was a shell prototype and the batch ran second. Recheck performance with the packaged Dolphin action. No system-wide 2× improvement is implied.

Evidence is in `artifacts/installed-light-preview12b/` and `artifacts/installed-plasma-preview12b/`. Use each later idle JSON file and the timings at the end of each serial log. IceWM also opened Dolphin with Win+E and locked and unlocked with Win+L. Dolphin initially asked for a PDF handler. After choosing Okular and setting XDG_MENU_PREFIX to plasma-, the PDF opened directly. The Preview13 source seeds both defaults for fresh accounts.

## Preview11b compact media

The corrected ISO is 2,695,856,128 bytes, down 281,739,264 bytes (9.46%) from Preview10. The compressed live filesystem is 2,165,092,352 bytes. Keeping both installers restored the boot packages. The extra Debian Installer firmware bundle is omitted while live firmware is retained. The verified builder disk occupied 12,824,272,896 bytes at retirement compared with 17,742,565,376 for Preview10. That comparison includes package and media differences as well as discard support. The guest trim report measures ranges issued, not reclaimed physical blocks.

### Installed pilot

On a two-vCPU, 2 GiB KVM guest with 2D VirtIO, Secure Boot and no NIC, a fresh ISO-free Plasma Wayland login reached graphical.target after 4.628 seconds of userspace. Including the kernel, systemd measured 7.749 seconds, compared with 5.926 seconds in the Preview10 pilot. Root ext4 used 6,231,359,488 bytes. The disposable account used automatic login. The Plasma service reported both heap settings.

Each sample covered twelve five-second intervals with a Konsole window open. Both came from the same boot. The first started shortly after 104 seconds of guest uptime and the second about 277 seconds later. The first saw falling available memory, so use the second for the settled pilot.

| Sample | Median available RAM | Median idle CPU | Median swap used |
| --- | ---: | ---: | ---: |
| Preview10 historical pilot | 609.4 MiB | 99.90% | 256 KiB |
| Preview11b early | 832.9 MiB | 99.80% | 0 |
| Preview11b settled | 757.5 MiB | 99.85% | 0 |

Preview11b reported 1,936.0 MiB total. Total minus available was 1,178.5 MiB in the settled pilot. The shell's PSS rose from 308 MiB to 386 MiB between the two samples. Earlier launcher activity differed in Preview10. These observations cannot isolate the effect of the heap settings or establish a speedup. Raw reports are under `artifacts/installed-secure-2g-preview11b/idle-*.json`.

### Rendering trial

A second child applied `QT_QUICK_BACKEND=software` to the Plasma shell service only and restarted it. After a 110-second wait the 60-second sample recorded 815,814,656 bytes available and 99.59% CPU idle. Plasma shell PSS fell to 213 MiB, but available RAM improved by only 20.5 MiB relative to the settled sample. Service restart, other active processes and sampling times differ. Keep the shipped renderer unchanged. Evidence remains in `artifacts/installed-software-pilot-preview11b/`.

## Rejected Preview11 compact media

The first image failed offline Calamares installation at the UEFI bootloader step. The live boot passed, but removing Debian Installer also removed the package pool required by the Calamares bootloader helper. The revised audit rejected this ISO for seven missing packages before cleanup. Preview11b keeps both installers and suppresses only the additional installer firmware collection.

| Component | Preview10 bytes | Preview11 bytes |
| --- | ---: | ---: |
| Hybrid ISO | 2,977,595,392 | 2,335,047,680 |
| Live SquashFS extent | 2,164,686,848 | 2,165,063,680 |
| Other media contents and padding | 812,908,544 | 169,984,000 |

The rejected build saved 642,547,712 bytes (21.58%). It uses Calamares for offline installation and omits the second Debian Installer path and its media payload. The desktop still includes Chromium, LibreOffice, printing, accessibility and firmware. The compressed filesystem grew by 376,832 bytes. Even with zero boot overhead, it exceeds the half-size target of 1,488,797,696 bytes by 676,265,984 bytes. Downloading the office suite or drivers later would change offline functionality.

Preview11 sets two glibc arenas and a 256 KiB trim threshold for the Plasma shell service. These settings target retained heap memory. The desktop package leaves the rest of the system's service defaults alone. Measure available memory, swap use and interaction latency before accepting this experiment.

## Tool bootstrap memory — 2026-12-11

On Mint 22.3, two fresh Python processes read the same three authenticated Noble main indexes in filename order. Each retained all 20,512 records. Peak RSS through parsing fell from 132,340 KiB to 48,716 KiB (63.2%). The old parser loaded each whole decompressed index and all fields. The new reader streams records and retains the seven fields used by the resolver. Concatenating sorted-key Python JSON for those fields produced identical SHA-256 `8f3f52d75eb35efcfaa6ac100141bdabd502ad07c3f44d0302c792d8af21d731`. This measures parsing only. Desktop RAM, ISO size and full-build peak allocation need separate measurements.

The Preview7 in-place ISO audit matched the extraction audit's SquashFS SHA-256, all 183,113 filesystem entries, and every managed-file and package check. The in-place run avoided a 2,564,390,912-byte temporary copy and discarded its duplicate listing after verification. [In-place audit method](ISO_AUDIT.md)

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

The disposable Preview6 child used 7,824,039,936 bytes on ext4 before the browser experiment and 7,515,639,808 bytes after APT removed only Firefox ESR. Chromium became the system browser and opened the local Guide and the Word app window. The lab was offline.

The finished Preview7 ISO used 3,375,759,360 bytes, 194,297,856 bytes less than Preview6. Its package manifest confirms Firefox ESR and the Base/Java group were omitted and the desktop office applications remain. The installed Preview7 child used 7,210,393,600 bytes on ext4 and 7,434,240 bytes on the EFI filesystem. The earlier Preview6 reference used 7,824,039,936 bytes on the same ext4 disk geometry. These are guest filesystem measurements from separate runs. [Preview7 evidence](../HANDOFF.md#preview7-resource-and-desktop-candidate--2026-11-29)

The 2 GiB Preview6 experiment activated LZ4 compressed swap with a 967 MiB virtual device. A bounded synthetic page-out experiment recorded 514,150,400 stored bytes and 145,584,128 bytes of allocated zram memory, with a successful page readback. Preview7 activated zram automatically both live and installed. The offline 2 GiB installed run recorded 654 MiB median available memory, 99.70–100% idle CPU, and 256 KiB zram usage over twelve five-second intervals. These measurements leave loaded responsiveness and causal zram gains open. [Debian zram generator configuration](https://manpages.debian.org/trixie/systemd-zram-generator/zram-generator.conf.5.en.html)

The same-user PSS snapshot recorded about 45 MiB each for XWayland Video Bridge and KDE Connect, and 40 MiB for Discover Notifier. Preserve their workflows and test one change at a time to see how much memory an on-demand alternative would save. PSS does not imply that removing a process would increase `MemAvailable` by the same amount. The raw sample is `artifacts/installed-secure-2g-preview7/idle.json`.

A 107-file, 36.47 MB fixture from the authenticated Preview6 SquashFS compared compression with identical decoded file hashes. Relative to XZ at 128 KiB, XZ with x86 BCJ at 256 KiB was 2.28% smaller and raised small-file p95 from 7.21 to 10.56 ms. Zstd at 256 KiB, level 19, was 6.09% larger and reduced median sequential userspace decode from 0.480 to 0.039 seconds. The warm fixture shortlists profiles for a matched live boot and installer test. Preview7 keeps XZ. The raw report is `.work/preview6-compression/result.json`.

Use the [desktop benchmark protocol](DESKTOP_BENCHMARK.md) for peer comparisons and report results by metric and by edition.

## Preview9 installed at 2 GiB

An ISO-free, offline KVM Secure Boot guest reached Plasma Wayland and reported `SecureBoot=1`. Guest systemd reported 12.433 seconds for kernel and userspace, with the graphical target at 8.304 seconds in userspace. Ext4 used 7,006,732,288 bytes, a reduction of 203,661,312 bytes from the Preview7 installed sample. EFI usage was 7,434,240 bytes in both. During the initial Preview9 sample, the controller typed a follow-up command into Konsole across the ten-to-thirteen-percent busy intervals. Treat that sample's CPU and RAM readings as diagnostic only. The two guests also had different login timing and the kernel reported 4 KiB more RAM in Preview9. See `artifacts/installed-secure-2g-preview9/comparison-preview7.json`.

A second input-free sample began ten minutes after Preview9 sign-in. The lock screen was active by the first screenshot after the window. The sample crossed a change from about 97% idle and 621 MiB available to short CPU bursts and about 422 MiB available. Verify the lock state throughout each future sample and record locked and unlocked behavior separately. The raw sample is `artifacts/installed-secure-2g-preview9/idle-10min.json`.

## Preview10 installed at 2 GiB

Preview10 used 6,263,693,312 bytes on ext4, down 743,038,976 bytes from Preview9 on the same 20 GiB layout. The EFI partition remained at 7,434,240 bytes. The offline, ISO-free KVM guest ran Plasma Wayland with Secure Boot and kernel integrity lockdown. Systemd reported 5.926 seconds for kernel and userspace. A 60-second sample at roughly six minutes after sign-in recorded 639,029,248 bytes median available RAM, 99.90% median idle CPU and 256 KiB zram used. Earlier launcher activity and the missed state-boundary query make this a diagnostic pilot. Captures and raw data are in `artifacts/installed-secure-2g-preview10/`.

System Monitor's installed History page showed both phases of a 64 MiB direct-I/O fixture. The root device counters recorded 131,296 additional written sectors during the write phase and 131,072 additional read sectors during the read phase. The test removed the fixture and kept the counter report and screen 0012.

## Background startup experiments

The first warm Preview9 pilot disabled the KDE Connect tray entry, masked the login entry and quit the daemon in the disposable account. The daemon's 53.9 MiB PSS disappeared in the second sample. Median available memory was 579.0 MiB before and 578.0 MiB after. The process stayed absent when Dolphin opened, and `kdeconnect-app` opened the device UI when requested. This pilot recorded no usable system-memory gain. Keep the default while matched clean logins and real-device pairing remain unverified. Raw samples and screen 0046 are in `artifacts/installed-secure-2g-preview9/`.

1. Test KDE Connect in an offline disposable account. Mask `org.kde.kdeconnect.daemon.desktop` in the account's XDG autostart directory and set the KDE Connect system tray entry to **Disabled**. The tray widget can activate the daemon over D-Bus independently of the desktop file. Use `pgrep -u "$(id -u)" -x kdeconnectd` to check before opening the app, then repeat after opening Dolphin and its context menu. Compare matched fresh logins, then open KDE Connect from the menu and verify that it launches the daemon. Verify pairing, file transfers, automatic reconnection, and phone notifications with a paired device before changing the default. [KDE Connect D-Bus activation](https://raw.githubusercontent.com/KDE/kdeconnect-kde/v25.04.2/interfaces/dbusinterfaces.cpp#L7)
2. Test XWayland Video Bridge separately. Compare fresh sessions with the bridge enabled and with its autostart masked. Exercise screen selection, sharing, and stopping a share in both native Wayland and legacy X11 applications before evaluating a default change.
3. Measure KRunner and the Baloo search helper before and after Win+R and filename search. Both helpers are already activated on demand. For Discover, compare a delayed first check with the current notifier and verify that the tray delivers updates and Discover completes them. Test Baloo's filenames-only mode on the same document corpus and measure both initial indexing and subsequent search. Keep printing, accessibility, modem support, and desktop portals enabled during comparisons.
