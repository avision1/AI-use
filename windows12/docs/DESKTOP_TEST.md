# Interactive contained desktop validation

## Timing first windows

The post-Preview14 harness adds `time-click X Y` for an inspected taskbar shortcut. It checks pointer bounds and performs one left click. Eight screenshots target 250, 500, 1000, 1500, 2000, 3000, 5000 and 8000 ms after release. Pair the launch-frame records in commands.jsonl with those captures in order. Inspect the first usable window and report an interval using actual elapsed_ms. A splash screen, busy cursor or password prompt is not completion. Use fresh sessions for cold starts, identical CPU and graphics settings, and public test data only. This command and its regression test await contained validation.

## Hybrid USB check

For a separate boot test, add `--usb-boot` to a live ISO run. Omit `--disk-size` and leave networking off. The harness presents the unchanged ISO through a read-only file and raw block graph as a removable USB mass-storage device. The VM has no other disk or optical drive. Verify both the boot menu and the live desktop. Record the firmware profile, ISO digest and screenshot numbers. A VM cannot validate every physical USB controller or firmware implementation.

Preview11b reached the live Plasma desktop from a read-only USB disk in the BIOS and Secure Boot profiles. See `artifacts/usb-bios-preview11b/screen-0004.ppm` for the live mount and `artifacts/usb-secure-preview11b/` for the EFI serial log and desktop capture 0002. The separate virtual DVD run completed installation. Every writable directory stays beneath this `windows12/` project.

The harness reuses containment, the shared runner lock and single-client QMP helpers from `boot-test.py` via `runpy`. It accepts either a real project ISO or a sealed successful `install-test.py` result, plus a new output directory. Installed mode opens the proven baseline read-only and writes a new disposable child. No current builder, host device, host mount or shared host directory is attached.

## Start one owned guest

Only after the existing builder has stopped, from `AI-use/windows12`, launch in a **TTY-backed** tool session:

```sh
python3 -B scripts/desktop-test.py artifacts/vm-build/windows12-amd64-preview.iso --output artifacts/desktop-review-001 --timeout 1800
```

The existing authenticated project QEMU/SeaBIOS toolset must be prepared already. The harness uses software emulation, `pc,accel=tcg,smm=off`, two virtual CPUs, 4096 MiB default memory, explicit VGA and an emulated USB tablet for absolute pointing. No host GPU, USB device or physical block device is attached. The ISO is read-only and its SHA256 is recorded. BIOS testing does not certify UEFI or Secure Boot.

Optional flags:

- `--cpu-profile max|Nehalem` selects one fixed TCG CPU model (default `max`). `--video standard|virtio` selects standard VGA or plain 2D virtio-vga (default `standard`), with the corresponding authenticated project-local VGA ROM. No GL renderer, host GPU, passthrough or arbitrary QEMU fragment is accepted. These diagnostic options apply to both live and installed-child modes and are recorded in provenance. They do not change ISO bytes or imply that any selected combination passed a desktop test. A planned clean-ISO test uses `--cpu-profile Nehalem --video virtio`; review its actual captures before claiming success.

- `--disk-size 24G` creates a **new** `disposable-install.qcow2` within the new live-ISO output directory. Sizes8G–128G are accepted. The disk is retained after shutdown. This does not automate or certify installation; installed mode uses the separate proof-based path below.
- `--network user` explicitly enables QEMU user-mode NAT with one emulated NIC. Default is `--network none`. There are no forwards, host filesystem shares, clipboard or authentication integration. NAT does not import this environment's managed proxy or CA configuration, so Internet access may still fail in a restricted environment. Never disable TLS checks to make a web test pass.
- `--memory` accepts1024–8192MiB. `--timeout` accepts1–7200seconds, default1800. The guest-session deadline includes QMP handshake and interaction; cleanup has additional bounded QMP/process waits. Initial ISO hashing occurs before the guest starts.

All paths are checked before output creation. Internal symlink aliases, escaping paths, existing output directories/files, invalid ISO signature, missing tools and non-TTY input are refused. At least1GiB free is required without a disk,8GiB with a new disk. Screenshots additionally require512MiB free; these are conservative starting guards, not storage reservation. The shared builder `runner.lock` is held for the whole session and cleanup; live/ambiguous legacy QMP controls also refuse a launch. Do not run other project VMs concurrently.

## Inspect an installed desktop without modifying its proven baseline

First complete the contained installation and ISO-free one-shot proof in [INSTALL_TEST.md](INSTALL_TEST.md). Then start a new **TTY-backed** desktop session using that successful run's `result.json`:

```sh
python3 -B scripts/desktop-test.py --installed-result artifacts/install-review-001/result.json --output artifacts/installed-desktop-review-001 --timeout 1800
```

Supply either the live ISO positional argument or `--installed-result`. Installed mode refuses `--disk-size` and never accepts an arbitrary existing disk. The prior result must report successful installer completion, ISO-free disk boot, the disabled one-shot proof service and its reported completion stamp. Its exact single serial token, package version and graphical-target/SDDM/configuration audit must agree with the report and both retained phase commands. Both phase results must have exited0 without timeout. Prior phase PIDs must be absent; a reused or otherwise live PID is conservatively refused. The shared runner guard also refuses an active project VM before source validation or output creation.

The result, phase command records, serial log, original ISO and baseline disk must be regular project-contained files without symlink aliases or multiple hard links. The ISO must still match its recorded SHA256 and the installer block graph. The baseline must match `installed_disk` (`path`, `sha256`, `bytes`, `device`, `inode`, `mtime_ns`) sealed by the current installer controller after shutdown, and match both phase block graphs. Older unsealed results are refused; obtain a new successful installation proof. The baseline must be a clean standalone qcow2 without backing or external-data features. Missing, contradictory, duplicated or ambiguous evidence is refused before creating output or a child.

The controller creates a new `installed-desktop.qcow2` with the proven disk as its backing image. It attaches only this child and an explicitly read-only baseline graph; the baseline's own backing is explicitly disabled. The boot command uses the disk boot order and attaches no ISO, direct kernel or initrd. Network remains off unless `--network user` is explicitly selected. At least8GiB free is required. The baseline's SHA256 and full immutable stat identity are checked again before child creation, immediately before launch and after owned-process cleanup. A change produces a failed `baseline-changed-not-certified` result. Reading can update access time, which is deliberately excluded from the identity. Keep the baseline and its original path with the retained child; the child is not standalone.

Use captures and bounded input below to inspect SDDM, log in using only the public disposable account documented by the installation harness, and exercise the installed desktop gates in [DESKTOP_AUDIT.md](DESKTOP_AUDIT.md). The prior one-shot proof has disabled itself, so this boot can remain at the graphical desktop. A prior configuration proof, successful QMP interaction or screenshot does not certify login, application behavior or overall usability. All new guest verification flags start and remain false pending separately reviewed evidence.

## Operate through the existing TTY handle

Send newline-terminated commands to that harness's supervising tool handle; do not attach another QMP client. An initial screenshot is collected after handshake.

| Command | Behavior |
|---|---|
| `screenshot` or `shot` | Save the next `screen-NNNN.ppm`, validate its P6 pixels and print its absolute path/dimensions. Inspect that actual image before choosing UI actions. |
| `status` | Print the owned emulator's QMP status. Running is not evidence of a usable guest. |
| `keys ctrl+alt+t` | Send one chord,1–8 distinct supported QEMU qcodes joined with `+`. Examples: `keys ret`, `keys alt+f2`, `keys meta_l`, `keys ctrl+l`. There is no arbitrary QMP/HMP or host shell command interface. |
| `text Public test document` | Type1–256 printable ASCII characters using a fixed US keyboard mapping. Leading/trailing payload spaces are preserved. Enter/newline is separate: `keys ret`. Verify a simple disposable echo field first; layout, Caps Lock and TCG timing can affect text. Unicode/non-US input is not implemented. |
| `click 120 240` | Click a pixel coordinate with the left button; optional final token `left`, `middle` or `right`. A fresh screenshot is retained first. Coordinates must fit that framebuffer, and a changed display size rejects the click so the new image can be reviewed. Coordinates map to QMP absolute range0–32767 through the USB tablet. |
| `help` | Print the fixed command summary. |
| `stop` | End interaction and stop only the guest created by this process. Its optional disposable disk and evidence remain. |

To open a selected file reliably, use a reviewed `click` followed by `keys ret`. Two `click` commands may produce a double-click, but their intervening safety captures can exceed the guest's double-click interval; no timing success is promised. A screenshot also does not prove that a target remained unchanged. A terminal inside the guest can be operated using these same input methods, but no command is executed by a host shell. The guest exposes only the selected live-ISO/new-disk or installed-child arrangement; no physical devices are present.

**Public disposable data only.** Command logs redact key/text payloads, but screenshots show guest contents and the TTY may echo input. This harness provides no private credential entry, secret redaction, secure login handoff or authenticated Microsoft account testing. Do not type real passwords, tokens, personal documents or other private material. Authenticated Office acceptance requires a separate suitable human-controlled workflow; unauthenticated landing pages are not a substitute.

## Evidence and termination

- `run.json`: immutable startup provenance, PID, exact QEMU command, source ISO hash, network mode, timeout and new-disk path. Installed mode also records the source result/phase/serial hashes, proof token/configuration, baseline hash/stat identity and new child path. The recorded command shows the actual ISO-free block graph.
- `commands.jsonl`: accepted/rejected command metadata and input payload lengths/counts, with text/key payloads redacted.
- `qmp-events.jsonl`: replies and events observed by the sole reused QMP client. The helper records responses, not typed request arguments.
- `screen-NNNN.ppm`: retained binary framebuffer captures, including the extra safety capture before clicks. QEMU's P6/255 header, dimensions and exact pixel length are checked.
- `serial.log`, `qemu.log`, `qemu-debug.log`: guest/emulator diagnostics. A live ISO may have no serial console; silence is not a failure or success.
- `result.json`: termination outcome, captures, QEMU return code and errors, plus `baseline_unchanged` after installed-mode cleanup. Setup failures after output creation also retain a result. `boot_verified`, `login_verified`, `install_verified` and `workflows_verified` remain **false**; a reviewer must create separate evidence-based validation results. Prior proof is nested in source provenance and does not become a new GUI success claim.

`stop`, stdin EOF, Ctrl+C, deadline and failures all enter owned-process cleanup. QMP quit is attempted first, then bounded terminate/kill fallbacks on the stored `Popen` object; no name-based process killing occurs. The lock remains held until cleanup and result writing finish. An external kill or environment teardown can bypass this controller: inspect recorded PID/command, lock/QMP state and evidence before another run. Do not reuse the output directory or assume an unknown tool handle means termination.

Exit0 means the interaction ended normally or the emulator exited0, not that any workflow passed. Timeout returns124, interrupt130 and caught failures1. `-no-reboot` means a guest reboot request can end this emulator rather than starting a second boot; record that distinction. Installed GUI acceptance still needs reviewed login/application evidence from this ISO-free child boot.

## Review and validation status

The installed-mode suite in `tests/test_installed_desktop.py` skips outside `/run/windows12-build-vm`. It uses project-local synthetic evidence to check producer seal compatibility, tampered/replaced disks, changed ISOs, incomplete and ambiguous proof, source aliases, indirect qcow2 refusal, active runners/PIDs, command construction, child creation and false guest-verification flags. The child creation/session test mocks QEMU and qemu-img; it does not boot a guest or validate a real disk image. Run the suite only in the disposable contained test VM. Real ISO boot, installation, SDDM/login, input accuracy and application workflows remain runtime gates; retain exact failures rather than changing flags to claim success.

QMP interfaces and qcodes were checked against official primary documentation: [QEMU QMP reference, send-key and input events](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html#command-send-key), [input-send-event](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html#command-input-send-event), and [QKeyCode enumeration](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html#enum-qkeycode). The documentation defines simultaneous key arrays and absolute coordinates0–0x7fff; actual input behavior with the project's QEMU8.2 toolset remains a runtime gate. Attempts to retrieve the exact v8.2 source through web URLs were unavailable, so no claim of source-level version certification is made.

## Explicit hardware acceleration and normal UEFI inputs

New source options (guest/runtime validation queued): `--accelerator tcg|kvm` defaults to TCG. `--cpu-profile host` requires explicitly selected KVM and an existing readable/writable character device at /dev/kvm; there is no host setup or fallback. No hostGPU/pass-through is enabled. Selected profiles and actual command are retained.

For a live ISO, `--firmware-profile uefi` verifies plain OVMF CODE4M, original empty VARS4M and firmware descriptor against the authenticated ovmf archive/lock. It uses read-only CODE plus a fresh output-local writable VARS copy, checks original inputs after cleanup and records the final VARS seal. Normal UEFI does not certify Secure Boot. The default remains BIOS, and D-I `--installed-result` UEFI requests remain refused. Actual input preparation passed under `.work/uefi-input-verification-001`; no VM was started by that preflight.

For Secure Boot, use `--firmware-profile uefi-secure` and a fresh output directory. Select `--accelerator kvm --cpu-profile host` for the previously validated live configuration, or `--accelerator tcg --cpu-profile max` to check the same firmware under software emulation. Both authenticate the enrolled OVMF descriptor, its CODE alias and the enrolled VARS template against the locked OVMF package. QEMU runs Q35 with SMM and secure pflash, a read-only CODE image and an output-local writable copy of the variable store. The selected accelerator must provide SMM. A live boot can use the ISO alone. For a Calamares installation, add `--disk-size 20G` to attach a fresh disposable disk. [EDK II OVMF setup](https://github.com/tianocore/edk2/blob/edk2-stable202402/OvmfPkg/README)

From the booted guest, use the following commands to record `SecureBoot=1`, `SetupMode=0` and the kernel lockdown mode. The EFI variable payload follows a four-byte attributes field.

```sh
sudo od -An -j4 -N1 -tu1 /sys/firmware/efi/efivars/SecureBoot-*
sudo od -An -j4 -N1 -tu1 /sys/firmware/efi/efivars/SetupMode-*
cat /sys/kernel/security/lockdown
```

Record whether the desktop opens and whether lockdown is active. If `mokutil` is available, `mokutil --sb-state` provides a cross-check. A firmware or shim security error is failure evidence. Record the ISO digest and enrolled template digest with the result. [Debian Secure Boot](https://wiki.debian.org/SecureBoot)

## Review a manually installed disk

`scripts/manual-disk-review.py --live-result artifacts/<clean-live-with-new-disk>/result.json --output artifacts/<new-review> --accelerator kvm --cpu-profile host --video virtio` accepts only exact prior live-harness provenance and its own fixed disposable-install.qcow2. It requires a clean stopped result, shared lock, absent prior PID/listener, exact original command and unchanged ISO. It seals the standalone disk and boots a new writable child above an explicitly read-only baseline. The VM has no ISO, host filesystem shares or network interface by default. It records mode `manual-disk-review` and source kind `manual-live-disk`. Review installation, login and workflows separately and preserve the original baseline.

For an older recording where a pending QMP response timed out as the guest exited, add `--recover-guest-shutdown` only after reviewing the report. The recovery requires QEMU exit status 0 and a final guest shutdown or reboot event within the recorded run. It preserves the original failed result and seals the event log in the new review record. The application still requires separate desktop and installation evidence.

For an installed networking or update check, add `--network user` to this command. It attaches one emulated Ethernet NIC through QEMU user-mode NAT and records that choice in the run and result. The guest has no forwarded inbound ports or host shares. Keep package signature and TLS checks enabled when testing repository access.

For a persistence check, add `--allow-reboot` to the manual installed-disk review. Use the guest desktop's restart action or `systemctl reboot` inside the guest, then log in and verify the same file or setting. The same QEMU process, writable child, runner lock and session deadline cover both boots. Capture evidence on both sides of the reboot. The default manual review and all live and D-I review commands retain `-no-reboot`.

The default remains BIOS. Match the live firmware profile with `--firmware-profile uefi` or `--firmware-profile uefi-secure`. To validate a single configuration end to end, use the live run's accelerator and CPU settings again. The source must retain matching startup, final-result and firmware-verification records, unchanged original firmware inputs, and the sealed **final** live `uefi-vars.fd`. The controller reconstructs the original QEMU command, reauthenticates the locked firmware package and copies those final VARS bytes into a fresh private output-local writable file. The ISO-free boot uses read-only authenticated CODE, the new VARS copy and the new disk child. Original disk, VARS, firmware and provenance seals are rechecked before launch and after cleanup under the shared runner lock. For Secure Boot, repeat the EFI variable and lockdown checks in the installed guest. These checks establish the boot policy for the resumed VM.

Normal UEFI Calamares installation and ISO-free boot evidence is recorded in [the handoff](../HANDOFF.md#restart-checkpoint--2026-11-20). Secure Boot Calamares and ISO-free boot require their own runtime evidence.


The integrated manual-UEFI and clock-source candidate passed all87 tests inside the disposable guest, deterministic preview4 packaging/dpkg and confirmed shutdown: artifacts/overlay-check-1c5ce6050a112c056f393ef804426e5e, sourceSHA2561ff780bdf3f646fded697968b8edf4a880e2cc8630c4987d9324f615b64ac419. Actual UEFI boot/install/continuation remains a separate runtime gate; current live boot test55315 is not yet a pass. This does not validate the separate in-progress fresh-builder integration.

The later integrated fresh-builder/QMP safeguards also passed the complete97-test contained run with the same deterministic package and confirmed shutdown: artifacts/overlay-check-196e24e1e16eef4083a3ff138c4ab309, sourceSHA2567e609eb2cef6c8fde337c4566a4d93a63fedac5011a33158fba07e6182e8f61a. docs/UEFI_PREVIEW4.md now records actual normalUEFI live desktop/guide boot and unchanged firmware after clean shutdown. Neither establishes UEFI installation or corrected-ISO acceptance.
