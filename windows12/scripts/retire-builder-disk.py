#!/usr/bin/env python3
"""Retire one completed, audited fresh-run builder disk. Dry run by default."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import struct
import sys
import time
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
RUNS = runpy.run_path(str(ROOT / 'scripts/build-run-state.py'))
exclusive_runner = runpy.run_path(str(ROOT / 'scripts/boot-test.py'))['exclusive_runner']
MIB = 2 ** 20


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f'Single-link regular file required at {path}')
    return info


def open_read(path):
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb')


def evidence(path, snapshots, *, limit, digest_only=False):
    before = identity(regular(path))
    with open_read(path) as source:
        opened = os.fstat(source.fileno())
        if identity(opened) != before:
            raise ValueError(f'Evidence changed while opening {path}')
        if not 0 < opened.st_size <= limit:
            raise ValueError(f'Missing or oversized evidence at {path}')
        if digest_only:
            digest = hashlib.sha256()
            remaining = opened.st_size
            while remaining:
                block = source.read(min(MIB, remaining))
                if not block:
                    raise ValueError(f'Evidence truncated while hashing {path}')
                digest.update(block)
                remaining -= len(block)
            value = digest.hexdigest()
        else:
            value = source.read(limit + 1)
            if len(value) != opened.st_size:
                raise ValueError(f'Evidence changed while reading {path}')
        if identity(os.fstat(source.fileno())) != before or identity(regular(path)) != before:
            raise ValueError(f'Evidence changed while reading {path}')
    snapshots[path] = before
    return value


def read_json(path, snapshots):
    def distinct(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError(f'Duplicate JSON keys in {path}')
        return result

    result = json.loads(evidence(path, snapshots, limit=MIB), object_pairs_hook=distinct)
    if not isinstance(result, dict):
        raise ValueError(f'Expected JSON object in {path}')
    return result


def exported_digest(path, name, snapshots):
    record = evidence(path, snapshots, limit=4096).decode('ascii').strip()
    match = re.fullmatch(r'([0-9a-f]{64}) [ *]' + re.escape(name), record)
    if not match:
        raise ValueError(f'Unique export checksum required for {name}')
    return match[1]


def qcow2_backing(path, *, required=False):
    with open_read(path) as source:
        head = source.read(104)
        if head[:4] != b'QFI\xfb' and not required:
            return None
        if len(head) < 72 or head[:4] != b'QFI\xfb':
            raise ValueError(f'Invalid QCOW2 header at {path}')
        version, offset, length = struct.unpack_from('>IQI', head, 4)
        if (version not in (2, 3) or (version == 3 and len(head) < 104)
                or bool(offset) != bool(length) or length > 1023):
            raise ValueError(f'Unsupported QCOW2 header at {path}')
        if version == 3 and int.from_bytes(head[72:80], 'big') & 4:
            raise ValueError(f'QCOW2 external data file prevents safe retirement: {path}')
        if not length:
            return None
        if offset < (104 if version == 3 else 72) or offset + length > os.fstat(source.fileno()).st_size:
            raise ValueError(f'Invalid QCOW2 backing extent at {path}')
        source.seek(offset)
        raw = source.read(length)
        if len(raw) != length or b'\0' in raw or b':' in raw:
            raise ValueError(f'Unsupported QCOW2 backing path at {path}')
    return (path.parent / os.fsdecode(raw)).resolve()


def reject_children(disk):
    def fail(error):
        raise error

    # Look at file signatures, so a renamed QCOW2 child is still detected.
    for directory, _, names in os.walk(ROOT, onerror=fail, followlinks=False):
        for name in names:
            path = Path(directory) / name
            if path == disk or not stat.S_ISREG(path.lstat().st_mode):
                continue
            if qcow2_backing(path, required=path.suffix == '.qcow2') == disk:
                raise ValueError(f'Retained QCOW2 backs onto this builder disk: {path}')


def verify_build(selected, active, audit_path, snapshots):
    output = selected['output']
    disk = selected['disk']
    strict = RUNS['strict']

    def export(name):
        return strict(ROOT, output / name)

    if evidence(export('build.exit'), snapshots, limit=64).strip() != b'0':
        raise ValueError('Builder did not report exit 0')
    run = read_json(export('run.json'), snapshots)
    command = run.get('command')
    drive = f'file={disk},if=virtio,format=qcow2'
    if (run.get('fresh_run') != selected['fresh_run'] or run.get('resume') is not False
            or run.get('disk') != str(disk) or run.get('run_work') != str(selected['work'])
            or run.get('output') != str(output)
            or not re.fullmatch('[0-9a-f]{32}', str(run.get('active_run_nonce')))
            or (active['fresh_run'] == selected['fresh_run'] and active.get('nonce') != run.get('active_run_nonce'))
            or not isinstance(command, list)
            or [(flag, option) for flag, option in zip(command, command[1:]) if flag == '-drive'] not in (
                [('-drive', drive)], [('-drive', drive + ',discard=unmap')])):
        raise ValueError('Run record does not attest the named fresh-run builder')
    base = read_json(export('input-provenance.json'), snapshots)
    base_name = Path(urlsplit(base.get('url', '')).path).name
    base_path = strict(ROOT, selected['base'] / base_name)
    if (not re.fullmatch(r'debian-13-genericcloud-amd64-[0-9-]+\.qcow2', base_name)
            or qcow2_backing(disk, required=True) != base_path):
        raise ValueError('Disk does not use the recorded Debian cloud backing image')
    regular(base_path)

    iso = export('windows12-amd64-preview.iso')
    checksum = export('SHA256SUMS')
    iso_hash = exported_digest(checksum, iso.name, snapshots)
    source_hash = evidence(selected['source_lock'], snapshots, limit=128).strip().decode('ascii')
    audit = read_json(audit_path, snapshots)
    version = audit.get('expected_package_version')
    if (audit.get('audit_passed') is not True or audit.get('outcome') != 'content-audit-passed'
            or audit.get('iso') != str(iso) or audit.get('output') != str(audit_path.parent)
            or audit.get('iso_sha256') != iso_hash or audit.get('source_archive') != str(selected['checks'])
            or not re.fullmatch('[0-9a-f]{64}', source_hash) or audit.get('source_sha256') != source_hash
            or run.get('source_sha256') != source_hash or not isinstance(version, str)
            or not re.fullmatch(r'[0-9][A-Za-z0-9.+~\-]*', version)):
        raise ValueError('Audit does not attest this ISO and frozen source')
    if (evidence(selected['checks'], snapshots, limit=32 * MIB, digest_only=True) != source_hash
            or evidence(iso, snapshots, limit=12 * 1024 * MIB, digest_only=True) != iso_hash):
        raise ValueError('Frozen source or exported ISO digest changed')

    package = export(f'windows12-desktop_{version}_all.deb')
    package_hash = exported_digest(export('desktop-SHA256SUMS'), package.name, snapshots)
    if evidence(package, snapshots, limit=8 * MIB, digest_only=True) != package_hash:
        raise ValueError('Exported desktop package digest changed')
    manifest = export('windows12-amd64-preview.packages')
    package_rows = [line.split() for line in evidence(manifest, snapshots, limit=16 * MIB).decode().splitlines()]
    if [row for row in package_rows if row and row[0] == 'windows12-desktop'] != [['windows12-desktop', version]]:
        raise ValueError('Exported package manifest lacks the audited desktop version')
    return {'iso_sha256': iso_hash, 'source_sha256': source_hash, 'desktop_sha256': package_hash}


def retire(slug, audit_result, apply):
    selected = RUNS['paths'](ROOT, slug)
    disk = selected['disk']
    audit = RUNS['strict'](ROOT, audit_result or ROOT / 'artifacts' / f'audit-{slug}' / 'result.json')
    receipt = RUNS['strict'](ROOT, selected['work'] / 'disk-retirement.jsonl')
    regular(selected['runner_lock'])
    with exclusive_runner():
        active, active_digest = RUNS['active'](ROOT)
        before = regular(disk)
        if receipt.exists():
            raise ValueError(f'Existing retirement receipt requires reconciliation: {receipt}')
        snapshots = {}
        hashes = verify_build(selected, active, audit, snapshots)
        reject_children(disk)
        RUNS['unchanged'](ROOT, active_digest)
        for path, snapshot in snapshots.items():
            if identity(regular(RUNS['strict'](ROOT, path))) != snapshot:
                raise ValueError(f'Evidence changed before retirement: {path}')
        if identity(regular(RUNS['strict'](ROOT, disk))) != identity(before):
            raise ValueError('Builder disk changed before retirement')
        result = {'fresh_run': slug, 'disk': str(disk), 'audit': str(audit), **hashes,
                  'allocated_bytes': before.st_blocks * 512, 'bytes': before.st_size,
                  'device': before.st_dev, 'inode': before.st_ino, 'receipt': str(receipt), 'applied': False}
        if apply:
            write_retirement(disk, receipt, before, result)
        return result


def write_retirement(disk, receipt, before, result):
    # Pin the run directory and record intent durably before removing one entry.
    directory = os.open(disk.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        descriptor = os.open(receipt.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as log:
            log.write(json.dumps({**result, 'state': 'prepared', 'time': time.time()}) + '\n')
            log.flush()
            os.fsync(log.fileno())
            os.fsync(directory)
            check = os.stat(disk.name, dir_fd=directory, follow_symlinks=False)
            if identity(check) != identity(before):
                raise ValueError('Builder disk changed before unlink')
            os.unlink(disk.name, dir_fd=directory)
            os.fsync(directory)
            result['applied'] = True
            log.write(json.dumps({'state': 'removed', 'time': time.time()}) + '\n')
            log.flush()
            os.fsync(log.fileno())
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fresh_run', help='Name passed to build-vm.py --fresh-run')
    parser.add_argument('--audit-result', type=Path, help='Contained result.json, otherwise artifacts/audit-<run>/result.json')
    parser.add_argument('--apply', action='store_true', help='Remove the verified builder disk and write a receipt')
    args = parser.parse_args()
    try:
        result = retire(args.fresh_run, args.audit_result, args.apply)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
