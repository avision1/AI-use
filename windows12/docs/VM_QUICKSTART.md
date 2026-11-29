# Install Windows12 in a virtual machine

Use the Debian amd64 preview ISO and a new virtual disk. The `clockfix-003` image passed offline Calamares installation and an installed Plasma login under both SeaBIOS and normal OVMF UEFI. Its BIOS guest also passed networking, Discover updates, file recovery, document reopening and reboot persistence. [Test results and image provenance](../HANDOFF.md#daily-drive-validation--2026-11-20)

## Verify the image

Keep `windows12-amd64-preview.iso` and its matching `SHA256SUMS` from the same build together. In that directory, run:

```sh
sha256sum --check SHA256SUMS
```

Proceed when `windows12-amd64-preview.iso` reports `OK` and the checksum matches the project record for that build. The retained `clockfix-003` ISO has SHA-256 `df8b15f269e4876d9ee1468e7912fdd87edc6a86bbe4eb21b4d6e28654f95d54`. New builds have their own digests. [Clockfix-003 export and content audit](../HANDOFF.md#restart-checkpoint--2026-11-20)

## Create the VM

| Setting | Value |
| --- | --- |
| Guest type | Debian 13, x86-64 |
| CPU and memory | 2 virtual CPUs and 4 GiB RAM, the configuration used in the desktop tests |
| Storage | One new 20 GiB or larger virtual disk. Use 32 GiB if you plan to keep local documents or add applications. The tests used a qcow2 image attached as a VirtIO block disk. |
| Display and pointer | 2D VirtIO VGA and a virtual USB tablet |
| Network | One VirtIO Ethernet adapter in NAT mode for browsing and updates. You can leave it disconnected during installation. |
| Boot media | Attach the verified ISO as a virtual optical drive. |

For an installed VM, choose Legacy BIOS or UEFI and keep that profile for subsequent boots. Use the Secure Boot profile for live evaluation.

| Firmware | QEMU configuration | Evidence for `clockfix-003` |
| --- | --- | --- |
| Legacy BIOS | SeaBIOS, `pc` (i440FX), KVM with host CPU, SMM off | Calamares install and disk boot, Plasma login and daily workflows |
| UEFI | Plain OVMF, `q35`, KVM with host CPU, SMM off, persistent VM-specific NVRAM | Calamares install and disk boot, Plasma login and LibreOffice Calc |
| UEFI Secure Boot | Microsoft-enrolled OVMF, `q35`, KVM with host CPU, SMM and secure pflash enabled, persistent VM-specific NVRAM | Live boot with Secure Boot enforcement. Installed Secure Boot is a separate validation gate. |

Keep the VM limited to its own disk and optical drive. For a lab run that needs recorded screenshots and logs, use the project's contained test tools. [Desktop harness](DESKTOP_TEST.md)

## Install and boot from disk

1. Start the VM and choose the live desktop from the ISO's boot menu.
2. Open **Install Debian** on the desktop to start Calamares. Select your language, time zone and keyboard layout.
3. Select **Erase disk** only after confirming the target is the new, empty virtual disk. With the tested VirtIO block device it appears as `/dev/vda`. The BIOS profile uses an ext4 root and installs GRUB to the virtual disk. The UEFI profile uses an EFI System Partition and ext4 root.
4. Set your user name and a password, leave automatic login off, and review the partition summary before proceeding.
5. Wait for **All Done**, then shut down the live session. Detach the ISO and follow the media-removal prompt if it appears. Start the VM again with the virtual disk first in the boot order.
6. At the Plasma login screen, sign in as the user you created. Search the application menu for **Windows12 Guide** to read the help offline. Preview5 source adds the Guide to the taskbar for new profiles. The application menu is the entry point on `clockfix-003`.

## Update and use the desktop

Enable the NAT adapter, then check that the Plasma network applet shows a connected wired network and a browser can load an HTTPS page. Open **Discover**, select **Updates**, and install the available Debian updates. Enter your account password when prompted for authorization. Use the desktop's restart control if an update calls for it, then sign in again.

Use **Dolphin** for files and **LibreOffice Writer**, **Calc** and **Impress** for offline documents. **Microsoft 365 (web)** opens the online service in your browser and requires connectivity and an eligible account. The BIOS test reached the public sign-in page. [Application compatibility](COMPATIBILITY.md)
