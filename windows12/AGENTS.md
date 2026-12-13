# Windows12 engineering instructions

## Source-only recovery — 2026-12-12

The user requested removal of the local checkout and generated Preview14 ISO. The source and project notes matched GitHub main at `2de5f52` before this update. On a new request, use a fresh sparse clone of main and run `git sparse-checkout set windows12`. Rebuild the ISO using RUNBOOK.md before testing. The earlier ISO retention and verification instructions below are historical. No new guest tests were run during cleanup.

## Current managed session

Follow the [managed-session runbook](RUNBOOK.md#managed-session-without-kvm-or-network-sockets) when this session has no KVM or socket access. Keep one low-priority VM active, measure RAM and SSD headroom before each launch, and keep the project under 30 GB total allocation. Reconcile actual artifacts and GitHub main before relying on older checkpoints.

## Efficiency and upstream issues

Measure startup, settled CPU, RAM and storage on the exact VM profile and image. Accept footprint reductions after checking equivalent functionality and startup/runtime performance. Apply and test downstream fixes in this project first.

Consider an upstream GitHub issue only for a well-vetted defect attributable to that project. Search existing open and closed reports and skip duplicates. Draft the report with evidence and identify the actual AI model that found it while working on Windows12. Only after drafting, ask five agents to review whether the issue warrants maintainer time. Include at least one GPT-6.2 Astra reviewer and one GPT-6.1 Sol reviewer. Submit only with five approvals and a dedicated AI GitHub credential, separate from the user's personal account.

## Current status — Preview14 stopped and cleaned up

Use the [current handoff](HANDOFF.md) and [Preview14 restart instructions](RUNBOOK.md#preview14-restart-after-cleanup) on a new user request. The only retained generated artifact is the Preview14 ISO. Older removal and other restart instructions below are historical. Keep all work scoped to windows12 and preserve unrelated repository history.

## Historical status — complete local removal requested

The user requested removal of the entire local Windows12 working directory, VM disks, ISO, tools, caches and temporary files, while retaining the global continue skill. This supersedes every older instruction below about retained local disks or resuming `clockfix-001`. Source is preserved on GitHub main; the preview ISO, 614 selected evidence/input files, frozen source snapshots and unapplied drafts are archived in the GitHub draft release `windows12-local-archive-20261106`. See `docs/LOCAL_REMOVAL.md`. After verified upload and cleanup, no local VM continuation is available; rebuild in a new contained environment. Shared parent Git metadata is retained to preserve unrelated repository history.

Build an actual installable Linux distribution with a cohesive Windows-style experience. Support everyday workflows, including Microsoft Office via web applications where appropriate. Never claim Windows parity or tested support without evidence.

## Absolute boundary this run
The `windows12/` directory in the sole existing `AI-use` checkout (resolve its absolute path in each environment).
Every project write, dependency, cache, temporary file, log, output and agent file must stay here. Only normal Git tracking/commit/synchronization metadata may be written in the parent `.git`. Never edit the parent README, LICENSE, instructions, sibling projects, global config, host packages, host disks, or boot settings. Image `/etc` and `/usr` are allowed only in contained image storage. No root workflow files. Use project-local HOME, TMPDIR and XDG/cache directories for subprocesses. No physical installation. Isolation must fail closed; never run image package installation against the host.

## Resume
Read HANDOFF.md, PROJECT_STATE.md, TASKS.md, DECISIONS.md, RUNBOOK.md. Inspect Git branch/log/status scoped to windows12 and recorded running jobs. Reconcile real outputs before restarting jobs. Work on the highest-priority actionable task and update all memory after meaningful progress. Agents own only assigned paths; no agent commits unless explicitly assigned. Parent integrates and reviews.

## Initial repository map
`docs/`: evidence/validation, LIVE_OBSERVABILITY.md (console recovery), DESKTOP_AUDIT.md (release gates); `scripts/`: build and validation tools; `image/`: target filesystem overlays; `tests/`: checks; `.work/`: ignored caches and temporary work; `artifacts/`: ignored generated images and logs.

## Checkpoints
Update task IDs, branch/commit, validation, blockers and exact next command. Stage only windows12 paths; inspect all staged names and diff before committing. Preserve unrelated work. Synchronize through existing repository only, without force push. No large binaries in Git. Generated artifacts need explicit checksums and build provenance; original signed inputs must be archived separately for long-term reconstruction.

## Essential commands (from windows12; environment setup in RUNBOOK)
- `python3 -B scripts/build-tools.py`: prepare authenticated local tools, no install.
- `python3 -B scripts/build-vm.py --probe`, `--prepare`, then no flag: isolated VM build.
- `python3 -B scripts/build-tools.py --profile iso`: separate authenticated xorriso/unsquashfs tool tree.
- `python3 -B scripts/audit-iso.py <real-ISO> --source-archive .work/builder/checks.tar`: content gates, frozen source lock required; not a boot test.
- `python3 -B scripts/desktop-test.py <real-ISO>` in TTY: contained interactive GUI evidence after builder stops; docs/DESKTOP_TEST.md, public test data only.
- `python3 -B scripts/probe-qmp.py status` or `blockstats`: read-only state/I/O evidence; counters do not certify build success.
- `python3 -B scripts/probe-qmp.py quit`: stop only the recorded build VM when deliberately authorized by task context.
- `python3 -B scripts/build-vm.py --resume --inspect-resume --package-stage`: read-only inventory for current approved package stage; reconcile jobs first. Bare --resume is refused to protect retained work.
- `python3 -B scripts/boot-test.py artifacts/vm-build/windows12-amd64-preview.iso`: collect BIOS evidence only after real ISO exists.
- `python3 -B scripts/export-staged-tree.py`: export reviewed staged project text for authenticated GitHub main checkpoint.
Guest test command: `python3 -B -m unittest discover -s /root/windows12-checks/tests -v`. Do not run image build/package installation/test suites against the host.

Before launching a new build, runner.lock and existing QMP controls must exclude a live previous job. Do not unlink control FIFOs, replace source snapshots or rename exit markers while a job may be alive. The current bootstrap host wrapper has a launch guard; reconcile old jobs first.

## Environment unavailable
If the selected execution environment becomes unavailable, stop runtime/file operations and checkpoint through the existing GitHub connection under windows12/. Mark all job/disk/monitor status UNKNOWN until verified after restoration. An agent-scoped unknown handle is not proof of termination. Do not create replacement repos, auxiliary checkouts, host installations or broaden the boundary to work around lost access. Reconcile original state before resume/rebuild; Git preserves source/memory, not ignored transient disks.

## Host and runtime checkpoint — 2026-11-06
Current sole project is `/home/avision/gitclone/AI-use/windows12/` on Linux Mint 22.3/Noble, x86_64. User authorizes useful subagents and nonforced publishing to main when every changed path is inside windows12. Latest verified local/remote main before this handover is `ed2d15e92484aabbe2a664745e2a3fc92bed5249`; fetch fresh main and preserve concurrent advancement.

Corrected build `clockfix-001` was deliberately stopped at the user's handover request. Its guest powered off cleanly during SquashFS compression; controller exited1 without a successful export, monitor exited0, validation queue exited130. Current inspection found no project builder/QEMU/monitor/validation process and no QMP listener. The partial 15.7GB qcow2, exact frozen source and logs remain under the project. There is no corrected ISO and no supported named-run resume; see the current HANDOFF before any build. Original preview4 ISO has real BIOS install/desktop and UEFI live-boot evidence but lacks the `util-linux-extra`/`hwclock` correction. Do not imply partial build, source tests or old ISO are the corrected release.

Current filesystem is 234GiB total with about60GiB available. Preserve useful authenticated tools, signed inputs, pinned cloud image and caches. No host packages, physical disks or boot settings were changed. All project writes, caches, temporary files and outputs stay inside this directory; only normal Git metadata may be written in its parent. Keep original signed inputs and ignored runtime artifacts independently preserved because Git retains source/memory only.
