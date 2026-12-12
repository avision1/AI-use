#!/bin/bash
# Executed ONLY inside the project build VM by cloud-init.
set -Eeuo pipefail
[[ -f /run/windows12-build-vm ]] || { echo 'Refusing host execution'; exit 70; }
mkdir -p /project-output
exec > >(tee -a /project-output/guest-build.log) 2>&1
export_results() {
 python3 - "$1" "${2:-final}" <<'EXPORT'
import http.client
from pathlib import Path
import sys
root=Path('/project-output')
status=int(sys.argv[1])
def upload(path):
 length=path.stat().st_size
 connection=http.client.HTTPConnection('10.0.2.2',8765,timeout=600)
 connection.putrequest('PUT','/output/'+path.name)
 connection.putheader('Content-Length',str(length))
 connection.endheaders()
 with path.open('rb') as source:
  remaining=length
  while remaining:
   block=source.read(min(1024*1024,remaining))
   if not block:raise RuntimeError('Output shortened during export')
   connection.send(block);remaining-=len(block)
 response=connection.getresponse()
 if response.status!=201:raise RuntimeError('Artifact export HTTP '+str(response.status))
 response.read();connection.close()
try:
 for path in sorted(root.iterdir()):
  if path.is_file() and path.name!='build.exit':upload(path)
except Exception as error:
 print('Artifact export failed:',error,file=sys.stderr)
 status=74
if sys.argv[2]=='checkpoint':raise SystemExit(0 if status==0 else 74)
(root/'build.exit').write_text(str(status)+'\n')
upload(root/'build.exit')
EXPORT
}
trap 'rc=$?; export_results "$rc" || true; sync; shutdown -h now' EXIT
mkdir -p /root/windows12-checks
python3 - "${WINDOWS12_BUILD_SOURCE_SHA256:?Missing frozen source digest}" <<'PYTEST'
import hashlib
import io
import sys
import tarfile
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Build source redirect refused')


limit = 32 * 1024 * 1024
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
with opener.open('http://10.0.2.2:8765/checks.tar', timeout=60) as response:
    data = response.read(limit + 1)
if not 0 < len(data) <= limit or hashlib.sha256(data).hexdigest() != sys.argv[1]:
    raise SystemExit('Frozen build source archive size or digest differs')
with tarfile.open(fileobj=io.BytesIO(data)) as archive:
    archive.extractall('/root/windows12-checks', filter='data')
PYTEST
python3 -B -m unittest discover -s /root/windows12-checks/tests -v
python3 -B /root/windows12-checks/scripts/package-desktop.py
package=$(find /root/windows12-checks/artifacts/packages -name '*.deb' -print -quit)
first_digest=$(sha256sum "$package" | cut -d' ' -f1)
python3 -B /root/windows12-checks/scripts/package-desktop.py
[[ $(sha256sum "$package" | cut -d' ' -f1) == "$first_digest" ]]
dpkg-deb --info "$package"
dpkg-deb --contents "$package"
cp "$package" /project-output/
cp /root/windows12-checks/artifacts/packages/SHA256SUMS /project-output/desktop-SHA256SUMS
export_results 0 checkpoint
export DEBIAN_FRONTEND=noninteractive
apt-get -o APT::Update::Error-Mode=any update
apt-get install -y live-build debootstrap ca-certificates curl
mkdir -p /root/windows12-build
cd /root/windows12-build
apt-get clean
df -h / /root/windows12-build /project-output
# Keep the installer package pool for offline Calamares GRUB installation.
installer=live
binary_firmware=true
case "${WINDOWS12_MEDIA:-dual}" in
 compact) binary_firmware=false ;;
 graphical) binary_firmware=false; installer=false ;;
 dual) ;;
 *) echo "Unknown media profile" >&2; exit 64 ;;
esac
echo "Extra installer firmware: $binary_firmware"
lb config --cache false --mode debian --distribution trixie --architectures amd64 \
 --binary-images iso-hybrid --archive-areas 'main contrib non-free non-free-firmware' \
 --debian-installer "$installer" --firmware-binary "$binary_firmware" --firmware-chroot true --bootappend-live 'boot=live components username=user hostname=windows12' \
 --iso-application 'Windows12 independent Linux preview' \
 --iso-publisher 'AI-use community project' --iso-volume WINDOWS12_PREVIEW \
 --mirror-bootstrap http://deb.debian.org/debian \
 --mirror-chroot http://deb.debian.org/debian \
 --mirror-binary http://deb.debian.org/debian
mkdir -p config/rootfs config/archives config/package-lists config/includes.chroot config/hooks/live config/packages.chroot
if [[ "$installer" = false ]]; then
 apt-get install -y --no-install-recommends apt-utils
 bash /root/windows12-checks/build/calamares-pool.sh
fi
cp "$package" config/packages.chroot/
# Trixie's Ark extraction dependencies recommend GCC or another C compiler.
# Keep the archive backends and dpkg-dev. live-build removes this chroot-only pin.
cp /root/windows12-checks/build/windows12-toolchain.pref.chroot config/archives/
# Keep Chromium and regular/bold Noto CJK and UI fonts. Leave the second
# browser, extra font weights and Plasma Vault available from Debian.
cp /root/windows12-checks/build/windows12-optional.pref.chroot config/archives/
# APT can regenerate these source-only caches from the existing repository
# configuration. Keep the binary package lists and AppStream metadata.
cat > config/rootfs/excludes <<'ROOTFS_EXCLUDES'
var/lib/apt/lists/*_source_Sources
var/lib/apt/lists/*_source_Sources.*
ROOTFS_EXCLUDES
# Calamares needs the versioned initrd inside the installed filesystem.
# Keep the stock block size for random reads and try x86 filtering on XZ.
if [[ "$binary_firmware" = false ]]; then
 export MKSQUASHFS_OPTIONS="-Xbcj x86"
fi
# Debian 13 supplies Calamares' hwclock (RTC write during installation) in util-linux-extra.
cat > config/package-lists/windows12.list.chroot <<'PKGS'
linux-image-amd64
util-linux-extra
live-boot
live-config
live-config-systemd
systemd-sysv
systemd-zram-generator
kde-plasma-desktop
kdeaccessibility
orca
plasma-pa
pipewire-audio
powerdevil
print-manager
libreoffice-plasma
libreoffice-writer
libreoffice-calc
libreoffice-impress
libreoffice-draw
libreoffice-math
libreoffice-script-provider-python
fonts-crosextra-caladea
fonts-crosextra-carlito
fonts-dejavu
fonts-linuxlibertine
fonts-liberation-sans-narrow
fonts-sil-gentium-basic
fonts-noto-core
fonts-noto-cjk
fonts-noto-mono
fonts-noto-ui-core
fonts-noto-color-emoji
sddm
calamares
calamares-settings-debian
chromium
python3
network-manager
plasma-nm
bluedevil
cups
system-config-printer
smbclient
kio-extras
ntfs-3g
exfatprogs
ark
okular
konsole
flatpak
plasma-discover
plasma-discover-backend-flatpak
plasma-systemmonitor
desktop-file-utils
xdg-utils
PKGS

# Add an optional low-memory X11 session without bringing in a second
# display manager or changing the installed Plasma selection.
cat > config/hooks/live/0980-light-session.hook.chroot <<'LIGHT'
#!/bin/sh
set -eu
DEBIAN_FRONTEND=noninteractive apt-get -y --no-install-recommends install \
 icewm xss-lock i3lock dunst network-manager-applet nm-connection-editor pasystray
test -x /usr/bin/icewm-session
test -x /usr/lib/live/config/0086-windows12
test -x /usr/bin/calamares-install-debian
ldconfig -X
ldconfig -p >/dev/null
test -f /usr/share/xsessions/icewm-session.desktop
test "$(readlink -f /usr/bin/x-session-manager)" = /usr/bin/startplasma-x11
apt-get clean
LIGHT
chmod +x config/hooks/live/0980-light-session.hook.chroot

# The proxy is build infrastructure only: remove any generated proxy config from ISO.
cat > config/hooks/live/0990-remove-proxy.hook.chroot <<'HOOK'
#!/bin/sh
set -eu
rm -f /etc/apt/apt.conf.d/80windows12-build-proxy
if [ -f /usr/local/share/ca-certificates/windows12-build-proxy.crt ]; then
 rm -f /usr/local/share/ca-certificates/windows12-build-proxy.crt
 update-ca-certificates --fresh
fi
find /usr/share/applications -name 'windows12*.desktop' -exec desktop-file-validate {} +
python3 -m py_compile /usr/local/bin/windows12-webapp
HOOK
chmod +x config/hooks/live/0990-remove-proxy.hook.chroot
lb build
# Return unused builder blocks to the host before duplicating the ISO for export.
fstrim -v / || echo 'Guest discard unavailable, retaining existing disk allocation'
mv live-image-amd64.hybrid.iso /project-output/windows12-amd64-preview.iso
cp live-image-amd64.packages /project-output/windows12-amd64-preview.packages
cd /project-output
sha256sum windows12-amd64-preview.iso > SHA256SUMS
