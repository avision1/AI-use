#!/bin/bash
# Called by the guest recipe only, after its authenticated apt update.
set -euo pipefail
[[ -f /run/windows12-build-vm && $PWD == /root/windows12-build ]] || exit 70
mkdir -p config/includes.binary
cd config/includes.binary
# Resolve BIOS and EFI independently. Their GRUB front ends conflict.
# Use an empty dpkg status so the cloud builder cannot satisfy a dependency
# that a new offline installation will still need from the medium.
mkdir -p pool/main/partial dists/trixie/main/binary-amd64
for packages in 'grub-pc grub-pc-bin' \
                'grub-efi grub-efi-amd64 grub-efi-amd64-signed shim-signed mokutil efibootmgr' \
                'cryptsetup-initramfs cryptsetup keyutils lvm2 mdadm console-setup'; do
 read -r -a requested <<< "$packages"
 apt-get -o Dir::State::status=/dev/null -o Dir::Cache::archives="$PWD/pool/main" \
  --no-install-recommends --download-only -y install "${requested[@]}"
done
# Keep the apt working files outside the final repository.
mkdir -p ../pool-state
mv pool/main/partial ../pool-state/
if [[ -f pool/main/lock ]]; then mv pool/main/lock ../pool-state/; fi
index=dists/trixie/main/binary-amd64/Packages
apt-ftparchive packages pool/main > "$index"
gzip -9n < "$index" > "$index.gz"
apt-ftparchive -o APT::FTPArchive::Release::Origin=Debian \
 -o APT::FTPArchive::Release::Label=Debian -o APT::FTPArchive::Release::Suite=trixie \
 -o APT::FTPArchive::Release::Codename=trixie -o APT::FTPArchive::Release::Architectures=amd64 \
 -o APT::FTPArchive::Release::Components=main release dists/trixie > ../pool-state/Release
mv ../pool-state/Release dists/trixie/Release
du -sh pool/main
