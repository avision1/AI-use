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
lb config --cache false --mode debian --distribution trixie --architectures amd64 \
 --binary-images iso-hybrid --archive-areas 'main contrib non-free non-free-firmware' \
 --apt-source-archives false \
 --debian-installer live --bootappend-live 'boot=live components username=user hostname=windows12' \
 --iso-application 'Windows12 independent Linux preview' \
 --iso-publisher 'AI-use community project' --iso-volume WINDOWS12_PREVIEW \
 --mirror-bootstrap http://deb.debian.org/debian \
 --mirror-chroot http://deb.debian.org/debian \
 --mirror-binary http://deb.debian.org/debian
mkdir -p config/apt config/package-lists config/includes.chroot config/hooks/live config/packages.chroot
cp "$package" config/packages.chroot/
# Apply only during live-build. The installed system can still install either package.
# Keep the base CJK fonts and Plasma's printer frontend and shared discovery helpers.
cat > config/apt/preferences <<'APT_PREFERENCES'
Package: fonts-noto-cjk-extra system-config-printer
Pin: version *
Pin-Priority: -1
APT_PREFERENCES
# Debian 13 supplies Calamares' hwclock (RTC write during installation) in util-linux-extra.
cat > config/package-lists/windows12.list.chroot <<'PKGS'
linux-image-amd64
util-linux-extra
live-boot
live-config
live-config-systemd
systemd-sysv
kde-plasma-desktop
kdeaccessibility
orca
plasma-pa
pipewire-audio
powerdevil
print-manager
libreoffice-plasma
fonts-noto-core
fonts-noto-color-emoji
fonts-noto-cjk
sddm
calamares
calamares-settings-debian
chromium
firefox-esr
python3
libreoffice
network-manager
plasma-nm
bluedevil
cups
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
desktop-file-utils
xdg-utils
PKGS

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
if grep -Eq '^(fonts-noto-cjk-extra|system-config-printer)(:[a-z0-9-]+)?[[:space:]]' live-image-amd64.packages; then
 echo 'Optional font weights or duplicate printer frontend were included despite build preferences' >&2
 exit 1
fi
mv live-image-amd64.hybrid.iso /project-output/windows12-amd64-preview.iso
cp live-image-amd64.packages /project-output/windows12-amd64-preview.packages
cd /project-output
sha256sum windows12-amd64-preview.iso > SHA256SUMS
