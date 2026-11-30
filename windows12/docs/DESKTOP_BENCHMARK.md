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
