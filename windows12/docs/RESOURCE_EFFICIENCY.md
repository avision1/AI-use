# Resource efficiency

The low-memory reference profile is an amd64 VM with two vCPUs, 2 GiB RAM, 2D VirtIO graphics, one virtual disk and the NIC disconnected. Record the exact ISO digest, accelerator, CPU model and firmware with every comparison. Results under software emulation apply to that VM profile. They establish neither a physical hardware minimum nor a measured speed-up on old GPUs and disks.

## What the retained image contains

The `clockfix-003` ISO is 3,579,805,696 bytes. Its compressed SquashFS is 2,770,438,310 bytes. The image's package database lists 214,826 KiB for the optional Noto CJK weight expansion and 1,047 KiB for the GTK printer interface. Plasma Print Manager recommends the shared printer configuration and USB discovery helpers. Chromium Common recommends the separate GTK interface, so deleting its explicit package-list entry alone would leave that recommendation in place. [Debian Noto CJK weight expansion](https://packages.debian.org/trixie/fonts-noto-cjk-extra) · [Debian Plasma Print Manager](https://packages.debian.org/trixie/print-manager)

The next build pins the two optional packages out at build time, keeps standard Noto CJK and Plasma printing, and checks the generated package manifest. The installed system can obtain either optional package from Debian. The build also omits preloaded APT source indexes. Their files occupied 65,014,998 bytes in the retained live filesystem. Calamares on the retained image writes fresh binary and source repository entries during installation, so those source indexes can return after an installed refresh. Measure the next image and installed filesystem before attributing disk savings. [Debian Live build-time pins](https://live-team.pages.debian.net/live-manual/html/live-manual/customizing-package-installation.en.html#515) · [Debian live-build options](https://manpages.debian.org/trixie/live-build/lb_config.1.en.html)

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
