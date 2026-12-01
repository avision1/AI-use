# Desktop benchmark for Windows users

Compare Windows12 with seven desktop editions for a person moving from Windows to Linux. Measure the space needed to download and install the system, responsiveness on a modest PC, and how easily a new user can complete everyday tasks. Preview6 is the internal baseline. The first Preview6 runs and their conditions are recorded separately. [Preview6 measurements](RESOURCE_EFFICIENCY.md)

## Comparison cohort

| Edition | What it tests | Official source |
| --- | --- | --- |
| Debian 13.8 KDE Live | Upstream control with the closest base, desktop and installer | [Debian Live images](https://www.debian.org/CD/live/) · [13.8 release testing](https://wiki.debian.org/Teams/DebianCD/ReleaseTesting/Trixie_r8) |
| Kubuntu 26.04.1 LTS Desktop | A second Plasma desktop with Ubuntu's defaults | [Kubuntu releases](https://cdimage.ubuntu.com/kubuntu/releases/26.04/release/) |
| Fedora Linux 45 KDE Plasma Desktop | Plasma on a different distribution base | [Fedora 45 release announcement](https://hotspot-nocache.fedoraproject.org/fa/magazine/?article=announcing-fedora-linux) · [Fedora 45 media](https://fedoraproject.org/torrents/45/) |
| Linux Mint 22.3 Cinnamon | A traditional desktop with a familiar application menu and panel | [Mint Cinnamon edition](https://linuxmint.com/edition.php?id=326) |
| Zorin OS 18.1 Core | A desktop designed around familiar layouts for people switching systems | [Zorin editions](https://zorin.com/os/download/) |
| Ubuntu 26.04.1 LTS Desktop | A general-purpose desktop using the standard Ubuntu installation | [Ubuntu releases](https://releases.ubuntu.com/26.04/) |
| Xubuntu 26.04.1 LTS Desktop | A lower-resource Xfce desktop and a check against optimizing only for Plasma | [Xubuntu releases](https://cdimage.ubuntu.com/xubuntu/releases/26.04/release/) |

Each edition counts once. Statcounter's desktop series measures page views and reports Linux as a single operating system category. Valve's optional survey covers Steam customers. DistroWatch counts visits to distribution pages. These sources do not provide install-base weights for general-purpose desktop Linux. Results can support a statement about this named cohort. [Statcounter methodology](https://gs.statcounter.com/faq) · [Statcounter desktop series](https://gs.statcounter.com/os-market-share/desktop/worldwide) · [Valve survey](https://store.steampowered.com/hwsurvey/?platform=linux) · [DistroWatch page-hit ranking](https://distrowatch.com/dwres.php?resource=popularity)

## Image identities

Freeze the amd64 image, installer choices and update date for each edition before comparing runs. These are published SHA-256 values where the matching release metadata was available. Verify the release signature where supplied and check the hash of the actual image before booting it. Record its exact byte length at the same time.

| Image | Published SHA-256 | Checksum source |
| --- | --- | --- |
| `debian-live-13.8.0-amd64-kde.iso` | `6ef2eef1c21766fb9be53c668e4420719e4f0c07c836d9eaad8dcc74ad4dfc91` | [Debian checksum file at FAU](https://ftp.fau.de/debian-cd/current-live/amd64/iso-hybrid/SHA256SUMS) |
| `kubuntu-26.04.1-desktop-amd64.iso` | `831e4d4bb85098339ba43d3502cd6619b27e76daf37246a084cd68a6413090b8` | [Kubuntu checksum file](https://cdimage.ubuntu.com/kubuntu/releases/26.04/release/SHA256SUMS) |
| `Fedora-KDE-Desktop-Live-45-1.4.x86_64.iso` | `79703d9f3b21a4f7873f2874ec129d6511cb00a08532d8f9b36daacaa96e97a5` | [Fedora 45 KDE download and verification](https://hotspot-nocache.fedoraproject.org/kde/download/) |
| `linuxmint-22.3-cinnamon-64bit.iso` | `a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4` | [Mint checksum file](https://mirrors.edge.kernel.org/linuxmint/stable/22.3/sha256sum.txt) |
| `Zorin-OS-18.1-Core-64-bit.iso` | `44649b97bd307fc4c8529205d098ebbf98575a1e1ba2ee7d7005b697af1721d5` | [Zorin integrity reference](https://help.zorin.com/docs/getting-started/check-the-integrity-of-your-copy-of-zorin-os/) |
| `ubuntu-26.04.1-desktop-amd64.iso` | `601e30fbf5d97759367c632e2c33630665039b7e2158fd068403da3ccf1bda1f` | [Ubuntu checksum file](https://releases.ubuntu.com/26.04/SHA256SUMS) |
| `xubuntu-26.04.1-desktop-amd64.iso` | `0cd5160f72ae6b7a26be7a29248b60cbd579b9e6aa8fbd274e95264da0ade43d` | [Xubuntu checksum file](https://cdimage.ubuntu.com/xubuntu/releases/26.04/release/SHA256SUMS) |

### Verify the first Debian KDE image

The Debian-listed FAU mirror has the exact 13.8 filename beside its checksum and signature. The `current-live` directory follows Debian point releases, so check that the authenticated manifest contains the pinned filename and expected digest before transferring the ISO. If the directory advances, use a dated Debian archive or mirror carrying the same signed release. The mirror displays `3.9G` for this download, and Fedora publishes `3.3 GiB` for the Fedora 45 KDE x86_64 image. These rounded listings are preliminary. Record exact byte counts from verified files for the comparison. [Debian CD mirror list](https://www.debian.org/CD/mirroring/rsync-mirrors) · [Debian KDE ISO](https://ftp.fau.de/debian-cd/current-live/amd64/iso-hybrid/debian-live-13.8.0-amd64-kde.iso) · [Detached signature](https://ftp.fau.de/debian-cd/current-live/amd64/iso-hybrid/SHA256SUMS.sign) · [Fedora 45 KDE download](https://hotspot-nocache.fedoraproject.org/kde/download/)

Run in a fresh directory beneath the project using the contained environment. Use the Debian role keyring from a trusted `debian-keyring` package if it is already available. Otherwise fetch the Debian CD key from Debian's own documentation and export only the certificate whose fingerprint matches that documentation. Verify the manifest signature before selecting the ISO's checksum. Archive the manifest and signature with the test evidence. [Debian verification instructions and fingerprints](https://www.debian.org/CD/verify)

```sh
set -eu
mirror=https://ftp.fau.de/debian-cd/current-live/amd64/iso-hybrid
iso=debian-live-13.8.0-amd64-kde.iso
expected=6ef2eef1c21766fb9be53c668e4420719e4f0c07c836d9eaad8dcc74ad4dfc91
verify_dir=$PWD/gnupg
mkdir -m 700 "$verify_dir"
keyring=/usr/share/keyrings/debian-role-keys.pgp
if [ ! -r "$keyring" ]; then
  fingerprint=DF9B9C49EAA9298432589D76DA87E80D6294BE9B
  curl -fSL --proto '=https' --proto-redir '=https' \
    https://www.debian.org/CD/key-DA87E80D6294BE9B.txt -o debian-cd-key.asc
  gpg --homedir "$verify_dir" --batch --import debian-cd-key.asc
  keyring=$PWD/debian-cd-key.gpg
  gpg --homedir "$verify_dir" --batch --export "$fingerprint" > "$keyring"
  test -s "$keyring"
fi
curl -fSL --proto '=https' --proto-redir '=https' "$mirror/SHA256SUMS" -o SHA256SUMS
curl -fSL --proto '=https' --proto-redir '=https' "$mirror/SHA256SUMS.sign" -o SHA256SUMS.sign
gpgv --homedir "$verify_dir" --keyring "$keyring" SHA256SUMS.sign SHA256SUMS
awk -v iso="$iso" -v expected="$expected" \
  '$2 == iso || $2 == "*" iso { count++; if ($1 == expected) print }
   END { if (count != 1) exit 1 }' SHA256SUMS > "$iso.sha256"
test -s "$iso.sha256"
curl -fSL --proto '=https' --proto-redir '=https' "$mirror/$iso" -o "$iso"
sha256sum --check --strict "$iso.sha256"
stat -c '%s %n' "$iso"
```

For the Fedora image, use the release page's linked `Fedora-KDE-45-1.4-x86_64-CHECKSUM` and the Fedora 45 signing certificate with fingerprint `4F50A6114CD5C6976A7F1179655A4B02F577861E`. Use Fedora's signed-checksum procedure to verify the actual download. [Fedora signed checksum](https://dl.fedoraproject.org/pub/fedora/linux/releases/45/KDE/x86_64/iso/Fedora-KDE-45-1.4-x86_64-CHECKSUM) · [Fedora verification instructions and fingerprints](https://fedoraproject.org/security/)

### Preliminary download-size comparison

On 2026-11-30 UTC, HTTPS `HEAD` requests returned status 200 and an exact `Content-Length` for each pinned filename, with no content encoding. Each release server or mirror published the matching SHA-256 in its checksum manifest. The Debian KDE download also matched its signed manifest and the length below. The other six lengths are server-reported pending image verification.

| Peer edition | Server-reported bytes | ISO endpoint |
| --- | ---: | --- |
| Linux Mint 22.3 Cinnamon | 3,091,660,800 | [Mint mirror](https://mirrors.edge.kernel.org/linuxmint/stable/22.3/linuxmint-22.3-cinnamon-64bit.iso) |
| Fedora 45 KDE Plasma Desktop | 3,543,603,200 | [Fedora release server](https://dl.fedoraproject.org/pub/fedora/linux/releases/45/KDE/x86_64/iso/Fedora-KDE-Desktop-Live-45-1.4.x86_64.iso) |
| Zorin OS 18.1 Core | 3,909,091,328 | [Zorin mirror](https://mirrors.edge.kernel.org/zorinos-isos/18/Zorin-OS-18.1-Core-64-bit.iso) |
| Debian 13.8 KDE Live | 4,206,968,832 | [Debian mirror](https://ftp.fau.de/debian-cd/current-live/amd64/iso-hybrid/debian-live-13.8.0-amd64-kde.iso) |
| Kubuntu 26.04.1 LTS Desktop | 5,072,990,208 | [Kubuntu release server](https://cdimage.ubuntu.com/kubuntu/releases/26.04/release/kubuntu-26.04.1-desktop-amd64.iso) |
| Xubuntu 26.04.1 LTS Desktop | 5,186,390,016 | [Xubuntu release server](https://cdimage.ubuntu.com/xubuntu/releases/26.04/release/xubuntu-26.04.1-desktop-amd64.iso) |
| Ubuntu 26.04.1 LTS Desktop | 6,482,409,472 | [Ubuntu release server](https://releases.ubuntu.com/26.04/ubuntu-26.04.1-desktop-amd64.iso) |

The seven-peer median is **4,206,968,832 bytes** and the mean rounds to **4,499,016,265 bytes**. The verified local Preview6 ISO is **3,570,057,216 bytes**, 15.14% below the peer median and 20.65% below the peer mean. This puts Preview6 third smallest of the eight images and smaller than five of the seven peers on download size. Installed storage, runtime performance and usability remain separate measurements. [Preview6 build evidence](../HANDOFF.md#preview6-iso-export-and-audit--2026-11-29)

The verified Preview7 ISO is **3,375,759,360 bytes**, 19.76% below the peer median. It is smaller than six of seven peers’ reported download sizes. Linux Mint is smaller by 284,098,560 bytes. [Preview7 build evidence](../HANDOFF.md#preview7-resource-and-desktop-candidate--2026-11-29)

The audited Preview9 ISO is **3,315,400,704 bytes**, 60,358,656 bytes smaller than Preview7 and 21.19% below the peer median. Linux Mint is smaller by 223,739,904 bytes. Preview9 remains second smallest of the eight images in this comparison. Changes to the installed package set include the GCC omission, PCC fallback and a LibreOffice update. [Preview9 build evidence](../HANDOFF.md#preview9-optimization-restart--2026-11-30)

The audited Preview10 ISO is **2,977,595,392 bytes**. It is 337,805,312 bytes smaller than Preview9, 29.22% below the seven-peer median, and 114,065,408 bytes smaller than the closest peer, Linux Mint Cinnamon. Preview10 is the smallest download among these eight images. Its installed resource use and comparative usability still require the paired measurements below. [Preview10 build evidence](../HANDOFF.md#preview9-optimization-restart--2026-11-30)

### Debian KDE install pilot

The signed Debian KDE image reached the stock Plasma live desktop offline with two KVM vCPUs and 4 GiB RAM. The guest reported Secure Boot enabled and integrity lockdown. Welcome Center opened and IBus displayed a Wayland setup notification. The pilot used 4 GiB for installation and planned a 2 GiB installed measurement. The common-profile repetitions below are still pending.

The disposable disk reached the host file-size guard at 10,937,127,936 bytes during Calamares. QEMU logged 295 `File too large` write errors before Calamares reported its random-seed creation failure. The installed sample is unavailable, and the attempt is excluded from benchmark scores. Evidence remains in `artifacts/benchmark-debian-kde-13.8-calamares/`, including screens 0005, 0031 and 0035, the Calamares and QMP logs, and the disk retirement receipt. Allow additional storage headroom before retrying the unchanged image.

## Performance and storage

Use the same KVM host, two vCPUs, UEFI profile, VirtIO display and disk, fixed screen resolution, and an equally sized sparse guest disk. Start with 8 GiB RAM for the install and the common performance profile. Measure the installed system again at 4 GiB and 2 GiB to see how it behaves under memory pressure. Record any failure to install, boot or complete an operation at the tier where it happens. Ubuntu's published 6 GB recommendation for a comfortable desktop experience motivates having a common profile above 4 GiB. [Ubuntu 26.04 release notes](https://documentation.ubuntu.com/release-notes/26.04/)

Use each desktop's standard installation, filesystem, swap defaults, and display session. Record those choices. Measure clean install storage after the first shutdown. Take another measurement after the normal update process and one more restart. Run idle and local workload measurements with the same network state. Run network-dependent work as a separate pass with the same ready network connection and endpoints. Keep the ISO detached for installed tests, restore a clean guest snapshot for fresh-account samples, and run one VM at a time. Interleave the candidate and peers for at least three repetitions under similar host load. Report the median and observed spread, with first and subsequent sign-ins identified separately.

| Measure | How to record it |
| --- | --- |
| Download and installed storage | Exact ISO bytes. In the guest, record used bytes for each distinct persistent system filesystem and the space reserved for swap. Count shared storage pools once. Record hypervisor image allocation separately. |
| Boot and login | Measure elapsed time from VM start to interactive greeter, and login submission to a desktop that opens the launcher. Keep guest systemd timings as diagnostic context. |
| Idle resource use | At fixed two- and ten-minute points after login, sample 60 seconds of `MemAvailable`, CPU time, swap activity, and CPU, memory and I/O pressure. Record any first-login activity and collect per-process PSS when investigating causes. |
| Responsiveness under typical use | Measure cold and warm launch of the default browser, file manager and document editor, and task readiness under a fixed browser and document workload. Keep load, fixtures, and input sequence fixed. Where enough events are available, report p95 response latency with the event count. |

Linux exposes memory headroom in `MemAvailable` and time stalled on CPU, memory and I/O in `/proc/pressure`. Use both to tell whether a smaller footprint makes the desktop more responsive under load. [Linux `/proc` reference](https://docs.kernel.org/filesystems/proc.html) · [Linux pressure-stall reference](https://docs.kernel.org/accounting/psi.html)

The read-only [guest sampler](../scripts/measure-desktop.py) emits twelve five-second samples as JSON. It records the guest root filesystem, so record other persistent system mounts and reserved swap separately for the storage comparison. The optional PSS snapshot runs after sampling and covers readable processes owned by the measuring user.

For an offline installed review, add `--measurement-script` to `manual-disk-review.py`. The tool offers only the sampler through a read-only firmware entry, and its run record includes the entry name, size and SHA-256. The guest needs the `qemu_fw_cfg` kernel driver. In a guest terminal, load the module if necessary, copy the sampler as your regular user and compare its size and checksum to the run record before running it.

```sh
sudo modprobe qemu_fw_cfg
scratch=$(mktemp -d)
sudo cat /sys/firmware/qemu_fw_cfg/by_name/opt/windows12/measure-desktop.py/raw > "$scratch/measure-desktop.py"
wc -c "$scratch/measure-desktop.py"
sha256sum "$scratch/measure-desktop.py"
python3 -B "$scratch/measure-desktop.py" --pss > "$scratch/idle.json"
```

If a peer kernel lacks this driver, copy the same checksummed sampler with the test fixtures before measuring and record the transfer setup. Keep the same sampling options on every guest.

Stage the sampler and fixtures before the timed sign-in where possible. Use the guest logind session's `TimestampMonotonic` for a reproducible scheduling anchor. Record actual sample endpoints at two and ten minutes. Leave the default screen locker enabled, and record each window as unlocked, locked, or transitional. Compare windows in the same stable state. In Plasma, query `org.freedesktop.ScreenSaver.GetActive` without autoactivation before and after each window and log `ActiveChanged` events during it. Keep instrumentation identical in both guests. Send keyboard, pointer and screenshot requests outside either sampling window, and transfer the completed reports afterward.

From the project directory, pass the two saved reports to the read-only comparator in baseline, candidate order. Use reports from the same login time point.

```sh
python3 -B scripts/compare-desktop-samples.py baseline-2m.json candidate-2m.json
```

The JSON output records profile differences, observed sample timing, medians, ranges and candidate-minus-baseline deltas. PSI growth covers the span between the first and last samples. Swap use is a byte count. Each input covers one pilot run. Verify VM settings, login timing and network state from the run records.

### Per-user idle A/B test

Start each run in a fresh disposable child of the same installed baseline, with the ISO detached and the same 2 GiB KVM Wayland profile. Keep baseline autostart intact. In the candidate guest, as the test user, create an override for one entry before the measured sign-in. Run the bridge test in a separate child by changing only the `entry` value.

```sh
entry=org.kde.kdeconnect.daemon.desktop
# For the separate bridge trial, use org.kde.xwaylandvideobridge.desktop.
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$autostart"
(set -C; printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Hidden=true' > "$autostart/$entry")
```

Keep the packages and their activation files installed. For a KDE Connect on-demand trial, also set the KDE Connect system tray entry to **Disabled** in the test account before the measured sign-in. The tray widget can start the daemon through D-Bus. Record time from login submission until the launcher responds. Before opening either service, check whether its process starts on its own and sample each offline session for 60 seconds at two and ten minutes with `--pss`. Check the process or bus-name ownership without calling the service. Compare each time point independently and check again after opening Dolphin on the KDE Connect trial. [XDG Autostart](https://specifications.freedesktop.org/autostart/latest/) · [KDE Connect activation entry](https://raw.githubusercontent.com/KDE/kdeconnect-kde/v25.04.2/daemon/org.kde.kdeconnect.service.in)

Run the functional checks separately from idle sampling. Check Wi-Fi connection and reconnection on a Wi-Fi-capable device. For KDE Connect, use the same reachable LAN and test device in both runs. Open KDE Connect from the menu and check that the daemon starts if absent. Pair, transfer a file each way, then verify paired reconnect and incoming transfers after a fresh login. For the bridge, use normal app controls to test native Wayland sharing and an X11 capture client under Wayland. Verify the permission prompt and live shared content. Use a manual bridge launch for diagnosis if needed. Change a shipping default only after the normal workflows pass and at least three interleaved pairs show a repeatable benefit without a login regression. [XWayland Video Bridge documentation](https://sources.debian.org/src/xwaylandvideobridge/0.4.0-2/README.md)

## Windows migration tasks

Use the same prompt and endpoint for all desktops. For example, ask the participant to arrange two windows side by side, then record whether they used the keyboard, pointer or another supported method. Avoid requiring a particular shortcut or application brand. Use public fixtures and a clean account for every test.

1. From first login, find an installed app and open display, network, and accessibility settings.
2. Switch between running apps and arrange two windows side by side using the pointer and keyboard in separate trials.
3. Find a supplied file by name, copy and rename it, delete it to Trash, and restore it.
4. Edit, save, and reopen a supplied office document, checking that the content and format survive.
5. Open a controlled web fixture in the default browser, then download and open a document.
6. Find and install a common utility using the desktop's supported software interface, then find available updates and remove the utility.
7. Reboot, sign back in, and verify the saved file and a changed setting persist.

Scripted runs establish that workflows function and can expose latency and regressions. For a comparative usability result, use people familiar with Windows who are new to the tested desktops. Rotate presentation order, give equivalent fixtures, use the same time limits, and record unaided success, elapsed time, errors, and a satisfaction measure such as the System Usability Scale. Report participant counts and variation. [NIST usability test measures](https://www.nist.gov/system/files/documents/2017/04/28/Guide_Final_Publication_Version.pdf) · [Brooke's System Usability Scale](https://hci-studies.org/methods-and-measures/downloads/SUS_Brooke1996.pdf)

## Reporting a win

Track install/boot, download size, installed storage, runtime performance, task success/time, and satisfaction separately for every edition. Use the distribution of repeated baseline runs to set a practical difference for each noisy metric before comparing candidates. Treat results within that band as ties. Use a per-metric cohort median to describe the typical tested edition. Avoid combining seconds, bytes, and usability scores into a single average.

For a joint performance and UX win against a peer, the candidate should complete the same core workflows, improve at least one primary runtime measure, and improve at least one primary usability measure without a material regression in the other primary measures. Use loaded response latency and memory headroom for runtime, and unaided task success, time and satisfaction for UX. Show storage wins and tradeoffs alongside the joint result. Four joint wins among the seven named peers constitute a cohort majority. Keep ties and incomplete comparisons visible in the denominator.

The cohort currently has no matched installed measurements or comparative user study recorded here. Vendor recommendations describe the conditions under which a distro is intended to run. The Fedora Project community's published desktop memory study is useful as an example of sampling after a settling period. It used Fedora 31 and a different VM profile, so it cannot establish a current rank for Preview6. [Fedora desktop memory study](https://fedoramagazine.org/fedora-desktops-memory-footprints/)
