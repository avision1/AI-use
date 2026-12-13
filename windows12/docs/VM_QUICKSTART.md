# Install Windows12 in a virtual machine

## VirtualBox manual installation

If VirtualBox reports **Failed to run unattended guest installation**, keep the existing VM and its VDI. Power off the guest before changing storage. A running desktop with **Install Debian** is the temporary live system. Attaching the ISO again boots that same temporary desktop.

1. If you already completed Calamares, eject the ISO from the virtual optical drive and start with the hard disk first. Keep the same BIOS or EFI setting. If this boots the login screen, installation is complete. A missing boot device calls for checking the attached VDI and firmware before considering a reinstall.
2. For a new VM choose Debian 64-bit and manual installation. In [VirtualBox 7.2](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/create-vm.html), deselect **Install OS Using Unattended Installation**. In versions showing **Skip Unattended Installation**, check that box. Keep two virtual CPUs and VMSVGA. Start with 3D disabled. Try 128 MB of video memory if display updates are slow. The matching KVM tests use software graphics and do not certify VirtualBox.
3. Attach the ISO once, start the live system and open **Install Debian**. Select only a new, empty virtual disk for an erase installation. Do not erase a VDI containing work you need. Wait for completion and shut down. Follow step 1 to boot from disk. At sign-in choose **IceWM Session** for a 2 GiB guest.
4. If Chromium requests a wallet on Preview13 during a temporary trial, cancel both prompts. Avoid saving passwords on the live desktop.

## Preview14 live desktop

Use `artifacts/vm-build-preview14/windows12-amd64-preview.iso`. The live desktop selects IceWM below 3 GiB of usable memory. The green install shortcut next to the taskbar controls or **Ctrl+Esc → Install Debian** opens Calamares. Larger guests use Plasma with the installer on the desktop. The live browser opens in Guest mode. For an installed low-memory desktop choose **IceWM Session** at login.

Preview14 reached installer completion on a 2 GiB KVM BIOS guest. The installed disk was retired before login testing. Prior Secure Boot and USB results refer to Preview13. [Current handoff](../HANDOFF.md)

## Verify the image

For the retained Preview14 ISO use the single-file checksum command in [HANDOFF.md](../HANDOFF.md). For fresh builds keep `windows12-amd64-preview.iso` and its matching `SHA256SUMS` from the same build together. In that directory, run:

```sh
sha256sum --check SHA256SUMS
```

Proceed when `windows12-amd64-preview.iso` reports `OK` and the checksum matches the build you chose.

| Build | ISO SHA-256 |
| --- | --- |
| Preview14 graphical | `690d48b273a3f9ceda5ec01615adad7b77a4c4914230d89e03b33a64e0d73961` |
| Preview13 graphical | `ea75915474b13f82a86dc8c17c1407225cffbc04e5578505ac8767a2fbb5d319` |
| Preview12b compact | `ce268074baf56d1bc05bf7dbf87151b74774b4e23dd110d556928b53c7f9a421` |
| Preview11b compact | `95f3ad02752b6913dc2a5477d9754f787d573e69ed9b299353231e263047907d` |
| Preview10 | `ac49f178d6218665245c25af78ddff840bb2da5658b487b33aa770852aa0aa55` |
| Preview9 | `ed5374dbbb47fc3d0acd23e0064608301ab83e6c46f5d9b8f6433f8424806385` |
| Preview7 | `831e216dc4cc5bd394c6038073d53bbab11e045bf88fc179077cbc5a92d0fa35` |
| Preview6 | `0b38418dc9ac174970205fcbbd30e5d8fa57a243c1001d08e5e6ac3209aedb01` |
| Preview5 | `300fcc36c853c108b6127a04925adb6e840590da862e18914ef244d51a4c1a84` |
| `clockfix-003` | `df8b15f269e4876d9ee1468e7912fdd87edc6a86bbe4eb21b4d6e28654f95d54` |

## Preview13 live media

The retired Preview13 image was `artifacts/vm-build-preview13/windows12-amd64-preview.iso` (2,351,726,592 bytes). Select the live desktop and open **Install Debian** to use Calamares. This edition has a graphical installer only. For a lower-memory desktop after installation, open **Desktop Session** at the bottom left of the sign-in screen and choose **IceWM Session**. Select **Plasma (Wayland)** there to switch back at a subsequent login.

In Dolphin, select documents from a single folder and right-click **Export to PDF folder**. A new folder opens with the PDFs. Repeat exports create numbered folders. Use distinct base names so each document can have its own PDF. Supported extensions include TXT, ODT, ODS, ODP, ODG, DOCX, XLSX and PPTX.

For USB use, choose a spare 4 GB or larger flash drive. Back up the drive and confirm its model and capacity. Writing an image erases that drive. Use a disk-image writer in raw image mode and select the verified ISO. Use the writer's verification option, then select the USB drive in the computer's one-time boot menu. Start in live mode and check graphics, keyboard, storage, Wi-Fi, sound, suspend and resume before considering installation. Keep a separate backup and recovery media for the existing system. Physical hardware compatibility varies.

## Create the VM

| Setting | Value |
| --- | --- |
| Guest type | Debian 13, x86-64 |
| CPU and memory | 2 virtual CPUs and 4 GiB RAM for everyday app use. Preview13 completed installation at 3 GiB and reached its installed Plasma desktop at 2 GiB, under KVM. |
| Storage | One new 20 GiB or larger virtual disk. Use 32 GiB if you plan to keep local documents or add applications. The tests used a qcow2 image attached as a VirtIO block disk. |
| Display and pointer | 2D VirtIO VGA and a virtual USB tablet |
| Network | One VirtIO Ethernet adapter in NAT mode for browsing and updates. You can leave it disconnected during installation. |
| Boot media | Attach the verified ISO as a virtual optical drive. |

Choose the profile verified for your image and keep it for subsequent boots.

| Firmware | QEMU configuration | Verified evidence |
| --- | --- | --- |
| Legacy BIOS | SeaBIOS, `pc` (i440FX), KVM with host CPU, SMM off | `clockfix-003` install, disk boot and daily workflows. Preview13 booted the live desktop as a read-only virtual USB disk under KVM. |
| UEFI | Plain OVMF, `q35`, KVM with host CPU, SMM off, persistent VM-specific NVRAM | `clockfix-003` install, disk boot, Plasma login and Calc. |
| UEFI Secure Boot | Microsoft-enrolled OVMF, `q35`, KVM with host CPU, SMM and secure pflash enabled, persistent VM-specific NVRAM | Preview13 booted a virtual USB disk, installed from virtual DVD and signed into an ISO-free Plasma desktop. |

Keep the VM limited to its own disk and optical drive. For a lab run that needs recorded screenshots and logs, use the project's contained test tools. [Desktop harness](DESKTOP_TEST.md)

## Install and boot from disk

1. Start the VM and choose the live desktop from the ISO's boot menu. If the live session shows a sign-in screen, select **Debian Live user** and enter `live`. If it asks for a user name, enter `user`.
2. Open **Install Debian** on the desktop to start Calamares. Select your language, time zone and keyboard layout.
3. Select **Erase disk** only after confirming the target is the new, empty virtual disk. With the tested VirtIO block device it appears as `/dev/vda`. The BIOS profile uses an ext4 root and installs GRUB to the virtual disk. The UEFI profile uses an EFI System Partition and ext4 root.
4. Set your user name and a password, leave automatic login off, and review the partition summary before proceeding.
5. Wait for **All Done**, then shut down the live session. Detach the ISO and follow the media-removal prompt if it appears. Start the VM again with the virtual disk first in the boot order.
6. At the Plasma login screen, sign in as the user you created. Open **Windows12 Guide** from the taskbar or application menu to read the help offline. The taskbar includes **LibreOffice** for local documents. Find **Microsoft 365 (web)** in the application menu.

## Choose the desktop at login

Select **Plasma (Wayland)** for full desktop integration. For less RAM use on older systems select **IceWM Session** from the bottom-left session chooser. Press Ctrl+Esc for its menu and Win+E for Dolphin. Win+L locks to a solid blue screen. Enter your password and press Enter to unlock. In Preview12b, choose Okular if Dolphin asks which app should open a PDF.

## Update and use the desktop

Enable the NAT adapter, then check that the Plasma network applet shows a connected wired network and a browser can load an HTTPS page. Open **Discover**, select **Updates**, and install the available Debian updates. Enter your account password when prompted for authorization. Use the desktop's restart control if an update calls for it, then sign in again.

Use **Dolphin** for files and **LibreOffice Writer**, **Calc** and **Impress** for offline documents. **Microsoft 365 (web)** opens the online service in your browser and requires connectivity and an eligible account. The BIOS test reached the public sign-in page. [Application compatibility](COMPATIBILITY.md)
