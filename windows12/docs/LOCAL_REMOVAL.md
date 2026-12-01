# Local removal and GitHub archive

## Restore Preview10 from another computer

Clone `https://github.com/avision1/AI-use.git` and work in `windows12/`. The source on `main` contains the build scripts, pinned inputs, desktop defaults, tests and validation instructions. Use the GitHub account with access to the draft to download its assets. [Windows12 draft archive](https://github.com/avision1/AI-use/releases/tag/untagged-5b3c9e6e3c2993a2d8b8)

`windows12-preview-media-manifest.json` gives the ordered parts, exact size and SHA-256 for each preserved ISO and QA disk archive. Its own SHA-256 is `4dbec822d569e6ab10dc8cbc4092714bc735bb0ae36b36556a69cee9f484edef`. Verify each required part against `windows12-preview-media-SHA256SUMS`, concatenate the parts in manifest order, and verify the assembled file. For QA disks, decode the assembled Zstandard file and check the decoded size and SHA-256 in the `decompression` entry. Historical harness records contain absolute paths and filesystem identities. Use a fresh install from the restored ISO to record new harness provenance on another computer.

`windows12-preview10-evidence.tar.gz` contains the frozen build inputs and firmware records for the recorded Preview5, 6, 7, 9 and 10 runs, plus the Preview10 installation, font and resource checks. `windows12-full-stop-qa-captures.tar.zst` contains the test-VM captures and their per-file checksum manifest. The original Preview5 and Preview6 ISOs use the separate `archive-manifest.json` in the same draft. Preserve the distinction when selecting parts for restoration.

`windows12-installed-recovery-records.tar.gz` contains the project-generated firmware and installed review records, including the Preview9 shutdown event log. Its SHA-256 is `45cd8ed349f26f91d9de68de4f6725483214ab9601f6bdde9eab2236d9685e56`. The exact built Preview10 desktop package is `windows12-preview10-desktop-overlay.deb`, SHA-256 `138ebff0f29ecbb4cad0617245368459476fb003c539c4fa559268f7e1eeece1`.

`windows12-historical-source-checkpoints.tar.gz` contains the frozen `clockfix-002`, `clockfix-003`, and Preview8 source snapshots and their own checksums. Its SHA-256 is `d838dcc63f2c2e56955bf98713d3646513958055ba928f09d7425d16e4ce669d`.

Follow [the build runbook](../RUNBOOK.md) to build from source in an isolated VM. Fetch the builder base from the Debian URL pinned in `build/builder-image.lock.json` and verify the recorded checksums. Use the archived ISO for an exact copy of a released preview. A fresh build from package mirrors can select newer packages.

## November 6 archival checkpoint

The user explicitly requested deletion of all local Windows12 project files and thread-created build tooling, while keeping the continue skill. This overrides prior retention and resume guidance. No target package installation, host package installation, physical-disk change or boot-setting modification was performed; all image tooling and writable build state were contained in windows12.

Source and current memory are on GitHub main. The draft release `windows12-local-archive-20261106` preserves the earlier preview ISO split into four numeric parts, the pinned pristine upstream Debian cloud image, `windows12-evidence-and-inputs.tar.gz`, `archive-manifest.json` and `SHA256SUMS`. All assets must be verified before deleting local state. The release is an archive, not a corrected distribution release.

To recover the old ISO, download its four parts and concatenate them in order. The combined SHA256 must be `7d36b5847fba7240ee2795bb42ff3ea841652569b7eb983cfec6ea96968ae11c` (3,579,805,696 bytes). The evidence archive contains 614 selected regular files, including public QA screenshots/logs/results/documents, available signed metadata/packages, frozen original/corrected source and the static-only manual network/reboot drafts. The per-file manifest records sizes and SHA256; SHA256SUMS covers uploaded assets. Drafts remain unapplied and unvalidated at runtime.

The corrected clockfix-001 build was intentionally stopped while compressing SquashFS. No corrected ISO was produced. Its disposable build disk, installed-test disks and extracted caches will be removed after successful archive verification. There is no supported continuation after removal; rebuild in a new contained VM. Original target .deb cache coverage is incomplete and repositories are mutable, so preservation is not a byte-identical reconstruction guarantee.

The project working directory is deleted, and Windows12 index entries are marked skip-worktree to avoid accidental remote source deletion. Shared parent Git history/metadata is retained because it contains unrelated projects. The user-requested global continue skill and its global fallback remain installed; the obsolete backup created during its setup is removed. The existing GitHub CLI predates this project/thread and is retained. No global package/configuration rollback is needed.
