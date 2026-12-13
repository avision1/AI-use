# Stable tasks

## Source-only recovery — 2026-12-12

The user requested removal of the local checkout and generated Preview14 ISO. The source and project notes matched GitHub main at `2de5f52` before this update. On a new request, use a fresh sparse clone of main and run `git sparse-checkout set windows12`. Rebuild the ISO using RUNBOOK.md before testing. The earlier ISO retention and verification instructions below are historical. No new guest tests were run during cleanup.

## Paused at user request — Preview14

All jobs stopped and generated data cleared except Preview14. On a future resume, follow HANDOFF.md. Verify disk-only boot first. Run the new timing test in a contained guest, check standard home directories and compare first usable windows under equal CPU allowances. Retest Secure Boot and the full-memory desktop. Do not modify the user's VirtualBox VM.

## Preview13 validation — 2026-12-12 UTC

Completed content audit, offline Secure Boot installation, disk startup, idle RAM, batch conversion and both virtual USB live boots. Stopped guests and retired disposable images. Further coverage includes legacy BIOS installation on this edition, networking, updates, suspend and device-specific peripherals. Half ISO size and a general 2× performance gain remain unverified. Retain the working ISO during experiments.

## Historical tasks

## Preview12 validation — 2026-12-11

1. Verify both desktop choices and offline installer packages in the ISO. Check that the live boot files remain outside SquashFS and that installation generates a working initramfs.
2. Check a Plasma sign-in and an IceWM Session sign-in on a 2 GiB offline installed child. Compare total minus available RAM, elapsed application tasks and swap. Treat a change of desktop as an alternate profile, never as a reduction in Plasma itself.
3. Validate input, audio, file navigation, lock and restore, Office launch and offline PDF export. Preserve the last verified ISO pending results.

## Current priorities — 2026-12-11

1. B30-1 complete. Streaming parser and storage checks passed offline validation. See [measurements](docs/RESOURCE_EFFICIENCY.md#tool-bootstrap-memory--2026-12-11).
2. B30-2 complete. Preview11b passed the expanded audit, offline Calamares, ISO-free installed review and both USB boot tests. Observed 16.24 GB near build completion. This was sampled, not a continuous peak measurement.
3. B30-3 partial. Preview11b idle pilot recorded. Half-size, half-RAM and 2× throughput goals remain unmet. Compare installed 2 GiB guests on matched hardware, recording startup, settled CPU, RAM and a file restore. Keep KDE Connect enabled given the previous negative trial.

## Restart priorities — 2026-11-30

1. Verify Preview9's Windows-style screenshot action on a fresh Wayland profile. Exercise Win+Shift+S, Print, Win+Shift+Print and Win+Shift+R. Verify the documented taskbar keys and Overview. Keep native Spectacle clipboard defaults and test capture and paste before documenting that workflow. [Spectacle actions](https://sources.debian.org/src/kde-spectacle/4%3A6.3.5-2/desktop/org.kde.spectacle.desktop.cmake)
2. Audit the completed ISO and measure the compiler recommendation trim. Verify Ark archive handling and APT availability of the compiler suite. Prefer an in-place ISO audit to avoid a duplicate SquashFS, and retire the builder disk after the completed image and evidence are sealed.
3. Compare fresh Preview9 children with KDE Connect's autostart and tray activation disabled in the test account. Match the 2 GiB measurement profile and validate on-demand opening, ordinary Dolphin use and pairing before changing defaults. Evaluate XWayland Video Bridge separately with native and legacy screen-sharing checks. [Background startup experiments](docs/RESOURCE_EFFICIENCY.md#background-startup-experiments)
4. Retry the signed Debian KDE comparison with sufficient disk headroom. Use the same idle measurements and a timed file restore task on both installed guests. Keep only the required VM disks through evidence capture.
5. Verify optional Plasma Vault can open an existing vault after installation. Keep Kup's versioned backup and rsync workflows. The solver found only 3.24 MiB in the `bup` branch when retaining Git and `less`, so there is little size benefit from losing versioned backups. Keep broad firmware coverage while evaluating Debian's existing exclusion for the switch-specific Prestera firmware in both layers of the ISO. [KDE Kup](https://github.com/KDE/kup) · [Debian Prestera issue](https://bugs.debian.org/cgi-bin/bugreport.cgi?bug=1116689)

Preview10 adds Ctrl+Shift+Esc for the bundled System Monitor and documents its Applications, Processes, and History views. Verify both shortcut variants and a short CPU spike in a fresh Wayland session. The build-only recommendation pin omits Konqueror, extra Noto styles, and Plasma Vault. Two simulations using the authenticated Preview7 package inventory estimated 371.55 MiB for the initial exclusions and an additional 326.40 MiB for `fonts-noto-extra` alone. Verify Chromium, optional Firefox ESR, Dolphin and Help Center, regular and bold CJK, Arabic, Devanagari, and a Southeast Asian script in Writer and PDF export. Verify normal APT installation restores any specifically requested extra style, such as Light or Condensed. [Plasma System Monitor](https://apps.kde.org/plasma-systemmonitor/) · [Debian extra Noto styles](https://packages.debian.org/trixie/fonts-noto-extra)

Check that a fresh account's History page shows separate read and write bursts during a bounded direct-I/O test while retaining the vendor CPU, memory and network charts. Recheck the inherited row schema with each Plasma System Monitor upgrade, and verify that an account with a customized History page keeps its settings.

The `xdg-utils 1.2.1-2` `qtpaths` warning seen in Preview8 already has upstream coverage. Debian's generic association handler still records the selection, as confirmed by opening the Guide with the changed browser after sign-in. [Debian source](https://sources.debian.org/src/xdg-utils/1.2.1-2/scripts/xdg-mime.in) · [Existing KDE report](https://bugs.kde.org/show_bug.cgi?id=485133) · [Fix follow-up](https://bugs.kde.org/show_bug.cgi?id=507275)

## Ranked optimization work — 2026-11-29

1. **Preserve existing KDE layouts.** A first encounter with the Preview7 overlay can rewrite a customized panel and wallpaper. Preview8 requires the fresh-account marker before applying its defaults. Verify the live and newly installed accounts receive the layout and a customized, marker-free account retains its settings. Confirm changes to the panel survive the next sign-in.
2. **Route fresh-account links to the expected browser.** Preview7's Guide opened Konqueror until the user HTML association explicitly selected Chromium. Preview8 seeds the HTML and HTTP/HTTPS associations and the taskbar browser for fresh accounts, with Firefox ESR as the fallback when Chromium is absent. Verify in both live and installed sessions, then change the association and check that the Guide follows it.
3. **Omit the default compiler suite while preserving archive support.** Preview8 uses a temporary APT recommendation pin. Its audit rejects a leaked pin or installed GCC and G++ frontends and requires Ark, `unar`, GNUstep and `dpkg-dev`. The dependency estimate is about 200 MiB of package payload. Measure the actual size, open RAR, ZIP and 7z fixtures, and verify a normal APT install still offers the compiler suite.
4. **Measure the installed 2 GiB baseline and Debian KDE peer.** The first Preview7 memory and storage sample is retained. Use the same sampler digest and hardware profile on the peer. Record guest filesystem bytes, idle memory headroom, swap, pressure and app launches. Follow with same-image zram on/off runs under the same workload, then interleave repeats before declaring a win.
5. **Show actionable launcher errors.** Preview8 menu launchers offer a native graphical error when a browser or file opener cannot start. Verify normal launches, a missing executable, and diagnostic mode. Check the remaining documented Windows-key shortcuts, tray notifications and settings across sign-in.
6. **Investigate idle memory and further footprint.** Prioritize measured PSS and a one-change comparison before changing autostart defaults. Exercise sharing, pairing and updates. Evaluate optional font weights only with multilingual and Office rendering fixtures. Compare XZ and Zstd with the same live payload before changing compression.

The first peer benchmark uses [the comparison protocol](docs/DESKTOP_BENCHMARK.md). Physical-device acceptance and usability trials remain open.

## Preview6 verification — 2026-11-29

- W12-023: Passed 114 offline guest checks, deterministic desktop packaging and checksum verification. Guest shutdown confirmed.
- W12-005: Preview6 KVM build, package comparison, ISO checksum, content audit and BIOS boot menu passed. [Build evidence](HANDOFF.md#preview6-iso-export-and-audit--2026-11-29)
- W12-039: Preview6 passed live and installed Secure Boot enforcement under KVM with enrolled OVMF. Physical hardware remains open.
- W12-018: Preview6 first-login behavior passed at 2 GiB. Repeat matched measurements before attributing performance differences to the image. [Measurements](docs/RESOURCE_EFFICIENCY.md#preview6-installed-at-the-same-memory-setting)
- W12-040: Preview6 reopened a Calc fixture after a measured disk reboot and the file checksum matched. The separate Preview5 post-reboot comparison remains open.

## Preview5 acceptance — 2026-11-29

- W12-005: Full checksum, content audit, BIOS menu capture, Secure Boot Calamares, ISO-free Wayland login and offline guide workflows passed on Preview5.
- W12-039: Preview5 passed live and installed Secure Boot under KVM with enrolled OVMF. The TCG desktop rendering failure remains separate.
- W12-018: Record comparable installed startup, idle and first-login behavior. The network-off 2 GiB Preview5 profile has its first measurement. Expand the workload and validate the new-account Preview6 defaults.

## 2026-11-29 managed-session tasks

- W12-005: Keep `clockfix-003` available for VM installation. Run preview5's full build and checksum/content audit when loopback and Debian repository access are available.
- W12-023: Use the offline contained check and its verified desktop package export when host sockets are unavailable. See [the preflight guide](docs/OVERLAY_VM_CHECK.md).
- W12-039: Use the Secure Boot TCG or KVM harness with authenticated enrolled firmware. Require reviewed EFI variables and kernel lockdown from both live and ISO-free installed boots before recording installed Secure Boot for that ISO.
- W12-006 and W12-043: Checkpoint to GitHub main with nonforced updates. Keep one low-priority VM active and measure memory and disk headroom before each run.
- W12-018: Establish repeatable startup and idle resource measurements on installed older-hardware profiles. Compare cache-only trimming on a rebuilt ISO and check package lists, printing, fonts, security updates and the first refresh. See [resource efficiency](docs/RESOURCE_EFFICIENCY.md).

## 2026-11-20 restart tasks

- W12-005: `clockfix-003` passed checksum, content audit, normal UEFI and BIOS Calamares with RTC update, and ISO-free installed boot and Wayland login on both paths. BIOS daily workflows, same-disk reboot and live Secure Boot enforcement passed. All 106 source checks passed for preview5. Its build and installed Secure Boot acceptance remain open. See the [daily-drive evidence](HANDOFF.md#daily-drive-validation--2026-11-20).
- W12-022: Normal UEFI manual-disk review passed with a read-only baseline and copied final NVRAM. Installed root, mounted EFI partition, QA login and a LibreOffice Calc formula were observed. Guest shutdown and original disk/NVRAM preservation passed.
- W12-019: Passed against the corrected ISO. The content audit verified `/usr/sbin/hwclock` as a nonempty executable file in SquashFS and `util-linux-extra` as installed. The separate UEFI installation log records a successful RTC update.
- W12-043: Use one VM at a time. Keep reusable authenticated inputs and evidence. Reclaim reviewed disposable outputs once pending gates no longer depend on them.
- W12-044: Closed for `clockfix-001` and `clockfix-002`. Both stopped partial disks were removed. Frozen source and the recorded logs for `clockfix-002` remain local.
- W12-006: Push reviewed Windows12 changes to main regularly using nonforced updates.

## Current status — complete local removal requested

The user requested removal of the entire local Windows12 working directory, VM disks, ISO, tools, caches and temporary files, while retaining the global continue skill. This supersedes every older instruction below about retained local disks or resuming `clockfix-001`. Source is preserved on GitHub main; the preview ISO, 614 selected evidence/input files, frozen source snapshots and unapplied drafts are archived in the GitHub draft release `windows12-local-archive-20261106`. See `docs/LOCAL_REMOVAL.md`. After verified upload and cleanup, no local VM continuation is available; rebuild in a new contained environment. Shared parent Git metadata is retained to preserve unrelated repository history.


## Current handover checkpoint — 2026-11-06

Local/remote main before this update: `ed2d15e92484aabbe2a664745e2a3fc92bed5249`. The corrected clockfix-001 build was explicitly stopped during SquashFS compression. Guest shutdown was clean; controller1524 exited1 without build success, monitor7783 exited0, queue64013 exited130. No worker or QMP listener remains. Partial VM disk, frozen source archive, logs and interrupted queue result are preserved; there is no corrected ISO. The old preview ISO remains the only ISO artifact with documented BIOS install/installed-desktop, Calamares/basic workflow and UEFI live-boot evidence, but lacks the hwclock package fix and has no UEFI installation/Secure Boot/hardware certification. See HANDOFF.md for exact hashes and evidence.

| Task | Handoff status / next acceptance |
|---|---|
| W12-005 | **Open.** Corrected ISO not built. Inspect retained clockfix guest stage read-only; implement/test explicit named-run continuation or use a new slug for a full build, then audit and validate corrected ISO. |
| W12-039 | **Partial.** UEFI live boot passed on old ISO; corrected UEFI installation/ISO-free boot and Secure Boot remain unverified. |
| W12-040 | Old ISO Calamares installation/basic installed workflows observed; rerun on corrected ISO after build. Broader workflow and reboot evidence remain open. |
| W12-043 | Storage cleanup reclaimed10.34GiB. Keep useful caches, partial clockfix disk and original acceptance evidence until replacement acceptance/input preservation; retire superseded large disks afterward. |
| W12-044 | **Handover/recovery.** Current run is reconciled stopped. Next: read-only stage inspection and design a fail-closed fresh-run continuation; no supported resume exists now. |
| W12-006 | Publish this project-only handover on main with nonforced fast-forward, verify remote head and clean local status. |

Current working tree changes are handoff documentation only. The local unapplied draft is excluded. No ISO, corrected build success or guest validation is claimed by this checkpoint.

## Historical task status (superseded below where it says a worker/build is active)

Latest W12-040 BIOS evidence: actual offline Calamares completed all39jobs; ISO-free new-account/Wayland/root/sudo/basicXLSX observations passed. Review12720 stopped0 with unchangedbaseline; docs/CALAMARES_PREVIEW4.md. W12-005 remains open for clock-fixed NEW ISO, UEFI, broader workflow/reboot evidence. Missinghwclock future source fix implemented; new UEFI/fresh-builder code requires contained guest validation. No VM currently running; do not snapshot agent iso_media_review's partial implementation. Main before update1a72ec2f66677ac14f48bf51f37a965b616daabc.

## Current task checkpoint — overrides historical status rows below

Main before this update: `24f9ad931c190e0b3309beabbcd76a0943c307af`, clean; project `/home/avision/gitclone/AI-use/windows12/`; approximately73GiB free at parent observation.

| Task | Current evidence and next acceptance |
|---|---|
| W12-005 | Real unchanged preview4 ISO, content audit, BIOS D-I installation/ISO-free root proof and reviewed basic installed GUI observations exist. Normal Calamares, remaining workflows and firmware/hardware acceptance remain open. |
| W12-011 | Actual corrected D-I installation and ISO-free installed-root proof passed in `artifacts/install-passstdout-001/`; this is separate from Calamares and GUI acceptance. |
| W12-022 | Installed graphical session51793 completed0/guest-exited with read-only baseline unchanged and no cleanup errors. `docs/INSTALLED_DESKTOP_PREVIEW4.md` records default Wayland login/layout/menu, Dolphin/Kate, basic DOCX save/reopen/public export and lock/logout/relogin observations; automatic flags remain false. Full Office corpus and broader application/hardware coverage remain pending. |
| W12-040 next | Sole active VM75984: `artifacts/calamares-live-001/`, pristine ISO/new24GiB disk, KVM host CPU/2D virtio/BIOS/network none/7200s. Actual offline Calamares copy is running after reviewed vda-only summary and new public account. Poll/capture completion, preserve logs, then clean shutdown and subsequent ISO-free manual-disk child review. Do not start a duplicate guest. |
| W12-006 | Source checkpoint on main above; parent must review these project-only memory changes before the next nonforced synchronization. Generated disks/ISO/logs remain ignored and need independent preservation. |

Installed baseline SHA256 remains `58bcaea9b07c88797ac80fd8aed126862a1459561d061763a94764fecf74ffad`; ISO SHA256 remains `7d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c`. Normal UEFI/Secure Boot and physical hardware remain pending. No physical installation was performed.

| ID | Task | Depends | Owner | Status | Acceptance |
|---|---|---|---|---|---|
| W12-001 | Boundaries and persistent memory | none | lead | done | Sole repo located; six memory files in project |
| W12-002 | Architecture and compatibility research | 001 | research agent | done | Primary sources; supported/partial/alternative/unsupported; no untested claims |
| W12-003 | Contained build feasibility and implementation | 001 | build agent | implemented; restored25 guest tests and package gates pass | Runnable tooling; image writes isolated; verified inputs; fail closed |
| W12-004 | Desktop overlay and Office web integration | 002 | lead | preview4:36 guest tests/deterministic package pass; GUI pending | Runnable launchers, welcome/help, Windows-style desktop defaults |
| W12-005 | Integrate, build and validate milestone image | 003,004 | lead | real3.4GiB ISO built/hash/content audit passed; BIOS menu seen; diagnostic harness55tests pass; default Wayland black, modified X11 partialGUI; D-I8231 reached GRUB then late test pipeline failed; pass-stdout rerun93139 completed0; real ISO-free installed-root/configuration proof passed; sealed baseline retained; expanded82-test suite/package/shutdown passed; ISO-free GUI51793 active | Build logs/checksums; boot and install results or precise blockers |
| W12-006 | Release checkpoint and sync | 005 | lead | source checkpoints synchronized; release pending | Memory current; reviewed project-only commit synchronized |
| W12-007 | BIOS ISO evidence capture harness | 003,005 | research agent | guard integrated; all25 guest tests pass; ISO capture pending | Real contained ISO, screenshots/logs, new disposable disk only; no false success claim |
| W12-008 | Freeze release inputs and harden provenance | 005 | release_inputs/lead | cloud signature research complete (upstream missing); snapshots pending | Snapshot repositories/input authentication; reproducibility records and repeat build |
| W12-009 | Windows application compatibility milestone | 005 | release_inputs/lead | research complete; optional Bottles prototype preferred after base validation; unimplemented | Choose maintained runtime; exact app/version functional tests and honest limits |
| W12-010 | Reliable interrupted-builder resume | 003 | recovery agent/lead | frozen reboot, stale-lock/cache recovery and public chroot progress passed; full stages pending | Demonstrate interrupted long stage resumes with frozen source and refreshed proxy; current --resume is experimental |
| W12-011 | Automated BIOS disposable-disk installation and reboot harness | 005,012 | research agent/lead | real D-I and ISO-free disk boot passed; both QEMU runs0; GUI separate | Real D-I install callback plus installed boot evidence; no host devices; no Calamares certification |
| W12-012 | Verified project-local ISO inspection tools | 003 | build agent | done | Authenticated xorriso closure extracted to separate iso-tools; active QEMU files untouched |
| W12-013 | Bound live-disk synchronization temporary storage | 003 | build agent/lead | 18459 stopped0 afternetworkinterruption; no sync copies observed; pause branch untested | Exact-prefix age/inode audit, real disk preserved, measure bounded growth; no parallel exec polling |
| W12-014 | Restore execution access and reconcile original build | 001 | lead/infrastructure | done 2026-11-05: approved source restore verified; no old jobs/disks; no build active | Existing job/disk/output state established before any resume/new build; no duplicate VM |
| W12-015 | Read-only I/O telemetry for stale console diagnosis | 003 | boot_guard/lead | done: two actual QMP snapshots, counter delta validated | Serialized query-blockstats, existing guest unchanged, measured counters and honest limits |
| W12-016 | Conditional storage-backend feasibility | 013 | boot_guard/lead | research complete; prototype conditional, unimplemented | Primary sources, durability/test obligations; no current VM change; prototype only if sync blocks existing build |
| W12-017 | Recover current console without guest restart | 015 | boot_guard/build_restored/lead | done: UART ringbuf recovery and persistent reader executed | Observed serial0 stdio, preserve QMP pipe, bounded ringbuf output, no guest CPU/disk/boot change |
| W12-018 | Practical desktop release audit | 004,005 | desktop_audit/lead | source review complete; GUI execution pending | Concrete defects separated from unknowns, practical workflow validation before release |
| W12-019 | Real ISO content audit | 003,005 | boot_guard/lead | implemented/reviewed; authenticated tools startup passed; actual ISO pending | Frozen source/payload/core package/permissions/proxy/CA evidence; no boot claims |
| W12-020 | Interactive desktop validation harness | 003,005 | desktop_audit/lead | actual live attempt reached kernel/login; max/VGA default black; modified X11 panel/menu/Dolphin partial; constrained profiles55guesttests pass | Sole contained VM, safe QMP input/captures, new disk only, no false GUI pass |
| W12-021 | Controlled post-build image iteration plan | 005 | boot_guard/lead | source research complete; implementation/runtime pending | Preserve baseline/source; correct installer regeneration and manifests; version gates |
| W12-022 | ISO-free installed desktop QA | 011,020 | desktop_audit/lead | sealed proof producer/installed GUI child mode implemented/reviewed; 52 guest tests and actual QEMU graph pass; real installation/login pending | One-shot proof stamp, validated prior test disk, new writable child, baseline preserved; real reboot/GUI evidence |

| W12-023 | Fast contained unittest runner | 003 | lead/overlay_vm | done: third disposable VM35105 passed31tests/deterministic preview3 package/dpkg inspection; stopped | Fresh VM/source and bounded results; no host suite execution |
| W12-024 | Debian 13 host bootstrap | 014 | lead | done: prep72608 and TCG probe pass;91 authenticated packages | Native signed repositories/keyring; local extraction; actual startup and TCG probe; no host installs |

| W12-025 | Pinned Windows QA installer inputs | 009 | lead | done: real hashes/signature/offline/negative checks; no app execution | Locked public fixtures, no host execution, reproducible cache and honest assurance |

| W12-026 | Independent fixture-tool review | 025 | fixture_review_nov05/lead | done: reporting issue fixed; operational checks pass | Source review, bounded ownership, no false runtime claims |

| W12-027 | Sequential post-build validation queue | 005,019,007,011 | lead/fixture_review_nov05 | source reviewed; waiting-cancel passed;44581 canceled130 afternetworkstop; actual gates pending | No concurrent guests; frozen source/ISO/controller identity; cooperative helper cleanup; distinct evidence flags; actual gates pending |

| W12-028 | Stale live-build lock recovery | 010 | fixture_review_nov05/lead | done for observed lock: actual guard/quarantine/preservation passed; public chroot resumed; APT-cache030 recovered | Preserve original/cache/stage flags; guarded guest-only stale lock cleanup; actual resumed build evidence |

| W12-029 | Read-only stopped-builder inventory mode | 028 | lead/fixture_review_nov05/inspect_wrapper_review | done: inspections25448/41690/80287/72465 exit0/fresh complete reports; no ISO claims | Separate nonce-bound report, no recipe/cleanup, guarded existing disk, no false ISO success |

| W12-030 | Preserve/refresh corrupted target APT index cache | 028,029 | fixture_review_nov05/lead | done for observed snapshot: exact4cache quarantine/preservation and signed APT refresh advanced to9package upgrade; fullISO005active | Actual cache evidence; bounded quarantine; target dpkg/stages preserved; signed refresh and resumed build |

| W12-031 | Public Office workflow QA corpus | 005,009 | office_qa_fixtures_nov06/lead | done: realdeterministicgenerationtwice/ZIPCRC/XMLvalid; appworkflows pending | Deterministic runnable project-contained DOCX/XLSX/PPTX generator; public text/table/formulas/slides and expected values; actual open/edit/save/export/roundtrip in contained apps before compatibility claims |

| W12-032 | Bounded verified dependency prefetch and delivery | 005,030 | lead/package_plan_nov06/package_prefetch_nov06/guard_review_nov06 | historical catalog/1946-input plan passed; current inputs absent, no prefetch active; delivery/controller runtime pending | Actual signedcatalogSHA plan, bounded authorized batches, verified cache and nativeAPT verification after reviewed delivery; no signatures/TLS/permission bypass; actual resumed ISO build |

| W12-033 | Preview3 desktop and optional Windows Apps integration | 004,009 | lead/desktop_polish/windows_apps | implemented:31 guest tests and deterministic package pass; real GUI/app execution pending | Panel order, accessible offline help, installed Bottles routing with on-demand setup; no runtime preload |
| W12-034 | Exact post-chroot image finish contract | 032 | iso_finish/lead | documented; new installer inputs and executable bootstrap cache trust remain blockers | Preserve completed chroot, authenticate remaining inputs, public installer/binary/source then real ISO SHA/export |

| W12-035 | Restore execution and reconstruct lost preview3 build inputs | 014,023 | lead/infrastructure | upstream sparse ancestry restored; authenticated tools/cloud ready; real guest TLS/signature+36tests passed; full disk/ISO absent; total 7.84 GiB, expansion pending | Existing checkout/project boundary preserved; execution restored, original jobs/storage reconciled, current source restored, permitted dependencies and deliberate rebuild; no stale resume commands |

| W12-036 | Reject impossible resume before dependency access | 035 | lead/rebuild_review | source fixed; syntax and negative CLI checks passed; guest runtime pending | Retained disk/source/hash checked before tool/download/provenance; source validation before fresh disk; reject resume+prepare/probe |

| W12-037 | Managed sidecar proxy transport and bounded guest network proof | 035 | lead/proxy_helper/release_review | implemented/reviewed; real guest HTTPS/signature,36tests/package and shutdown passed | Fixed inherited upstream only; localhost relay; normal TLS and archive signatures; bounded connections; no direct fallback; provenance and actual contained evidence |

| W12-038 | Explicit contained VGA firmware for graphical gates | 012,020,022 | lead | actual missing-ROM failure reproduced; all 3 controllers fixed; real QEMU graph/readonly-baseline smoke and 52 guest tests pass | Only authenticated local VGA ROM; firmware startup and baseline preservation; OS/GUI validation still separate |

| W12-039 | Contained normal UEFI validation | 012,020 | lead | authenticated separate OVMF tools prepared; firmware descriptor/readme reviewed; actual UEFI boot/install pending | Read-only code, new writable vars copy, no physical devices; measured UEFI boot/install; Secure Boot separate |
| W12-040 | Actual graphical installer acceptance | 003,004,020 | lead | actual Calamares payload/config reviewed; offline live-user launch/partition/install/reboot pending | New disposable disk, normal account/admin/session, payload survives cleanup, ISO-free reboot and workflow evidence |

| ID | Task | Depends | Owner | Status | Acceptance |
|---|---|---|---|---|---|
| W12-041 | Explicit available-KVM test profiles | 003,011,020 | lead | reviewed/AST parsed; existing device access confirmed; guest/runtime validation pending | No host setup/fallback, fixed CPU choices, contained devices, actual KVM startup/desktop evidence |
| W12-042 | Honest manual installed-disk continuation | 020,040 | lead | BIOS-only wrapper and guest tests implemented/reviewed; runtime pending | Clean live provenance, stopped sealed baseline, readonly backing/new child, no ISO, distinct falseflags then reviewed boot/login/root evidence |

Current source-check47507 includes fresh-builder namespace/KVM/observer/QMP-lock safeguards plus10new guest tests; combined target97. OldISO normalUEFI live boot observed and stopped0/originalfirmwareunchanged; docs/UEFI_PREVIEW4.md. Corrected fresh build still not launched.

Combined source validation PASSED97guesttests/package/shutdown in artifacts/overlay-check-196e24e1e16eef4083a3ff138c4ab309, sourceSHA7e609eb2cef6c8fde337c4566a4d93a63fedac5011a33158fba07e6182e8f61a.64GiBfree/noVMactive. Ready to checkpoint and launch isolated clockfix-001 fullbuild.

W12-043 storage retention:11obsolete failed/check disks+derivedsquash removed,10.34GiB reclaimed; usefulauthenticatedinputs/caches and current/successfulbaselines retained. Retire old completedbuilder/oldbaselines after correctedcandidate acceptance. Currentclockfixbuild1524/monitor7783/queue64013 active; no duplicateVM. See latestHANDOFF.
