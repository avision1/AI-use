# Runbook

## Source-only recovery — 2026-12-12

The user requested removal of the local checkout and generated Preview14 ISO. The source and project notes matched GitHub main at `2de5f52` before this update. On a new request, use a fresh sparse clone of main and run `git sparse-checkout set windows12`. Rebuild the ISO using RUNBOOK.md before testing. The earlier ISO retention and verification instructions below are historical. No new guest tests were run during cleanup.

## Preview14 restart after cleanup

Stopped at user request. Only resume on a new instruction. From windows12 verify the single ISO with the command in HANDOFF.md. Recreate the [contained environment](#contained-setup) and use `python3 -B scripts/build-tools.py` for authenticated local VM tools. Use the firmware profile separately for UEFI. No existing builder disk, VM disk, log, checks.tar or tool cache survives. Use a new output path per run, one low-priority guest and at most four permitted host threads. Confirm free RAM, free disk, project allocation below 30 billion bytes and no active guest before each launch.

For an offline BIOS repeat in a TTY with KVM available on this host, run

```sh
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -Bu scripts/desktop-test.py artifacts/vm-build-preview14/windows12-amd64-preview.iso --output artifacts/preview14-bios-repeat01 --disk-size 20G --timeout 5400 --memory 2048 --accelerator kvm --cpu-profile host --video standard --firmware-profile bios
```

Complete Calamares on the disposable disk only and allow guest shutdown. Verify result.json and free lock, then start an ISO-free child in a TTY

```sh
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -Bu scripts/manual-disk-review.py --live-result artifacts/preview14-bios-repeat01/result.json --output artifacts/preview14-installed-repeat01 --timeout 3600 --memory 2048 --accelerator kvm --cpu-profile host --video standard --firmware-profile bios
```

Inspect login and shortcuts. Verify baseline_unchanged before retiring the child. The earlier rebuild instructions concern new media only. Never overwrite the retained ISO or assume removed input files remain available.

## Preview13 graphical edition — 2026-12-12 UTC

Use `--fresh-run NEW_LABEL --graphical-only --accelerator kvm --cpu-profile host --vcpus 4` with build-vm.py. The media profiles are mutually exclusive. Preserve the corresponding checks.tar. For an independent repeat of the audit run `python3 -B scripts/audit-iso.py artifacts/vm-build-preview13/windows12-amd64-preview.iso --source-archive .work/builder/runs/preview13/checks.tar --output artifacts/audit-preview13-repeat01 --in-place` in the contained environment with a fresh output directory. Verify offline Calamares, ISO-free boot and user login separately. The lighter session is available from the SDDM session selector. Use a new child for each desktop measurement.

## Preview11b comparison — 2026-12-11

After checking the project allocation, RAM and runner lock, use the contained environment and a new output directory in a TTY. Run `nice -n 19 ionice -c 3 taskset -c 10-11 python3 -Bu scripts/manual-disk-review.py --live-result artifacts/calamares-secure-preview11b/result.json --memory 2048 --firmware-profile uefi-secure --measurement-script --output artifacts/installed-secure-2g-preview11b-repeat01 --timeout 3600 --accelerator kvm --cpu-profile host --video virtio`. Never reuse the output path. The retained offline test account uses automatic login. Measure before opening the launcher, repeat near six minutes and keep the session unlocked. Preserve reports and confirm baseline_unchanged before removing the child.

## Preview11 compact build

From the contained environment after the storage checks, use a new run name for each build. The corrected run uses `nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/build-vm.py --fresh-run preview11b --compact --accelerator kvm --cpu-profile host --vcpus 4`. Confirm the new descriptor and start the storage monitor in its own TTY. Both profiles retain Debian Installer and the Calamares boot packages. Omit `--compact` to include an extra firmware collection for Debian Installer. The compact live system still has firmware. Prefer Calamares from the live desktop.

After exit 0 and shutdown, run `python3 -B scripts/audit-iso.py artifacts/vm-build-preview11b/windows12-amd64-preview.iso --source-archive .work/builder/runs/preview11b/checks.tar --output artifacts/audit-preview11b --in-place` with the matching run name and unused output directory. Review the ISO digest, both firmware entries and package evidence before using the dry run and apply modes of `scripts/retire-builder-disk.py`. The compact profile requires interactive Calamares installation and ISO-free manual disk review.

## Current storage budget — 2026-12-11

From the contained environment, run `du -sx -B1 .`, `df -B1 .` and `free -h` before each VM. The fresh builder requires at least 24 GB of project headroom below 28 GB, so begin with at most 4 GB allocated. Check again after downloads. Start `python3 -B scripts/build-monitor.py --auto-cleanup` alongside the active builder. Exports of at least 1 MiB must fit below the pause threshold. Budget later audits and installations separately. Record the builder allocation before and after guest trim, then retire the stopped disk after successful export and audit. Keep total usage below 30,000,000,000 bytes throughout.

## Repeat the Preview6 2 GiB installed profile

Preview6 has an audited ISO and a stopped Secure Boot Calamares baseline with its final NVRAM. The first installed review passed under KVM. Check the shared runner lock, filesystem and project allocation before starting a fresh child. Use the [contained environment](#contained-setup) and the approved execution path with the existing KVM device. Keep the guest offline for the matched resource comparison. [Build and installed evidence](HANDOFF.md#preview6-iso-export-and-audit--2026-11-29)

```sh
nice -n 19 ionice -c 3 taskset -c 10-11 python3 -Bu scripts/manual-disk-review.py \
  --live-result artifacts/calamares-secure-preview6/result.json \
  --output artifacts/installed-secure-2g-preview6-repeat-001 --memory 2048 \
  --accelerator kvm --cpu-profile host --video virtio --firmware-profile uefi-secure
```

For the Preview5 comparison, select `artifacts/calamares-secure-preview5-retry/result.json` and a new output path. Use a fresh child for each first-login sample and keep each stopped result and its metrics. Check project space before opening the next child. [Measurement procedure](docs/RESOURCE_EFFICIENCY.md#compare-installed-guests)

## Managed session without KVM or network sockets

Inspect `/dev/kvm`, `taskset -pc $$`, `free -h`, `du -sx -B1 .` and `df -B1 .` before scheduling a guest. On the 12-logical-CPU, 15 GiB session on November 29, the project used CPUs 10–11 at niceness 19 and idle I/O priority. The overlay guest uses 2 GiB of RAM. A desktop guest uses 4 GiB. Check free RAM and storage between guests, keep at most one guest running, and keep total project allocation below 30 GB.

From the contained environment, run the offline preflight with cached authenticated tools and a pinned cloud image:

```bash
nice -n 19 ionice -c 3 taskset -c 10-11 python3 -B scripts/check-overlay-vm.py --offline
```

This mode exports a checksum-matched desktop package and needs no network sockets. The pinned cloud guest can spend two minutes waiting for its network-online service before cloud-init runs the checks. The full ISO builder needs a loopback listener on port 8765 and a working path to Debian package repositories. When those are available, continue with the [preview5 gates](#resume-preview5-after-the-six-minute-checkpoint). Select `--accelerator tcg --cpu-profile max` and omit `--vcpus 4` on a host without KVM. Use the same accelerator and CPU model for each paired live and installed Secure Boot session.

## Resume preview5 after the six-minute checkpoint

No preview5 full build has started. The retained reference is `artifacts/vm-build-clockfix-003/windows12-amd64-preview.iso`, SHA256 `df8b15f269e4876d9ee1468e7912fdd87edc6a86bbe4eb21b4d6e28654f95d54`. Start with [the current handoff](HANDOFF.md#daily-drive-validation--2026-11-20) for the 106 passing source checks, retained evidence and stopped job state. Reconcile the runner lock and QMP before starting a VM. The 30 GB limit applies to total local project allocation. Check `du -sx -B1 .` and `df -B1 .` before the build and each further allocation. Keep one VM active and leave SSD headroom.

From `windows12/` with the [contained environment](#contained-setup), verify that the source check for the exact candidate passed and its VM shut down. If a build input or covered source changed, run `nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/check-overlay-vm.py` and wait for its result. Preserve the report and package proof before reclaiming the disposable check disk. With `.work/builder/runs/preview5` and `artifacts/vm-build-preview5` both unused, launch the fresh builder, then start the monitor in a separate TTY once `active-build.json` records `preview5`.

```bash
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -Bu scripts/build-vm.py --fresh-run preview5 --accelerator kvm --cpu-profile host --vcpus 4
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/build-monitor.py --interval 60 --auto-cleanup --project-byte-limit 28000000000
```

The default 28 GB early guard leaves room below 30 GB. If the monitor pauses the guest, confirm QMP status and resolve the allocation before any explicit resume. It does not cover growth between polls or later audit and installation work, so budget those steps separately. After the builder and monitor stop, require `build.exit` of `0` and a matching ISO checksum. Use the stored authenticated ISO tools, or prepare them with `python3 -B scripts/build-tools.py --profile iso` if absent.

```bash
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/audit-iso.py artifacts/vm-build-preview5/windows12-amd64-preview.iso --source-archive .work/builder/runs/preview5/checks.tar --source-lock .work/builder/runs/preview5/build-source.sha256 --output artifacts/audit-preview5
```

Preserve a passing audit result, report and checksums before reclaiming its extracted SquashFS. Before allocating both installer disks, check whether the completed preview5 builder disk can be retired. Keep the export, frozen source, reports, signed inputs and all disk baselines still in use, and verify backing chains and stopped owners before deleting any disk. Prepare authenticated OVMF with `python3 -B scripts/build-tools.py --profile firmware` if required. Run the following commands one at a time in separate TTY sessions. Keep Calamares completion and RTC log evidence, confirm a clean live shutdown, and retain the recorded live disk and final NVRAM seal before starting the installed review.

```bash
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/desktop-test.py artifacts/vm-build-preview5/windows12-amd64-preview.iso --output artifacts/calamares-secure-preview5 --disk-size 20G --accelerator kvm --cpu-profile host --video virtio --firmware-profile uefi-secure --timeout 7200
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/manual-disk-review.py --live-result artifacts/calamares-secure-preview5/result.json --output artifacts/calamares-secure-installed-preview5 --accelerator kvm --cpu-profile host --video virtio --firmware-profile uefi-secure
```

Record `SecureBoot=1`, `SetupMode=0` and kernel lockdown from both guests. Confirm the installed guest booted without the ISO, mounts its own root and EFI partitions, logs into Plasma, and opens Windows12 Guide from the fresh profile's taskbar. After shutdown, confirm the original disk, NVRAM and firmware seals. Use the same process for BIOS revalidation with empty output paths and a new disposable disk.

```bash
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/boot-test.py artifacts/vm-build-preview5/windows12-amd64-preview.iso --output artifacts/bios-menu-preview5 --timeout 75 --interval 15
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/desktop-test.py artifacts/vm-build-preview5/windows12-amd64-preview.iso --output artifacts/calamares-bios-preview5 --disk-size 20G --accelerator kvm --cpu-profile host --video virtio --firmware-profile bios --timeout 7200
nice -n 19 ionice -c 3 taskset -c 8-11 python3 -B scripts/manual-disk-review.py --live-result artifacts/calamares-bios-preview5/result.json --output artifacts/calamares-bios-installed-preview5 --accelerator kvm --cpu-profile host --video virtio --firmware-profile bios
```

Review guest evidence before recording a pass, and push source and evidence summaries at each completed gate. See [the desktop test guide](docs/DESKTOP_TEST.md#review-a-manually-installed-disk) for evidence capture, optional networking and reboot checks.

## Rebuild after local removal

The archive in [LOCAL_REMOVAL.md](docs/LOCAL_REMOVAL.md) preserves the original preview and selected evidence. The old builder disk was removed. Start the corrected candidate with a new run name. Leave the archived ISO and evidence remote unless a specific validation or debugging step needs them.

From `windows12/`, use the project-local environment in [Contained setup](#contained-setup). First check that this shell can reach the signed host package index and the Debian target repository. For the current Noble-based Mint host:

```bash
curl -fsSI --max-time 10 https://archive.ubuntu.com/ubuntu/dists/noble/InRelease
curl -fsSI --max-time 10 https://deb.debian.org/debian/dists/trixie/InRelease
```

Once access works, prepare just the VM tool profile and use the contained overlay check before allocating a full build disk:

```bash
python3 -B scripts/build-tools.py
python3 -B scripts/build-vm.py --prepare
python3 -B scripts/check-overlay-vm.py
```

Add `--probe-proxy` to the overlay check when the build uses an inherited HTTPS proxy. The probe verifies the guest can reach signed Debian metadata through that proxy.

After a passing guest check and confirmed VM shutdown, set `build_run` to an unused run slug. Use `python3 -B scripts/build-vm.py --fresh-run "$build_run" --accelerator kvm --cpu-profile host` when the existing KVM device is accessible. Otherwise select TCG explicitly with `python3 -B scripts/build-vm.py --fresh-run "$build_run" --accelerator tcg --cpu-profile max`. Check the current [handoff](HANDOFF.md#restart-checkpoint--2026-11-20) for existing jobs, and budget free space for the builder disk, export and disposable validation before launch. Run only one VM at a time. Prepare ISO inspection tools after a real export and firmware tools when the UEFI gate is next.

Use `python3 -B scripts/build-monitor.py --interval 60 --auto-cleanup` during the full build for the existing temporary-copy cleanup and free-space safeguard. After each stopped gate, save its result, logs, checksums and provenance. Reclaim only reviewed disposable disks and derived copies after checking that no process or backing chain uses them and that no pending gate needs them. Keep authenticated inputs or caches while they save a planned download or enable reconstruction. Keep the current candidate and the installation baseline until their acceptance checks finish. Push reviewed Windows12 source and evidence summaries to main at each meaningful checkpoint with a nonforced update. Keep large runtime files out of Git.

`clockfix-002` is occupied by the interrupted run. For low-priority work on this host use `nice -n 19 ionice -c 3 taskset -c 8-11`. The original gaming limit used just CPU 11. Check the allowed CPU list before reusing that prefix on another host. After `clockfix-003` exports a real ISO and the builder exits successfully, the follow-on session prepares ISO tools with `python3 -B scripts/build-tools.py --profile iso`, then runs `python3 -B scripts/validate-after-build.py` for the content audit and BIOS capture under the same resource limits.

For this run the user authorized 30 GB of total local project allocation, with space left free on the SSD and host responsiveness maintained. Use `du -sx -B1 .` and `df -B1 .` from `windows12/` to check both limits before allocating a new VM disk or retaining a large derived copy. Use the existing runner and monitor for active jobs and avoid overlapping heavy stages.

After reviewing the BIOS captures and confirming that guest and queue have stopped, prepare authenticated OVMF with `python3 -B scripts/build-tools.py --profile firmware`. For the normal UEFI Calamares gate, use a TTY and run the following commands one at a time under the same resource limits. Run the installed-disk review after Calamares completes, its session log is exported, and the live guest has shut down cleanly.

```bash
python3 -B scripts/desktop-test.py artifacts/vm-build-clockfix-003/windows12-amd64-preview.iso --output artifacts/calamares-uefi-clockfix-003 --disk-size 24G --accelerator kvm --cpu-profile host --video virtio --firmware-profile uefi --timeout 7200
python3 -B scripts/manual-disk-review.py --live-result artifacts/calamares-uefi-clockfix-003/result.json --output artifacts/calamares-uefi-installed-clockfix-003 --accelerator kvm --cpu-profile host --video virtio --firmware-profile uefi
```

Keep evidence of the UEFI live session, the EFI partition and completed Calamares installation on the disposable disk, and the RTC step result in the installer log. In the ISO-free session, confirm EFI mode, the installed root and mounted EFI system partition, and the public test account login. Check the original disk and live NVRAM seals after shutdown. See [the desktop test guide](docs/DESKTOP_TEST.md#review-a-manually-installed-disk).

Those UEFI sessions have completed. Their output paths are occupied and preserved as evidence. See [the current handoff](HANDOFF.md#restart-checkpoint--2026-11-20) and [the preview5 procedure](#resume-preview5-after-the-six-minute-checkpoint) before starting another VM.

## Current status — complete local removal requested

The user requested removal of the entire local Windows12 working directory, VM disks, ISO, tools, caches and temporary files, while retaining the global continue skill. This supersedes every older instruction below about retained local disks or resuming `clockfix-001`. Source is preserved on GitHub main; the preview ISO, 614 selected evidence/input files, frozen source snapshots and unapplied drafts are archived in the GitHub draft release `windows12-local-archive-20261106`. See `docs/LOCAL_REMOVAL.md`. After verified upload and cleanup, no local VM continuation is available; rebuild in a new contained environment. Shared parent Git metadata is retained to preserve unrelated repository history.


## Current handover — corrected build stopped

Sole project: `/home/avision/gitclone/AI-use/windows12/`; Linux Mint22.3/Noble x86_64; current free space approximately60GiB. Current main before these handoff edits was `ed2d15e92484aabbe2a664745e2a3fc92bed5249`. The user's stop request deliberately ended corrected build `clockfix-001` during SquashFS compression. Guest shutdown was clean. Owner1524 exited1 because no successful build/export marker existed; monitor7783 exited0; validation queue64013 exited130. A fresh process check found no build/QEMU/monitor/validation process; `python3 -B scripts/probe-qmp.py status` reports no QMP listener.

No corrected ISO exists. Queue result is `interrupted` with all acceptance flags false; no `build.exit` exists in `artifacts/vm-build-clockfix-001/`. Preserve `.work/builder/runs/clockfix-001/build.qcow2`, its source lock/archive, active descriptor and logs. Frozen `checks.tar` SHA256 is `71603060b1d11c0f27107230e4374bee710de7fb93aca82286a757d2f6593ad5`. The current fresh-run CLI has no named-run resume support. Never use legacy `--resume` for this disk, reuse its occupied slug, rename the run into a legacy path or bootstrap over it.

**Next safe action:** perform a read-only inspection of the retained guest's live-build stage, then either implement and validate an explicit named-run continuation or choose a fresh never-used slug for a full build. Preserve the partial disk until a replacement passes acceptance; do not remove caches or original evidence that accelerate/enable near-term work. The manual network/reboot proposal is only static-checked, remains ignored at `.work/manual-network-development/`, and must not be used until integrated and guest-tested.

The only existing ISO is `artifacts/vm-build/windows12-amd64-preview.iso`, SHA256 `7d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c`. It has recorded BIOS install/ISO-free desktop, Calamares installation/basic workflows and UEFI live boot. It predates the `util-linux-extra`/`hwclock` fix; corrected ISO, UEFI installation, Secure Boot, physical hardware and broader workflow acceptance are pending. See current `HANDOFF.md` before any runtime operation.

## Historical checkpoint — corrected ISO build was active (superseded)

Latest source main before this checkpoint: 1ba180e2a5b5bf4bc1592bd7b07ee3efb3bb0641. The corrected full build IS RUNNING, owner root session1524, .work/build-clockfix-001.log. Actual KVM/host machine pc,accel=kvm,smm=off; new disk .work/builder/runs/clockfix-001/build.qcow2, exports artifacts/vm-build-clockfix-001/. Frozen source .work/builder/runs/clockfix-001/checks.tar SHA25671603060b1d11c0f27107230e4374bee710de7fb93aca82286a757d2f6593ad5. Shared .work/builder/active-build.json pins nonce57315f684b2257f2bbdde8d36c8c790f (descriptor SHA25694eeaa1548aa9dd3a926a9f8bf4ecc9358bde304d5abcc136a26f1b7ae63bd34). Monitor session7783 (--interval60 --auto-cleanup, no console ringbuffer redirection) follows that descriptor. Sequential audit/BIOS capture queue64013, log.work/validation-clockfix-001.log, output artifacts/candidate-gates-1793996532448507789/, currently waiting for builder stop. It does NOT queue slow default D-I installation; require fresh actual corrected-ISO Calamares/UEFI installed-disk acceptance separately. Do not launch another VM or edit frozen build/controller source while these jobs are active.

All97 tests/package/shutdown passed before launch. The actual builder reran97 tests and is unpacking the desktop, including util-linux-extra2.41.5-0+deb13u1. No corrected ISO exists yet. Original ISO, old frozen source, successful D-I/Calamares baselines and firmware inputs remain unchanged. Exact next action: poll1524/7783/64013 and selected run logs/results; only after real export and stopped builder/queue test the NEW ISO. Never mistake the original successful artifacts/vm-build/build.exit for this new run.

Storage policy: keep authenticated tools/debs/indexes, pinned cloud backing image and useful near-term caches. User explicitly requests timely cleanup of unnecessary local artifacts. Parent verified sole actual QEMU129330 opens only current clockfix disk and pinnedcloud, then removed11 obsolete failed/disposable disks and duplicate extractedSquashFS, reclaiming10.34GiB; logs/source/provenance retained. Cleanup manifest.work/storage-cleanup-1793996702435125858.json and docs/STORAGE_CLEANUP.md. Do not try to resume removed failed disks. Retire the old20GiB completed builder and superseded successful baselines only after replacement acceptance/input preservation, rather than forgetting them; keep current caches to avoid repeated downloads. Available space was70GiB after cleanup and ongoing growth. Parent README corrected to measured milestones; no host packages, physical disks or boot settings changed.

Separate user-authorized global continue-skill setup COMPLETED and validated: /home/avision/.agents/skills/continue/SKILL.md, compatibility symlink ~/.codex/skills/continue, single globalAGENTS fallback; oldinstallertext backupcontinue.backup-20261106T202934221697Z. Parent readback confirmed. No restart/build interruption. These explicit global skill writes are outside ISO project scope; never broaden ISO writes beyond windows12 on that basis.


## Latest checkpoint — Calamares BIOS installation and installed GUI observed

This supersedes older active-job descriptions. Current published checkpoint: 0cfa4b70d00cdf78309388aaff95eeb714298685. Sole project /home/avision/gitclone/AI-use/windows12; supported Mint22.3/Noble; all project storage remains contained. No physical disk, host-package or boot-setting changes. UEFI live session55315 completed0/guest-exited: original firmware inputs unchanged, no cleanup/firmware error, finalVARS540672bytes SHA2564428c124743be542a4a85c5852f2aff5345c6b9c8bfc6959a1d73496cc44f814. Actual UEFI GRUB/default Wayland/liveoverlay/zero failedunits and offline Firefox Welcome observations passed; no UEFI installation/SecureBoot claim. Source-check47507 completed0: all97 guest tests, deterministic package/dpkg and confirmed shutdown passed in artifacts/overlay-check-196e24e1e16eef4083a3ff138c4ab309/, sourceSHA2567e609eb2cef6c8fde337c4566a4d93a63fedac5011a33158fba07e6182e8f61a. No VM currently active;64GiB free before corrected build. Source-check54047 completed0: all87 guest tests, deterministic package/dpkg and shutdown passed in artifacts/overlay-check-1c5ce6050a112c056f393ef804426e5e/, source SHA2561ff780bdf3f646fded697968b8edf4a880e2cc8630c4987d9324f615b64ac419. Calamares live75984 completed0/guest-exited; ISO-free manual review12720 completed0/guest-exited, both result.json and manual-review.json confirm baseline_unchanged=true, with no setup/cleanup/baseline error.

The unchanged ISO SHA2567d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c completed the actual offline normal Calamares flow. Artifacts/calamares-live-001 retains All Done screen0034 and exported session log74471bytes SHA256ba53e8b10fb146d5e0dbf30065b80327e09363f1746a8a4bdefcde8b2802e63b, all39jobs/completion:succeeded. Installed baseline9223077888bytes SHA2562deeddcf9bd4e3a84cf9491d0c6defd85383dddfa34bac75592dcf67c54338a5 remains at artifacts/calamares-live-001/disposable-install.qcow2. Readonly baseline/new child review has no ISO/NIC. New w12qa public account authenticated; default Wayland wallpaper/panel worked, hostnamewindows12-qa and America/Chicago persisted, root/dev/vda1 and required apps installed, live user absent, failedunits0, sudo authorization/root serial proof passed. Calc XLSX save/reopen preserved SUM(A1:A2)=30; exported5208byte file SHA2565ede1da77fddaedf1585719159097df192ff8140eb8eff95e045a98daeb77678. See docs/CALAMARES_PREVIEW4.md; automatic harness flags remainfalse, manual evidence separate. No full Office corpus, physical hardware or UEFI claim.

A real nonfatal install warning exposed missing hwclock: Debian13 util-linux-extra absent. Future source now explicitly includes it and audit requires it; existing ISO bytes are NOT fixed or relabelled. Manual UEFI final-VARS continuation integrated/reviewed and all87 guest tests passed; actual manual UEFI install/ISO-free continuation remains pending. Fresh-builder integration is now reviewed/AST-valid: explicit --fresh-run clockfix-001 --accelerator kvm --cpu-profile host writes only NEW .work/builder/runs/clockfix-001 and artifacts/vm-build-clockfix-001. Tools/pinned cloud/sharedrunner/QMP stay at .work/builder; active-build.json pins observer output and QMP checks the pin under its client lock. Defaults and legacy candidate paths preserved; no fresh-run resume. Ten builder guest tests added; the combined97-test candidate PASSED. Exact next step: checkpoint reviewed project-only source to main, recheck storage/jobs/newslug absence, then `python3 -B scripts/build-vm.py --fresh-run clockfix-001 --accelerator kvm --cpu-profile host` with project-local HOME/TMP/XDG and log .work/build-clockfix-001.log. No corrected build has started.  Preserve original ISO, both stopped baselines and frozen .work/builder/checks.tar; never overwrite legacy paths to start a fresh build. No new builder has started.


## Current continuation — sole Calamares live guest75984

Project boundary is `/home/avision/gitclone/AI-use/windows12/`. Clean main before this memory update was `24f9ad931c190e0b3309beabbcd76a0943c307af`; approximately 73 GiB free was observed by the parent. Preserve the project-local HOME/TMP/XDG environment described below. Use only existing KVM access; no host installation or setup is needed.

Installed graphical session51793 has completed0 with `guest-exited`, `baseline_unchanged: true`, and no error/cleanup/baseline-error fields. Its baseline remains SHA256 `58bcaea9b07c88797ac80fd8aed126862a1459561d061763a94764fecf74ffad`. Actual reviewed default Wayland/login/layout/menu, file/editor, basic DOCX/public-export and session-lock/logout observations are in `docs/INSTALLED_DESKTOP_PREVIEW4.md`; automatic success flags remain false. This does not close the normal Calamares installer, full Office corpus or hardware gates.

The sole live VM is **session75984**, output `artifacts/calamares-live-001/`, launched from the unchanged ISO SHA256 `7d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c` with a new 24 GiB disk, KVM/host CPU/2D virtio/BIOS, network none and timeout7200. Actual offline installation is running after normal launcher, Chicago/US settings, new public w12qa account and reviewed vda-only ext4/MSDOS/GRUB summary. Reconcile/poll this existing handle rather than launching another guest. Capture progress/completion and preserve the installer log before shutdown. No physical disk or boot-setting action is part of this procedure.

After the Calamares session has cleanly stopped and its final `result.json`/`run.json` exist, a new TTY-backed ISO-free review may use the separate manual provenance path:

```sh
python3 -B scripts/manual-disk-review.py --live-result artifacts/calamares-live-001/result.json --output artifacts/calamares-installed-review-001 --accelerator kvm --cpu-profile host --video virtio --timeout 1800
```

The output must be new; the wrapper refuses a reused directory, active/ambiguous prior ownership, unproven live provenance or altered inputs. It seals the standalone candidate, creates a fresh writable child above an explicitly read-only baseline, and retains false automatic verification flags. Do not pass a manual result to `--installed-result` or fabricate the D-I callback/root proof. Keep the original disk and any firmware variables unchanged. This continuation is BIOS-only; UEFI variable-store continuation and Secure Boot are separate pending work. See `docs/PREVIEW4_ISO_EVIDENCE.md` and `docs/INSTALLED_DESKTOP_PREVIEW4.md` for measured scope. All older running-job examples below are historical unless reconciled independently.


## Installed disk boot passed — 2026-11-06

This supersedes older active-install checkpoints. Main before this update: 1fb50c2a67191b81c7b0030a97a4b6370dc749e2. Sole project remains /home/avision/gitclone/AI-use/windows12 on supported Mint22.3/Noble; approximately74GiB free. Installation session93139 has exited0: artifacts/install-passstdout-001/result.json reports installed-root-boot-proof-passed, install_verified=true and disk_boot_verified=true. Both installer and ISO-free boot returned0 without timeout. The real installed-root marker reports /dev/vda1 and windows12-desktop0.1.0~preview4; graphical.target, SDDM and absence of known build CA/proxy entries passed. GUI runtime remains unverified. The proof service disabled itself and reported its persistent one-shot stamp. Stopped baseline: disposable-install.qcow2,9391964160bytes, SHA25658bcaea9b07c88797ac80fd8aed126862a1459561d061763a94764fecf74ffad. Preserve it; graphical tests must use a new child above this sealed readonly baseline.

Actual cleanup completed after multiple package hooks/initramfs rebuilds under TCG; no cleanup bypass was used. Exact-source review is documented in docs/PREVIEW4_ISO_EVIDENCE.md. ISO remains unchanged: SHA2567d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c. No physical disks, host packages or boot settings changed.

Expanded guest suite passed82 tests, deterministic packaging/dpkg checks and confirmed shutdown in artifacts/overlay-check-cab87aa07f654e7123fe1234a8e50838/, source SHA256b5cab90cce74b440d596cb68636ccb4b0d8d26c9a5beed9032f10955ae838434. Prior run2e5f15f759bd4fbc5a770de8f78cd814 stopped1 with two fixture failures: contextmanager wrapper globals were patched instead of the real generator; tests now retain the real isolated locking checks. Actual ISO bytes unchanged. Installed graphical test now active, root session51793, artifacts/installed-desktop-virtio-001/. Do not launch another VM while it is active. Next command: poll51793, then send screenshot and inspect its actual capture. It was launched using `python3 -B scripts/desktop-test.py --installed-result artifacts/install-passstdout-001/result.json --output artifacts/installed-desktop-virtio-001 --accelerator kvm --cpu-profile host --video virtio --timeout 1800` in an authorized TTY with project-local HOME/TMPDIR/XDG variables. Require actual login, wallpaper/panel/menu and applications evidence, then separate normal Calamares/offline/account/reboot and UEFI testing. KVM uses only the existing accessible device; no host setup/fallback. Default live Wayland graphics remain an unresolved release gate, not repaired by a successful disk boot.


## Latest installation rerun checkpoint — 2026-11-06
Current main before this checkpoint: dab9663c15a249a9a8199e3feb0d452b4415d718. Actual ISO and checksum/content audit remain unchanged; no image rebuild is needed for these host test-harness fixes.

Installation8231 (`artifacts/install-serial20-001/`) passed the20-byte exact disk guard, partitioned/formatted its new virtual disk, copied the root filesystem, configured packages and installed GRUB. Its custom preseed late verification failed with exit1 before callback. Exact initrd inspection identified the cause: usr/bin/in-target redirects stdout through log-output unless --pass-stdout is first argument; the package-status pipe was empty. Exact initrd SHA2568de544ab627ab794504c530c82de621814386b5b67a492f1e3133390c47ea933; in-target SHA2561f48fddbcebfae9fe2d2a30e053f7fb3861b32ee0a3f60e99b4815b8b0e960da. This is a test-verification failure, not an installation pass.

After verifying the recorded QEMU argv/PID and its exact controller parent/output, parent sent SIGINT to that owned controller107546. It completed cooperative cleanup; session8231 exited130 and result outcome interrupted. Its partially installed disk/logs remain unchanged for evidence. No second QMP client or broad process kill was used.

Fixed late query to in-target --pass-stdout dpkg-query, retaining exact installed-package check; sh -x output now goes to guest ttyS0 for diagnosis. Syntax/diff checks passed. Current fresh full retry: owner root session **93139**, `artifacts/install-passstdout-001/`, log `.work/install-passstdout-001.log`, install timeout7200s based on measured slow TCG progress. NEW disposable disk; prior disks retained. Do not launch another VM while93139 holds runner.lock. The corrected package-status query passed and the completion callback was recorded. As of approximately49min elapsed, D-I is finishing target update-initramfs under TCG; installer shutdown, ISO-free boot/config markers and sealed baseline remain pending. No install/GUI success claimed yet. Reviewed source now adds explicit existing-KVM profiles, authenticated LIVE-only normalUEFI, and a distinct BIOS manual-live-disk continuation wrapper; AST/diff checks and actual firmware-input verification passed, but the expanded guest suite/runtime profiles are QUEUED until93139 stops. Defaults remain TCG/max/BIOS; no host configuration or packages changed. Existing /dev/kvm was read-only-probed as present/read-write-accessible. Source checkpoint before this change f8ef7cde37d43b165d44d9441f375e3b25740ced.

Next: poll93139 and its result/serial logs; once it stops, run the full changed suite via the approved scripts/check-overlay-vm.py command and inspect actual result/shutdown. On proven D-I success and passed guest suite, start an ISO-free installed desktop child using `python3 -B scripts/desktop-test.py --installed-result artifacts/install-passstdout-001/result.json --output artifacts/installed-desktop-virtio-001 --accelerator kvm --cpu-profile host --video virtio --timeout 1800` in a network-enabled TTY (existing KVM only; fail closed if unavailable). Then require separate real graphical Calamares installation/account/reboot checks, plus normalUEFI validation as feasible. User requires2–3 state sentences on each continue, a blank line, then1–2 progress sentences; regular project-only main checkpoints and no permission questions. No physical installation or host-package/boot-setting changes.


## Actual ISO checkpoint — 2026-11-06
Sole project `/home/avision/gitclone/AI-use/windows12/`; source main before this work `81b7db446a6457904ed94e02e9c5867a405cb7b6`. The existing builder completed0 and stopped. A real hybrid amd64 ISO exists: `artifacts/vm-build/windows12-amd64-preview.iso`, 3579805696bytes, SHA256 `7d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c`. Source archive SHA256 `027051ef7e6da1be12cabb3664a06ce5be0801a307acfc89bd7cb2dfa288b6e9`. Original logs/package manifest/checksums retained; do not rebuild or resume the completed builder. Approximately91GiB free at reconciliation. Prior builder9951, monitor79065 and queue65173 all terminated; they are not active jobs now.

Content audit PASSED in `artifacts/candidate-gates-1793950554450406600/audit/`; BIOS and UEFI bootable El Torito entries present. BIOS captures reached the boot menu only. First D-I test powered off before partitioning with WRONG_DISK_GUARD: harness serial was27bytes but virtio-blk exposes20. Exact disk/name/serial guard retained; fixed serial to W12+17hex, retaining full24hex callback/proof token, updated installed-desktop expected device and fixture. Corrected source passed52 guest tests, byte-identical preview4 packaging/dpkg checks and confirmed shutdown: `artifacts/overlay-check-5c78814e281bf549335a6647bffc1de9/`, source SHA256 `3ab2bd35eb5c9269b48f65f34a67455fc8bd211f5dd3b416782e3f0d14192524`. Existing ISO bytes unaffected by harness fix.

New corrected install launch did NOT execute: automatic permission approval review timed out (functions cell182). No `artifacts/install-serial20-001/` or new disk/log created. User requests no permission questions; skip blocked steps and continue available work. Actual live GUI harness started under ordinary sandbox permissions: owner root session **41066**, `artifacts/live-desktop-001/`, no writable disk/network. Enter sent at boot menu; Linux/systemd startup observed. Default Wayland GUI was black with llvmpipe faults; temporary softpipe/X11/Qt software changes reached a degraded panel/menu/Dolphin, not a usable default desktop. Guest41066 was deliberately stopped0 and evidence retained. Runtime desktop/workflows and installation proof remain pending. Ordinary-permission attempt29513 failed before QEMU launch with Operation not permitted (loopback server), retaining artifacts/overlay-check-af7aacea0e12491fe6b08b7615d9a464. The55-test retry9584 completed0, deterministic packaging/dpkg passed and QEMU stopped: artifacts/overlay-check-c11fb30393c6f70b20f9472002912b2f/. New diagnostic flags are implemented/reviewed/tested (--cpu-profile max|Nehalem, --video standard|virtio, defaults unchanged; virtio uses authenticated local2D ROM, no hostGPU). Corrected installation retry finally launched with network-enabled execution, owner root session **8231**, artifacts/install-serial20-001/, controller .work/install-serial20-001.log. This is a NEW disposable disk; previous failed disk retained. The exact serial guard passed; D-I partitioned/formatted vda and completed live-filesystem copying, then advanced to installed-root/APT/package configuration. Allocated approximately7.5GiB. One TCG guest soft-lockup warning during tar copy was retained; copying continued afterwards. No callback/ISO-free boot proof yet. Separate authenticated OVMF preparation completed0 via build-tools.py --profile firmware (new firmware-tools tree; active QEMU untouched); package2024.02-2ubuntu0.10 SHA25678a6a3a4ffa666f1cb25e9069e4ec9270b5ceac7987b6eefc2674bd3f58a1473. Plain4M firmware JSON confirms non-SecureBoot/optionalSMM with empty vars template. UEFI runtime remains pending. User explicitly requires normal installer kinks resolved, not merely a D-I proof; actual Calamares offline/install/login/reboot acceptance is required before readiness. Source checkpoint before these updates20235829df49b1e6babad8cbbac1ca9e27de9c9f. Do not launch another VM while8231 is active. See `docs/PREVIEW4_ISO_EVIDENCE.md` for precise acceptance and input preservation.

Next: poll8231 and review install-serial.log/result.json; require callback, stopped installation, ISO-free disk boot markers and sealed baseline. Then `python3 -B scripts/desktop-test.py --installed-result artifacts/install-serial20-001/result.json --output artifacts/installed-desktop-virtio-001 --cpu-profile Nehalem --video virtio --timeout 1800` in ordinary TTY execution. Inspect actual captures, retain default ISO bytes, and do not claim GUI success from configuration/boot markers. Preserve all failed evidence. No physical disk, host package or boot-setting change is authorized.


## Local Mint execution checkpoint — 2026-11-06
Sole project is `/home/avision/gitclone/AI-use/windows12/`; this supersedes the historical `/workspace` runtime location. Host is Linux Mint 22.3 / Ubuntu Noble base, x86_64, Python 3.12.3. Observed storage: 234 GiB total, 117 GiB available. Initial worktree clean at `05caa8b2d7a84528ff426b5210524f8497750c49`; fresh origin/main matched. No `.work` or `artifacts` survived here and process inventory contained no prior build workers; historical supervisor handles do not apply.

Bootstrap now explicitly accepts only Mint 22.3 with matching Noble os-release and Ubuntu 24.04 upstream-release evidence. Uses the existing Ubuntu archive keyring and signed Noble repositories; no host identity changes or package installation. Both native VM and ISO tool closures prepared successfully; generated locks reflect this host. QEMU TCG process probe survived 10 seconds (no OS claim). Pinned cloud manifest/image digest verification passed. Restricted DNS failed; approved network-enabled execution succeeded. Disposable guest check passed all 52 tests, deterministic preview4 packaging and dpkg inspection; host confirmed QEMU stopped. Evidence: `artifacts/overlay-check-c1a753df3961007c2a70d9abc089842c/`. First full builder session 7303 was interrupted during dependency setup. QMP had no listener and inspection acquired the shared runner lock. Inspection `artifacts/builder-inspect-1793950417375223518/builder-inspection.json` recorded no live-build installation, target chroot, configuration or stages; it refused recovery (22 missing-input findings), performed no cleanup, and stopped. Preserved disk, frozen source and vm-build outputs under `.work/interrupted-before-live-build-1793950417375223518/` with preservation.json; no retained target was overwritten.

Current fresh candidate: owner `/root` build session **9951**, log `.work/build-controller-002.log`; monitor TTY **79065** (`--interval 60 --auto-cleanup --console-id serial0`; prior monitor45292 stopped0 only its own process); sequential audit/BIOS/disposable-install queue **65173**, log `.work/validation-queue.log`. Latest observed phase: `lb binary_rootfs`, `Preparing squashfs image` at guest uptime4681s. Full 1946-input desktop transaction, preview4 installation, package triggers/chroot hooks and installer preparation advanced successfully to this phase. No final ISO/export yet. Final checkpoint observation 2026-11-06T09:47:59.036339+00:00: QMP reports running; build9951, monitor79065 and queue65173 all remain active. Free bytes107928346624 (~100.5GiB), allocated disk17366622208 (~16.2GiB), no sync copies. Approximately54min quiet output during TCG image preparation; continued same-device I/O measured on two intervals (+276320256/+2364837888 read bytes, +173654016/+839155712 written bytes), zero failed read/write/flush operations. These establish activity, not image success. Queue output: `artifacts/candidate-gates-1793950554450406600/`, still waiting-for-builder; all audit/boot/install/GUI/release success flags false. Source checkpoint before this memory commit: `7ce14c090106f2a203e72ac5019e914681b3eb91`. Queue is bound to exact frozen source/run and waits for builder stop. After approximately29min quiet SquashFS output, observed query-chardev identified serial0=stdio and compat_monitor0=pipe. UART-only console-ringbuf serial0 succeeded and query confirmed ringbuf; never switch again. Monitor79065 is the sole consuming reader and writes future output to artifacts/vm-build/serial-ringbuf.log. Empty reads so far; original serial.log age is no longer a freshness indicator. Guest CPUs/disks/boot/QMP backend unchanged. Reconcile these sessions/QMP/lock and logs before starting any new process. No ISO/installation/GUI evidence yet. Native commit/push lacked local author/HTTPS credentials; use authenticated GitHub nonforced checkpoint, no global Git changes.

Next: poll existing sessions9951/79065/65173, monitor at most once per minute. If a handle is unavailable, first run `python3 -B scripts/probe-qmp.py status` with the RUNBOOK environment/network execution and reconcile runner.lock/run.json/queue result; never infer termination or launch duplicate work. Then after real successful ISO export require content, BIOS and installation results, then actual live/installed GUI workflows. Do not use historical resume commands.




## Current approved workspace — 2026-11-05 America/Chicago
Project: `/workspace/AI-use/windows12/`. Upstream ancestry is restored at 9107ef1; only windows12 is materialized, other index paths remain sparse. User authorizes useful subagents and default main publication for windows12-only commits. Native filtered fetch works; nonforced GitHub checkpoints remain available.

Use network-enabled execution for all socket/network commands, preserving inherited proxy and TLS trust. Authenticated VM/ISO tools and pinned cloud image are cached. Controller now relays the inherited nonlocalhost HTTP proxy through QEMU's host-loopback alias; guest TLS and Debian signature verification actually passed, as did 36 guest tests and deterministic preview4 packaging. See HANDOFF and docs/PROXY_TRANSPORT.md.

Current filesystem total 7.84 GiB cannot hold the full build and installation validation. User is arranging 40+ GiB. Observe actual expanded capacity, reconcile jobs/locks/QMP, then launch `python3 -B scripts/build-vm.py` fresh with the environment below; do not use --resume. No full disk or ISO currently exists. The fresh controller refuses less than 8 GiB free; monitor 6 GiB pause and installation 8 GiB heuristic are retained. These are minimum safeguards, not a sufficient total build budget.

## Contained setup

Use the sole existing AI-use checkout. Read AGENTS.md and HANDOFF.md, inspect Git and existing jobs, then enter `windows12/`. The current local absolute path is recorded in PROJECT_STATE.md. No other checkout, worktree, host package installation, root workflow file, host disk access or host mount is needed.

```bash
# Run after entering the existing AI-use/windows12 directory.
project_path=$(pwd -P)
test "$(basename "$project_path")" = windows12 || exit 1
mkdir -p "$project_path/.work"/{home,tmp,cache,config,data,gnupg}
export HOME="$project_path/.work/home" TMPDIR="$project_path/.work/tmp"
export XDG_CACHE_HOME="$project_path/.work/cache"
export XDG_CONFIG_HOME="$project_path/.work/config"
export XDG_DATA_HOME="$project_path/.work/data"
export GNUPGHOME="$project_path/.work/gnupg"
export PYTHONDONTWRITEBYTECODE=1
```

Do not point these writable locations outside the project or through escaping symlinks. Host bootstrap supports x86_64 Ubuntu 24.04 or Debian 13, Python 3.12+, curl, dpkg-deb and an existing gpgv or sqv plus the corresponding installed archive keyring (read only). Other hosts need compatible project-local tools; do not install globally to satisfy this runbook.

## Prepare and build

```bash
python3 -B scripts/build-tools.py
python3 -B scripts/build-vm.py --probe
python3 -B scripts/build-vm.py --prepare
python3 -B scripts/build-vm.py
```

Tool preparation verifies the native distribution InRelease signatures, package-index SHA256 and package SHA256, then extracts local tools. `build/tools-lock.json` records the versions actually selected; the current resolver still uses live repository metadata, so it is a build record, not yet enforced frozen input resolution. Invalid cached downloads fail validation; preserve them for diagnosis before deliberate replacement.

The builder cloud qcow2 is pinned by build/builder-image.lock.json to dated build20261021-2638, exact image SHA512 and immutable manifest SHA256; the wrapper enforces this lock and reuses a cached legacy filename only after digest verification. Detached cloud-image signatures remain a hardening task. No claim of a fully independently signed release input chain is made. Preserve the immutable manifest and qcow2 together; upstream retention is outside this project.

This environment required `pc,accel=tcg,smm=off`; default SMM repeatedly stuck in the BIOS handler. The full software-emulated VM uses a24GiB virtual `.work/builder/build.qcow2`, based on the checked cloud image. Guest `/etc`, `/usr`, apt caches, package installation, mounts and live-build chroots exist only within that disk. No host filesystem is shared with the guest. Source snapshots and cloud-init data are served from an explicit localhost HTTP map; artifacts stream back through an allowlisted HTTP PUT endpoint into `artifacts/vm-build/` using atomic completed-file renames. QEMU has no host block-device attachments. A frozen source tarball and digest guard reuse. Managed-proxy HTTPS needs the public certificate from CODEX_PROXY_CERT, injected into the builder guest and installed with update-ca-certificates; TLS checking remains enabled. The fresh target chroot does not inherit builder CA state, and the current target hook removes the known transient build certificate if present. Guest network proxy configuration derives from the current tool invocation; do not reuse a previous invocation's port.

The guest executes Python overlay tests, builds the desktop `.deb` twice and compares digests, inspects the package, installs live-build inside the guest, and builds the KDE live/installer image with the desktop package included. Test failure must prevent the expensive ISO build. All these stages require actual successful logs; source code alone does not prove them complete.

## Monitor, stop and recover

Inspect `artifacts/vm-build/serial.log`, `guest-build.log`, `run.json`, `input-provenance.json` and `build.exit` if present. No `build.exit` or a nonzero value means incomplete/failure. A zero marker without the ISO is rejected. The OS image is not validated merely because the marker is zero.

Before starting another process, check recorded tool session/job and QEMU state. Do not start concurrent builds against one disk or output directory. A healthy build may be slow under TCG. Stop through the supervising process or QEMU control channel and preserve logs; never target unrelated processes. Inspect the recorded QEMU command to identify the correct process.

`--resume` is intended to reboot the same contained builder disk with a new cloud-init instance and rerun the recipe using the preserved source tarball, regardless of newer working-tree files; it is not a saved-memory CPU resume. It remains experimental and its first attempted rerun was inconclusive; do not treat it as verified recovery. Building newer source requires preserving the old disk and starting a separate deliberate build. Do not silently delete existing VM state. If a recorded job is alive, continue monitoring it instead of using `--resume`.

## Installed desktop continuation
After a real successful install-test produces a sealed stopped baseline, use:

```bash
python3 -B scripts/desktop-test.py --installed-result artifacts/<install-run>/result.json --output artifacts/installed-desktop-001 --timeout 1800
```

Use a TTY-backed network-enabled supervising session. This boots a fresh writable child without ISO, validates the original proof/hash/phase records, preserves the read-only baseline and records captures without claiming GUI success. Baselines from old unsealed results are refused. See docs/DESKTOP_TEST.md. All graphical controllers explicitly reference the authenticated local VGA ROM; preserve that file beside the SeaBIOS firmware. The latest 52-test candidate and real firmware/block-graph smoke passed, but actual image installation/login remains unperformed.

## Tests and packaging

Run runtime tests only inside the contained VM. The guest uses:

```bash
python3 -B -m unittest discover -s /root/windows12-checks/tests -v
python3 -B /root/windows12-checks/scripts/package-desktop.py
```

The packager refuses ordinary host execution. Its target tree is `image/`; its outputs are `artifacts/packages/` inside its guest source directory, then streamed by the guest to the project HTTP artifact endpoint. It creates a versioned Debian package without running installation scripts. Exact package determinism, dpkg inspection and target desktop-file validation must be recorded from actual runs. See docs/VALIDATION.md for boot, installer, application, update and hardware gates.

## Outputs, installation and release

Expected successful outputs under `artifacts/vm-build/`: `windows12-amd64-preview.iso`, `windows12-amd64-preview.packages`, SHA256SUMS, desktop package/checksum, provenance and complete logs. The current OS recipe uses mutable trixie repositories; a repeatable procedure is not a byte-identical ISO promise.

No physical installation is authorized or tested. Live boot and Calamares installation must first be tested against a new disposable virtual disk stored in this project, followed by reboot without the ISO. No release should be recommended before those results exist. Detailed manual steps and expected behavior are in docs/VALIDATION.md; the BIOS capture harness is `python3 -B scripts/boot-test.py artifacts/vm-build/windows12-amd64-preview.iso --timeout 300 --interval 30`. It collects evidence and stops; it does not certify boot or automate installation. See docs/BOOT_TEST.md. UEFI and installer automation remain pending.

Keep multi-gigabyte images, VM disks, package caches, temporary downloads and logs ignored. Git preserves source, documentation and locks. For durable exact reconstruction, separately preserve authenticated metadata/payloads, the original checked cloud image, source snapshot and commit, tool lock, generated ISO/package, package manifest, checksums and provenance. Do not store credentials or private documents in any of these.

## Checkpoint and synchronize main

Stage explicit `windows12/` files, inspect **all** staged paths and diff, and reject unrelated changes. Root README/LICENSE are intentionally unmaterialized in this checkout; their apparent deletions must never be staged. User requests frequent checkpoints directly to main.

Native push currently lacks credentials; use the authenticated GitHub connection. `python3 -B scripts/export-staged-tree.py` exports staged project text entries and rejects unrelated paths, binary payloads and symlinks. Create a tree based on the current remote tree, create a commit with current remote main as parent, then update main with `force=false` (omit currently broken optional expected_sha; a concurrent non-fast-forward is rejected). Verify returned success and fetch the remote commit. Reconcile the local main/index to the equivalent published checkpoint while preserving uncommitted files. Never overwrite unrelated history or force-push. Update memory with the previous verified checkpoint; a commit cannot embed its own SHA.

## Additional validation tools

`python3 -B scripts/build-tools.py --profile iso` prepares signature/hash-authenticated xorriso and dependencies in a separate iso-tools tree; it never replaces active QEMU files. After a real ISO exists and the main builder has stopped, `python3 -B scripts/install-test.py artifacts/vm-build/windows12-amd64-preview.iso` is the source-only D-I automation path. It holds the builder lock, refuses live legacy QMP controls, requires free space, creates a new disposable disk and demands an installer callback plus an ISO-free installed-root proof. It is not yet executed or certified. See docs/INSTALL_TEST.md. Never run source-build and install-test guests concurrently on this filesystem.

The separate two-phase recovery probe succeeded on the same disk/payload with refreshed environment; evidence and exact commands are in docs/RECOVERY.md. Both probe jobs are stopped. This proves cloud-init task rerun, not live-build partial-stage reconciliation. Keep nocloud-net unchanged across this measured path; migrating the deprecated datasource identifier needs separate validation. Do not repeat the completed probe unless changes justify it.

## Live-disk synchronization resource issue

Observed workspace synchronization created recursive temporary copies named .build.qcow2.* while the VM wrote its real disk; parallel/rapid tool executions appeared to amplify accumulation. The platform internals were not independently established. A reviewed cleanup removed42 stale regular copies and reclaimed~10.46GiB without touching configured disks/backing/source/logs.

Use a persistent `python3 -B scripts/build-monitor.py --interval 60` session and poll that existing session no more often than once per minute. The currently recorded session is in HANDOFF.md. It reports free bytes, real disk allocation, temporary-copy allocation and recent serial lines. Type status for an immediate snapshot, cleanup to apply the separate audited cleanup, or stop to stop only the monitor. Prefer this to repeated/parallel new exec invocations while large disk files change.

`python3 -B scripts/build-clean-sync.py` audits by default; `--apply` removes only regular files with the exact generated prefix beneath .work/builder, older120s, unchanged on a second stat and not an inode of the configured disk/backing. Symlinks/directories are skipped. Every removal is recorded in project-local sync-temp-cleanup.jsonl. Never replace this command with broad rm/globs or delete an active real VM disk. If copies grow unbounded despite mitigation, record the environment blocker and preserve the real build state.

Monitor handles are agent-scoped: only /root/builder can poll current68522. Root received Unknown process id for prior99317; this does not establish that the process stopped. Owner stopped99317 and replaced it with TTY-backed68522 so stdin cleanup commands work. Two reviewed cleanup passes reclaimed~10GiB each; real VM50357 remains active. Latest observed target Qt/KDE downloads~package244, real disk~1.85GB, free~24.9GB after cleanup; continuing temporary-copy growth still requires monitoring.

## Unattended resource safeguard

Use `python3 -B scripts/build-monitor.py --interval 60 --auto-cleanup` in a TTY-backed owner tool session. It runs only the reviewed stale-copy cleanup, then pauses the MAIN guest CPUs with QMP stop if less than6GiB remains. It does not quit the VM or automatically resume. Inspect paused-state.json/pause-events.jsonl and actual QMP status; explicitly reconcile storage and use `python3 -B scripts/probe-qmp.py resume --reason 'storage reconciled'` only when safe. The monitor also accepts explicit pause-vm/resume-vm/vm-status commands. Log failures cannot prevent the stop attempt; if the filesystem is full, state persistence may fail and stdout warns. Actual QMP state is authoritative.

Automatic cleanup and serialized QMP status were exercised. Pause/resume implementation was reviewed and syntax-parsed but was not exercised on the healthy build, and no disk-filling test was performed. The safeguard is configured mitigation, not proof that the hosted environment will preserve processes or storage through teardown. Git preserves source/memory; keep ignored build outputs separately within the project or rebuild from pinned inputs if workspace data is lost.

## Execution environment unavailable

Current runtime access was lost after checkpoint b0c4be0; source is durable on GitHub main. Do not assume active jobs stopped or disks vanished. Restore/attach the original Linux execution environment first, establish project boundary, and reconcile owner/provider/QMP/log/lock/exit/artifact evidence. Agent-scoped handles may be unknown in another context while processes survive. Do not launch duplicate builders or overwrite the original disk/source.

If the old VM is confirmed stopped and frozen disk/archive exist, verify the pinned base and source digest and inspect the offline image without automatic repair before guarded --resume. Refresh proxy/CA from the new invocation; never reuse an old port or disable TLS. Graceful SIGTERM/EXIT while downloads are incomplete purges their apt cache with current cachefalse; a resource CPU pause is different from guest shutdown. Actual interrupted live-build replay has not been tested.

If workspace loss is confirmed, rebuild using the existing repository and pinned cloud input, recording that concrete reason for repeated work. Ignored caches/VM disks/ISO artifacts are not preserved by Git; target repositories remain mutable, so full output byte identity is not promised. No host installation, physical disk operation, new replacement repository, extra checkout outside project, or unrelated app deployment is an acceptable workaround. Restore a Linux shell/build environment with project-contained writable storage, preferably stable local disk with ample capacity.

## Restored workspace checkpoint (2026-10-24)
Shell access returned, but original checkout/disk/cache/artifacts were absent. Sole checkout restored from existing main at the same project path, only windows12 materialized. Original runtime jobs cannot be resumed in this workspace; rebuild from pinned inputs and preserve historical validation. Current owner handles/logs are in docs/RESTORED_BUILD.md, which supersedes historical active-session numbers above. Do not run BIOS/install capture concurrently with the builder.

## Read-only progress when console is stale
Use `python3 -B scripts/probe-qmp.py status` and `blockstats` through the existing serialized client, designated owner only. Compare same-device cumulative counters at least60s apart without summing parent/backing layers. Measured snapshots showed advancing writes with no failed I/O despite stale serial. This does not certify the guest application or ISO. Preserve current VM/archive and wait for final guest log/artifact exports; do not interrupt solely for console silence. See docs/TELEMETRY.md and current HANDOFF.md.

## Current UART console recovery
The reviewed tool adds chardevs, console-ringbuf and console-read. Follow docs/LIVE_OBSERVABILITY.md exactly: identify actual UART vs QMP backend, record replies, change only observed UART after review, confirm state, drain bounded base64 output. Backend change is not read-only and may interrupt console traffic; it does not request guest CPU/disk/boot changes. Never change compat_monitor0 or blindly repeat after ambiguous timeout. Preserve final guest log as authoritative build evidence.

## Current combined monitor — supersedes historical handles
Console recovery and optional reader were executed successfully. Existing guest6329 continues. Storage monitor19363 stopped ONLY its own process; combined TTY monitor82377 now runs `python3 -B scripts/build-monitor.py --interval 60 --auto-cleanup --console-id serial0`. UART serial0 is already ringbuf: do not redirect again or create a second consumer. Observe fresh console fields/log rather than old serial.log age. Bounded reads consume data; final guest log export is complete evidence. Cleanup/resource pause runs before console reads and console errors are reported nonfatally. Current handles/progress in HANDOFF and docs/RESTORED_BUILD.md supersede all older examples.

## Real ISO content gate
After successful build/export and main VM stop, run `python3 -B scripts/audit-iso.py artifacts/vm-build/windows12-amd64-preview.iso --source-archive .work/builder/checks.tar --source-lock .work/builder/build-source.sha256 --output artifacts/iso-audit-001`. New output directory only; adjacent SHA256SUMS required unless explicit digest/file given. docs/ISO_AUDIT.md details signed tool preparation, strict checks and limits. Prep/startup passed, actual ISO parsing/content results remain pending. Preserve extracted squashfs/evidence in ignored artifacts; never mount or run its code on host. Successful content checks do not certify boot/install/GUI.

## Interactive graphical gate
After actual image content audit and main builder stop, root can own a TTY-backed `python3 -B scripts/desktop-test.py artifacts/vm-build/windows12-amd64-preview.iso --output artifacts/desktop-review-001 --timeout 1800` session. Start without a writable disk for live workflow checks. Fixed screenshot/status/keys/text/click commands are documented in docs/DESKTOP_TEST.md; public disposable data only. Source reviewed, actual invocation still pending. Preserve screenshots and independently record workflow results; harness booleans never certify success automatically. Installed-disk mode is a separately queued W12-022 extension, not available in this checkpoint.

## Current recovery — 2026-11-05
HANDOFF.md and PROJECT_STATE.md current-execution sections supersede all October active-job examples above. Workspace pruning removed ignored build state; no surviving VM/disk/ISO was found. Current native Debian13 bootstrap is in validation. sqv verifies cleartext InRelease to a project-local file; only verified metadata supplies package-index SHA256. No global packages are installed. Old25-test/package results remain historical. Check current job/log before any new prep/build.

## Proven GitHub lease-error fallback and local checkpoints
On2026-11-05 the optional expected_sha parameter caused repeat upstream GraphQL internal errors. Re-read main, create a child of that exact main using its full base tree, then update with force=false and omit expected_sha. This succeeded and readback confirmed the new head. GitHub's normal fast-forward check prevents overwriting concurrent unrelated commits; if rejected, inspect and integrate the new main rather than forcing. The original lease path can be retried when fixed.

For reviewed commits already saved locally, stage the intended final project files and use `python3 -B scripts/export-staged-tree.py --base <full-verified-remote-commit>`. Review `git diff --cached <base> --name-only` and diff before export. The exporter still refuses all outside-project differences, binaries and symlinks. Read back remote main/tree after publishing; align local metadata only after exact project tree comparison and preserving uncommitted work. No sibling checkout is needed.

Windows QA inputs: `python3 -B scripts/compat-fixtures.py`, then `--verify-only` offline. See docs/COMPAT_FIXTURES.md. These commands do not execute Windows software or prove compatibility.

## Sequential validation after current build
`python3 -B scripts/validate-after-build.py --install` can wait for the exact existing builder to finish, then run content audit, BIOS evidence capture and NEW disposable-disk installation proof sequentially. It never launches a test guest before builder shutdown/runner-lock release. Consult docs/VALIDATION_QUEUE.md and current HANDOFF for any already-running queue before starting another. A queue cancel file stops only that queue, with cooperative helper cleanup; no GUI/release certification is inferred.

## Inspect stopped builder before stale-lock recovery
`python3 -B scripts/build-vm.py --resume --inspect-resume` boots only the existing checked disk with the frozen source prefix and a read-only build-tree inventory helper. Shared VM launch guards remain enforced. Separate artifacts/builder-inspect-<timestamp> contains a fresh nonce-bound builder-inspection.json, run/helper provenance and logs; inspection success is never ISO/build success. Normal boot/cloud-init/journal/report writes still occur inside the contained disk. Do not start the ordinary build monitor against its old vm-build failure marker. Inspect report/source hashes/flags/cache/dpkg/mount/process state before choosing any cleanup or public stage continuation; see docs/LIVE_BUILD_LOCK_RECOVERY.md. No stale lock removal is implemented by inspection.

## One inspected post-bootstrap continuation
Only after the exact inventory/provenance and recovery source have been reviewed, run `python3 -B scripts/build-vm.py --resume --continue-after-bootstrap`. This is a version/state-specific recovery for the inspected144-package bootstrap, not a general resume guarantee. It refreshes the nonce-bound inspector, verifies14 installed source hashes/fiveconfig hashes/target package database and no active processes/mounts/overrides, then quarantines only proven stale empty lock/runtime-prep files. Completed flags/cache/target must compare unchanged. Fresh helper proof is checkpoint-exported before public lb chroot/installer/binary/source stages; it never fabricates a completion marker or restores bootstrap over the retained chroot. Any guard or preservation failure stops. No --force or automatic fallback. Full build success still requires the real ISO/host SHA gate. Directory fsync strengthens guest quarantine/report durability; host-loss durability remains unmeasured. See docs/LIVE_BUILD_LOCK_RECOVERY.md.

## Exact observed APT-index cache recovery
For the separately inspected four-file case only: `python3 -B scripts/build-vm.py --resume --continue-after-bootstrap --refresh-target-indexes`. The helper requires the two exact damaged index sizes/SHA256/zero headers and absent lock, preserves target package/status/stage/config/source state, quarantines the two indexes plus present approved generated pkgcache/srcpkgcache files, and hashes other list/Release files before/after. No other index/trust/source files are removed; signature/TLS checks stay enabled. The public APT stage must reacquire valid indexes; quarantine proof alone is not refreshed metadata or build success. All moved bytes/stat/hashes remain in nonce quarantine/report.
The fresh inspector first runs read-only builder dpkg --root=<target> --verify-format=rpm --verify, records stdout/stderr/rc and stored-MD5 metadata coverage. Any output/nonzero/truncation/unknown blocks cleanup for review even when dpkg returns0. This checks only available stored MD5s; local-diversion backup/all-file/security guarantees are not claimed. Actual guest execution remains required.

## Temporary os-release verification finding
The retained bootstrap may legitimately report only missing /etc/os-release.debootstrap because exact live-build uses a no-rename local diversion. Do not clear the finding, create a fake backup or remove the diversion in preflight. Raw available_md5_no_reported_differences remains false. The separate available_md5_no_unexplained_differences flag can accept only a source-pinned, precisely inventoried temporary state: real absent backup, exact local diversion, authentic base-files vendor bytes and the exact source-derived current image identity. All other native findings or incomplete evidence still refuse recovery. Read docs/TARGET_VERIFY_REVIEW.md, then establish fresh target evidence using --resume --inspect-resume before the explicit cache continuation. Final ISO/installed-root identity and diversion cleanup require separate verification.

## Verified full-plan continuation
Current full plan and active prefetch ownership are in the latest HANDOFF section. Complete bounded prefetch first; then `python3 -B scripts/build-vm.py --resume --continue-package-stage artifacts/package-plan-1793932073521244203/package-download-plan.json`. The controller validates every host cache input before guest launch. This is public chroot completion only; installer/binary/ISO stages remain separate. Bare `--resume` now refuses to prevent replaying bootstrap over retained work.

## Current source candidate checks
Preview3 source is separate from the frozen preview2 builder. Run `python3 -B scripts/check-overlay-vm.py` only after its final source review; it uses cached inputs and a new disposable child disk, never the retained build disk. See docs/OVERLAY_VM_CHECK.md. Network policy blocked dependency prefetch; offline status confirms 680/1946 cached, not complete. docs/FINISH_IMAGE_STAGE.md records additional installer/binary acquisitions beyond that plan.

## Local Linux Mint handoff
Start local Codex in the existing `AI-use/windows12/` checkout and read the current HANDOFF. Reconcile actual source/jobs/storage and resolve the boundary for that machine. The browser-hosted session does not automatically gain laptop shell access. build-tools.py does not currently accept Linux Mint: inspect Mint version/Ubuntu base and adapt authenticated bootstrap or use a contained supported build environment. Do not spoof host identity or run target package installation on the host. Local Git authentication is separate from the hosted connector. Preserve the folder boundary and push source checkpoints regularly. No historical resume/plan command applies to absent inputs.

## Separate authenticated UEFI firmware inputs

`python3 -B scripts/build-tools.py --profile firmware` verifies the existing native archive signature/index/package chain and extracts only OVMF into `.work/builder/firmware-tools/`, recording `build/firmware-tools-lock.json`. It does not replace VM/ISO tools or install host packages. This preparation passed on Mint22.3 with ovmf2024.02-2ubuntu0.10. The actual extracted60-edk2-x86_64.json describes CODE4M/VARS4M, no SecureBoot and optionalSMM. No UEFI runtime pass follows. Any future test must preserve code/template, copy vars into new contained output, and record actual graph/provenance; current installed-proof reader is BIOS-specific.


## Bounded fresh corrected build

After the combined guest suite passes and all VMs stop, `python3 -B scripts/build-vm.py --fresh-run clockfix-001 --accelerator kvm --cpu-profile host` uses never-before-created fixed work/export paths. Old ISO, disk and source stay in place. Existing KVM only, no setup/fallback. `--fresh-run` rejects probe/prepare/resume/stage options and refuses reused/symlinked paths. Monitor, cleanup and post-build validator select/pin active-build.json; explicit probe operator commands remain compatible. Never delete the descriptor to bypass a pin mismatch. Require actual output/source hashes before audit/install/GUI checks; existing old ISO is missing util-linux-extra and will not pass the newly tightened core gate.
