# Windows12 Linux project

## Source-only recovery — 2026-12-12

The user requested removal of the local checkout and generated Preview14 ISO. The source and project notes matched GitHub main at `2de5f52` before this update. On a new request, use a fresh sparse clone of main and run `git sparse-checkout set windows12`. Rebuild the ISO using RUNBOOK.md before testing. The earlier ISO retention and verification instructions below are historical. No new guest tests were run during cleanup.

An independent installable Linux distribution project for everyday Windows-style workflows. The first implementation targets Debian 13 amd64 and KDE Plasma, with a familiar taskbar, file manager, settings, Office web launchers and an offline office alternative. It is not a Microsoft product.

Preview14 is the current local hybrid ISO at `artifacts/vm-build-preview14/windows12-amd64-preview.iso`. See the [VirtualBox manual installation guide and checksum](docs/VM_QUICKSTART.md). Below 3 GiB of usable RAM, live mode selects IceWM. Open **Install Debian** from the first application shortcut or the Ctrl+Esc menu. Select **IceWM Session** at installed login to keep the lighter desktop.

In a 2 GiB KVM test the live session used 665 MiB with Dolphin, Chromium and Konsole visible. Calamares completed offline. Disk-only startup, VirtualBox and physical hardware remain unverified for this build. [Handoff](HANDOFF.md) · [Measurements](docs/RESOURCE_EFFICIENCY.md)

The 2.978 GB Preview10 ISO is in the [GitHub draft archive](docs/LOCAL_REMOVAL.md#restore-preview10-from-another-computer). It completed Calamares under KVM Secure Boot and booted the installed Plasma Wayland desktop on 2 GiB of RAM with compressed swap. The live desktop verified Ctrl+Shift+Esc for System Monitor, Win+Tab for Overview, and the new History disk chart during installation. Preview9 verified regional capture into Writer and RAR, ZIP, and 7z extraction. The earlier `clockfix-003` image passed BIOS and plain UEFI installation, with software updates, file recovery, documents and reboot persistence exercised on BIOS. [Preview9 evidence](HANDOFF.md#preview9-optimization-restart--2026-11-30) · [Previous daily-drive checks](HANDOFF.md#daily-drive-validation--2026-11-20)

To use the preview in a VM, follow the [installation and first-login guide](docs/VM_QUICKSTART.md).

The [resource efficiency notes](docs/RESOURCE_EFFICIENCY.md) track what the image contains, what the next build omits, and how to compare startup and idle resource use.

## Start or resume engineering

Read [AGENTS.md](AGENTS.md), [HANDOFF.md](HANDOFF.md) and [RUNBOOK.md](RUNBOOK.md). All project writes—including VM disks, caches, downloaded dependencies, temporary files and build logs—must stay within this `windows12/` folder. Only ordinary repository Git metadata is excepted. Never run the target installer or package installation against the host.

The build approach uses a contained QEMU VM, with authenticated dependencies extracted locally. Software emulation remains the default; explicit KVM profiles use only an already available device and perform no host setup. Guest writes stay in project-contained virtual disks and allowlisted local HTTP artifact exports. Fresh candidate paths preserve previous images and frozen source. No fallback to privileged host chroot or global package installation is permitted.

## Source map

| Path | Purpose |
|---|---|
| `image/` | Target OS filesystem: launchers, desktop entries, defaults, help and original wallpaper |
| `build/` | Guest-only OS build configuration |
| `scripts/` | Contained tool preparation, VM build and desktop packaging |
| `tests/` | Overlay checks run in the contained VM; browsers mocked |
| `docs/ARCHITECTURE.md` | Options, decisions and release gates |
| `docs/COMPATIBILITY.md` | Evidence, limitations and per-feature validation requirements |
| `docs/VALIDATION.md` | Build, desktop, installer and application acceptance procedure |
| `.work/`, `artifacts/` | Ignored generated inputs, VM state, logs and release outputs |

## Compatibility expectations

Office launchers open official Microsoft services in browser app windows where available. They require connectivity and an eligible account; they do not include native Windows Office. LibreOffice is an offline alternative with different behavior. Wine, games, Windows-only drivers, domain management and feature parity require separate implementation and version-specific testing. No universal Windows software support is claimed.

Keep generated multi-gigabyte images out of Git. Release artifacts require checksums, input provenance, licenses and real boot/install results. The source's MIT license does not replace the licenses of Debian packages or grant Microsoft software/service rights.
