#!/usr/bin/env python3
"""Build in a full VM (default TCG/max; explicit fresh-run KVM supported). No host mounts, chroot, package installs or block devices.
Writable guest storage: project-contained .work/builder/build.qcow2;
exports remain inside project artifacts/ (separate inspection runs).
"""
from pathlib import Path
import atexit, argparse, hashlib, http.server, json, os, shlex, shutil, subprocess, tarfile, tempfile, threading, urllib.parse, time, socket, re, fcntl, select, stat, errno, secrets, runpy
ROOT=Path(__file__).resolve().parents[1]
HOST_WRAPPER_SHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
def bounded(path):
 if not path.resolve().is_relative_to(ROOT):raise SystemExit('Path escapes project: '+str(path))
 return path
def output_file(path):
 bounded(path)
 try:info=path.lstat()
 except FileNotFoundError:return path
 if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
  raise SystemExit('Output must be a single-link regular file: '+str(path))
 return path
BASE_WORK=bounded(ROOT/'.work/builder')
WORK=BASE_WORK
TOOLS=BASE_WORK/'tools'
OUT=bounded(ROOT/'artifacts/vm-build')
RUNS=runpy.run_path(str(ROOT/'scripts/build-run-state.py'),run_name='builder_run_state')
MIB=1024**2
MAX_SOURCE_SIZE=32*MIB
EXPORT_ADDRESS=('127.0.0.1',8765)
EXPORT_LIMITS={
 'build.exit':64, 'guest-build.log':64*MIB, 'desktop-SHA256SUMS':4096,
 'windows12-amd64-preview.iso':12*1024*MIB, 'windows12-amd64-preview.packages':16*MIB,
 'SHA256SUMS':4096, 'builder-inspection.json':MIB//4, 'builder-recovery.json':MIB//4,
 'package-download-plan.json':2*MIB, 'package-catalog-audit.json':2*MIB,
 'package-catalog-refresh.json':16*MIB, 'package-cache-import.json':32*MIB,
 'package-stage-result.json':2*MIB, 'package-stage.packages':2*MIB,
}

def save_export(target, source, length):
 # Never truncate a predictable partial file or expose an incomplete export.
 output_file(target)
 deadline=time.monotonic()+3600
 with tempfile.TemporaryDirectory(dir=target.parent,prefix='.export-') as directory:
  partial=Path(directory)/target.name
  remaining=length
  with partial.open('xb') as destination:
   while remaining:
    if time.monotonic()>deadline:raise TimeoutError('Export deadline exceeded')
    block=source.read1(min(MIB,remaining))
    if not block:raise EOFError('Truncated export')
    destination.write(block)
    remaining-=len(block)
  output_file(target)
  partial.replace(target)

def private_serial_log(path):
 # Cloud-init can log its DMI seed URL even when the HTTP logs redact it.
 target=output_file(path)
 descriptor=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
 stream=os.fdopen(descriptor,'ab')
 try:
  info=os.fstat(stream.fileno())
  if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
   raise ValueError('Serial log must be a single-link regular file')
  os.fchmod(stream.fileno(),0o600)
  return stream
 except BaseException:
  stream.close()
  raise

def seed_smbios(serial):
 # Type 1 System Information, with manufacturer, product and serial strings.
 # Store this in an anonymous file descriptor so the seed URL's credential
 # is not exposed through the QEMU command line or the build provenance.
 fields=bytes((1,27,0,1,1,2,0,3))+bytes(16)+bytes((6,0,0))
 return fields+b'QEMU\x00Standard PC (i440FX + PIIX, 1996)\x00'+serial.encode('ascii')+b'\x00\x00'

def secure_guest_export(guest):
 # Legacy recovery reuses a frozen guest script. Add the header in memory
 # only after finding its exact uploader once, preserving that archive.
 request=" connection.putrequest('PUT','/output/'+path.name)\n"
 if guest.count(request)!=1:raise SystemExit('Frozen guest uploader requires review')
 header=" connection.putheader('Authorization','Bearer '+__import__('os').environ['WINDOWS12_BUILD_EXPORT_TOKEN'])\n"
 return guest.replace(request,request+header)

class BuilderHTTPServer(http.server.ThreadingHTTPServer):
 def __init__(self,address,handler):
  self.slots=threading.BoundedSemaphore(8)
  super().__init__(address,handler)

 def get_request(self):
  connection,address=super().get_request()
  connection.settimeout(30)
  return connection,address

 def process_request(self,request,address):
  if not self.slots.acquire(blocking=False):
   self.shutdown_request(request)
   return
  try:super().process_request(request,address)
  except BaseException:
   self.slots.release()
   raise

 def process_request_thread(self,request,address):
  try:super().process_request_thread(request,address)
  finally:self.slots.release()

def main():
 global OUT,WORK
 WORK=BASE_WORK;OUT=bounded(ROOT/'artifacts/vm-build')
 ap=argparse.ArgumentParser(description=__doc__)
 media=ap.add_mutually_exclusive_group()
 media.add_argument('--graphical-only',action='store_true',help='Fresh Calamares media with its own offline boot package pool')
 media.add_argument('--compact',action='store_true',help='Fresh dual-installer media with firmware in the live filesystem only')
 ap.add_argument('--prepare',action='store_true',help='Download checksum-verified official builder image only')
 ap.add_argument('--probe',action='store_true',help='Run QEMU TCG firmware for 10s with no disk/network')
 ap.add_argument('--resume',action='store_true',help='Resume an existing VM disk, not a new build')
 ap.add_argument('--continue-package-stage',type=Path,metavar='PLAN',help='Import the fully verified cache and run only the public chroot stage with no-download; no ISO claim')
 ap.add_argument('--refresh-package-catalogs',action='store_true',help='Quarantine reproducible repository caches and run strict native metadata update only; no install/build')
 ap.add_argument('--package-stage',action='store_true',help='Select explicit security-upgraded package-stage profile for read-only inspection')
 ap.add_argument('--plan-package-downloads',action='store_true',help='Export exact signed-catalog package download plan from retained target; no install/build')
 ap.add_argument('--inspect-resume',action='store_true',help='Boot existing disk only for read-only build-state inventory; separate output, never ISO success')
 ap.add_argument('--continue-after-bootstrap',action='store_true',help='Explicit recovery boot: verify retained bootstrap and continue public stages, preserving frozen source')
 ap.add_argument('--refresh-target-indexes',action='store_true',help='Explicitly quarantine the two inspected bad APT indexes and regenerable binary caches; requires guarded continuation')
 ap.add_argument('--fresh-run',help='NEW isolated full-build slug; never resumes or replaces the legacy candidate')
 ap.add_argument('--accelerator',choices=('tcg','kvm'),default='tcg',help='Explicit acceleration; nondefault hardware requires --fresh-run')
 ap.add_argument('--cpu-profile',choices=('max','host'),default='max',help='Fixed CPU profile; host requires KVM and --fresh-run')
 ap.add_argument('--vcpus',type=int,choices=(2,4),default=2,help='Guest CPU count; 4 requires a fresh KVM build')
 args=ap.parse_args()
 if args.fresh_run is not None and any((args.prepare,args.probe,args.resume,args.continue_package_stage,args.refresh_package_catalogs,args.package_stage,args.plan_package_downloads,args.inspect_resume,args.continue_after_bootstrap,args.refresh_target_indexes)):ap.error('--fresh-run supports only a NEW full build; no preparation, probe, stage or resume')
 if (args.compact or args.graphical_only) and not args.fresh_run:ap.error("Media profiles require --fresh-run")
 if args.vcpus != 2 and (args.fresh_run is None or args.accelerator != 'kvm'):
  ap.error('--vcpus 4 requires --fresh-run and --accelerator kvm')
 try:
  RUNS['require_profile'](args.accelerator,args.cpu_profile,args.fresh_run)
  run_paths=RUNS['require_new'](ROOT,args.fresh_run) if args.fresh_run is not None else RUNS['paths'](ROOT)
 except (OSError,ValueError) as error:ap.error(str(error))
 if args.fresh_run is not None:WORK=run_paths['work'];OUT=run_paths['output']
 if args.resume and (args.prepare or args.probe):ap.error('--resume cannot be combined with --prepare or --probe')
 if sum(map(bool,(args.prepare,args.probe,args.inspect_resume,args.plan_package_downloads,args.refresh_package_catalogs,args.continue_after_bootstrap,args.continue_package_stage)))>1:ap.error('Choose only one build operation')
 if args.continue_package_stage:
  if not args.resume or args.refresh_target_indexes:ap.error('--continue-package-stage requires --resume alone with its plan')
  OUT=bounded(ROOT/'artifacts'/('package-stage-'+str(time.time_ns())))
 if args.refresh_package_catalogs:
  if not args.resume:ap.error('--refresh-package-catalogs requires --resume')
  OUT=bounded(ROOT/'artifacts'/('catalog-refresh-'+str(time.time_ns())))
 if args.resume and not any((args.prepare,args.probe,args.inspect_resume,args.plan_package_downloads,args.refresh_package_catalogs,args.continue_after_bootstrap,args.continue_package_stage)):ap.error('Bare --resume can replay bootstrap over retained work; choose an explicit inspection or continuation operation')
 if args.package_stage and not args.inspect_resume:ap.error('--package-stage requires --resume --inspect-resume')
 if args.plan_package_downloads:
  if not args.resume or args.prepare or args.probe or args.inspect_resume or args.continue_after_bootstrap or args.refresh_target_indexes:ap.error('--plan-package-downloads requires --resume alone')
  OUT=bounded(ROOT/'artifacts'/('package-plan-'+str(time.time_ns())))
 if args.inspect_resume:
  if not args.resume or args.prepare or args.probe or args.continue_after_bootstrap:ap.error('--inspect-resume requires --resume alone')
  OUT=bounded(ROOT/'artifacts'/('builder-inspect-'+str(time.time_ns())))
 if args.continue_after_bootstrap and (not args.resume or args.prepare or args.probe or args.inspect_resume):ap.error('--continue-after-bootstrap requires --resume alone')
 if args.refresh_target_indexes and not args.continue_after_bootstrap:ap.error('--refresh-target-indexes requires --resume --continue-after-bootstrap')
 planned_dirs=([BASE_WORK] if args.fresh_run is not None else [WORK,OUT]+[WORK/name for name in ['home','tmp','cache','config','data','state']])
 for p in planned_dirs:bounded(p)
 for p in planned_dirs:p.mkdir(parents=True,exist_ok=True)
 for p in [WORK,OUT,ROOT/'image']:
  if not p.resolve().is_relative_to(ROOT):raise SystemExit('Symlink escapes project: '+str(p))
 lock_path=BASE_WORK/'runner.lock'
 if lock_path.is_symlink():raise SystemExit('Runner lock symlink refused')
 lock_handle=output_file(lock_path).open('a')
 try:fcntl.flock(lock_handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise SystemExit('Another project build runner holds runner.lock; inspect its recorded job')
 # Older runners did not hold runner.lock. Refuse live or ambiguous QMP controls.
 qmp_existing=BASE_WORK/'qmp'
 qmp_in=Path(str(qmp_existing)+'.in');qmp_out=Path(str(qmp_existing)+'.out')
 if qmp_in.exists() or qmp_out.exists():
  for path in [qmp_in,qmp_out]:
   if path.is_symlink() or not path.exists() or not stat.S_ISFIFO(path.stat().st_mode):raise SystemExit('Ambiguous QMP controls; reconcile before launch')
  guard_file=output_file(BASE_WORK/'qmp-client.lock').open('a')
  try:fcntl.flock(guard_file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise SystemExit('Another QMP client is active; reconcile before launch')
  reader=os.open(qmp_out,os.O_RDONLY|os.O_NONBLOCK)
  writer=None
  try:
   try:writer=os.open(qmp_in,os.O_WRONLY|os.O_NONBLOCK)
   except OSError as error:
    if error.errno!=errno.ENXIO:raise SystemExit('Cannot reconcile prior QMP controls: '+str(error))
   if writer is not None:
    identifier='launch-guard-'+str(time.time_ns())
    for request in [{'execute':'qmp_capabilities'},{'execute':'query-status','id':identifier}]:os.write(writer,(json.dumps(request)+'\n').encode())
    buffer=b'';deadline=time.monotonic()+3
    while time.monotonic()<deadline:
     if not select.select([reader],[],[],0.25)[0]:continue
     buffer+=os.read(reader,65536)
     while b'\n' in buffer:
      line,buffer=buffer.split(b'\n',1)
      try:response=json.loads(line)
      except ValueError:continue
      if response.get('id')==identifier:raise SystemExit('An existing VM answers QMP; refusing another launch ('+str(response.get('return',response))+')')
    raise SystemExit('Prior QMP has a listener but no confirmed status; reconcile it before launch')
  finally:
   os.close(reader)
   if writer is not None:os.close(writer)
   guard_file.close()

 if not (args.prepare or args.probe):
  # Fail before occupying a fresh run name or creating a guest disk when
  # the execution environment forbids the required loopback transport.
  try:
   with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    listener.bind(EXPORT_ADDRESS)
  except OSError as error:
   raise SystemExit(f'Build requires a local seed/export listener on {EXPORT_ADDRESS}: {error}') from error

 if not (args.prepare or args.probe or args.resume):
  # Preview9 used 19.34 GB for the builder plus 3.32 GB for export.
  try:RUNS['require_space'](ROOT,os.environ,24_000_000_000)
  except (OSError,ValueError,subprocess.TimeoutExpired) as error:raise SystemExit(str(error)) from error
 if args.fresh_run is not None:
  # Recheck under the fixed shared lock; never create a candidate beside a live VM.
  RUNS['require_new'](ROOT,args.fresh_run)
  WORK.mkdir(parents=True,mode=0o700);OUT.mkdir(parents=True,mode=0o700)
  for name in ['home','tmp','cache','config','data','state']:(WORK/name).mkdir()

 # Reject impossible recovery before tool checks, downloads or provenance writes.
 # Keep these checks under the shared lock and after old VM reconciliation.
 disk=output_file(WORK/'build.qcow2')
 checks=output_file(WORK/'checks.tar')
 source_lock=output_file(WORK/'build-source.sha256')
 if not args.prepare and not args.probe:
  if args.resume:
   for retained in [disk,checks,source_lock]:
    if not retained.is_file():raise SystemExit('Resume requires preserved regular file: '+str(retained))
   source_hash=hashlib.sha256(checks.read_bytes()).hexdigest()
   if source_lock.read_text().strip()!=source_hash:raise SystemExit('Archived source digest mismatch; refusing resume')
   print('Resuming frozen source snapshot',source_hash,flush=True)
  elif disk.exists():
   raise SystemExit('Build disk exists. Preserve it and choose an explicit --resume operation; no automatic deletion.')
  elif shutil.disk_usage(ROOT).free<8*1024**3:
   raise SystemExit('Fresh image build requires at least 8 GiB free before dependency access or disk creation; the installation gate alone requires that much. Use a 40+ GiB project filesystem and retain build/export headroom.')

 active_record=None
 if not args.prepare and not args.probe:
  full=not any((args.inspect_resume,args.plan_package_downloads,args.refresh_package_catalogs,args.continue_package_stage))
  # Serialize publication against a monitor's pinned QMP operation.
  with output_file(BASE_WORK/'qmp-client.lock').open('a') as publish_lock:
   try:fcntl.flock(publish_lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:raise SystemExit('QMP client active during run publication; reconcile before retry')
   active_record=RUNS['publish'](ROOT,run_paths,OUT,args.accelerator,args.cpu_profile,full=full)

 env=os.environ.copy()
 env.update(HOME=str(WORK/'home'),TMPDIR=str(WORK/'tmp'),XDG_CACHE_HOME=str(WORK/'cache'),XDG_CONFIG_HOME=str(WORK/'config'),XDG_DATA_HOME=str(WORK/'data'),XDG_STATE_HOME=str(WORK/'state'),PYTHONDONTWRITEBYTECODE='1')
 lib=bounded(TOOLS/'usr/lib/x86_64-linux-gnu')
 env['LD_LIBRARY_PATH']=str(lib)+':'+str(bounded(TOOLS/'lib/x86_64-linux-gnu'))
 env['QEMU_MODULE_DIR']=str(bounded(lib/'qemu'))
 def run(cmd,**kw):return subprocess.run(cmd,env=env,check=True,**kw)
 qemu=bounded(TOOLS/'usr/bin/qemu-system-x86_64');qimg=bounded(TOOLS/'usr/bin/qemu-img')
 if not qemu.exists():raise SystemExit('Run python3 scripts/build-tools.py first. No global installation is attempted.')
 firmware=bounded(TOOLS/'usr/share/seabios/bios-256k.bin')
 common=[str(qemu),'-machine','pc,accel='+args.accelerator+',smm=off','-cpu',args.cpu_profile,'-smp',str(args.vcpus),'-m','4096','-bios',str(firmware),'-L',str(bounded(TOOLS/'usr/share/qemu')),'-no-user-config','-nodefaults','-display','none','-monitor','none','-no-reboot']
 if args.probe:
  try:run(common+['-serial','stdio','-net','none'],timeout=10)
  except subprocess.TimeoutExpired:print('QEMU TCG process remained running for 10s; no guest OS verified.')
  return
 # HTTPS checksum manifest pins exact builder bytes. Debian signatures are not verified here;
 # HTTPS origin authentication plus SHA512 detects transfer/cache corruption, not a compromised origin.
 lock=json.loads((ROOT/'build/builder-image.lock.json').read_text())
 name=lock['filename'];expected=lock['sha512']
 if Path(name).name!=name or not re.fullmatch(r'[0-9a-f]{128}',expected):raise SystemExit('Invalid builder image lock')
 sums=BASE_WORK/'pinned-SHA512SUMS'
 legacy=BASE_WORK/lock.get('legacy_cache_name',name)
 cloud=legacy if legacy.is_file() else BASE_WORK/name
 def download(url,path):
  output_file(path)
  if not path.exists():
   with tempfile.TemporaryDirectory(dir=path.parent,prefix='.download-') as directory:
    partial=Path(directory)/path.name
    run(['curl','-q','--fail','--location','--proto','=https','--proto-redir','=https','--retry','2','--connect-timeout','20','--max-time','600','--output',str(partial),url])
    partial.replace(path)
 download(lock['manifest_url'],sums)
 if hashlib.sha256(sums.read_bytes()).hexdigest()!=lock['manifest_sha256']:raise SystemExit('Pinned manifest SHA256 mismatch')
 manifest_digest=next((line.split()[0] for line in sums.read_text().splitlines() if line.split()[-1]==name),None)
 if manifest_digest!=expected:raise SystemExit('Pinned builder digest differs from official dated manifest')
 download(lock['url'],cloud)
 h=hashlib.sha512()
 with cloud.open('rb') as f:
  for block in iter(lambda:f.read(2**20),b''):h.update(block)
 if h.hexdigest()!=expected:raise SystemExit('Builder SHA512 mismatch; cached input left untouched for investigation.')
 output_file(OUT/'input-provenance.json').write_text(json.dumps({'url':lock['url'],'sha512':expected,'verification':'official HTTPS SHA512SUMS; detached signature not verified','tools_lock':'build/tools-lock.json'},indent=2)+'\n')
 if args.prepare:return
 # Expose only the configured HTTP proxy through QEMU's host-loopback alias.
 # Remote sidecar names are not necessarily resolvable/reachable in the guest.
 # Parse/start before a fresh disk is created; no direct-egress fallback.
 proxy_helper=bounded(ROOT/'scripts/guest-proxy.py')
 if proxy_helper.is_symlink():raise SystemExit('Proxy helper symlink refused')
 proxy_bytes=proxy_helper.read_bytes();proxy_helper_hash=hashlib.sha256(proxy_bytes).hexdigest()
 proxy_namespace={'__file__':str(proxy_helper),'__name__':'windows12_guest_proxy'}
 exec(compile(proxy_bytes,str(proxy_helper),'exec'),proxy_namespace)
 proxy_transport=proxy_namespace['GuestProxy'](env.get('HTTPS_PROXY',env.get('https_proxy','')))
 atexit.register(proxy_transport.close)
 proxy_transport.__enter__()
 proxy_guest=proxy_transport.guest_url
 # Resume uses the immutable archive already verified above. Validate fresh
 # source before creating a disk, so rejected source cannot strand a new VM.
 if not args.resume:
  with tempfile.TemporaryDirectory(dir=WORK,prefix='.source-') as directory:
   archive=Path(directory)/checks.name
   with tarfile.open(archive,'x') as tf:
    for name in ['image','tests','scripts','build']:
     subtree=bounded(ROOT/name)
     if subtree.is_symlink():raise SystemExit('Source symlink requires review: '+str(subtree))
     for p in sorted(subtree.rglob('*')):
      if p.is_symlink():raise SystemExit('Source symlink requires review: '+str(p))
      if p.is_file():
       output_file(p)
       if tf.offset+p.stat().st_size>MAX_SOURCE_SIZE:raise SystemExit('Source archive exceeds size bound')
       tf.add(p,arcname=p.relative_to(ROOT),recursive=False)
   if archive.stat().st_size>MAX_SOURCE_SIZE:raise SystemExit('Source archive exceeds size bound')
   source_hash=hashlib.sha256(archive.read_bytes()).hexdigest()
   archive.replace(checks)
  source_lock.write_text(source_hash+'\n')
  run([str(qimg),'create','-f','qcow2','-F','qcow2','-b',str(cloud),str(disk),'24G'])
 with tarfile.open(checks) as tf:guest=tf.extractfile('build/guest-build.sh').read().decode()
 guest=secure_guest_export(guest)
 package_inputs=None;package_stage_nonce=None;stage_inputs_hash=None
 catalog_refresh_hash=None;catalog_refresh_nonce=None
 planning_hash=None;planning_nonce=None
 inspection_hash=None;inspection_nonce=None
 recovery_hashes={};recovery_nonce=None;recovery_files=[]
 if args.inspect_resume:
  helper=bounded(ROOT/'build/inspect-builder.py')
  if helper.is_symlink():raise SystemExit('Inspection helper symlink refused')
  inspection_bytes=helper.read_bytes();inspection=inspection_bytes.decode('utf-8');inspection_hash=hashlib.sha256(inspection_bytes).hexdigest();inspection_nonce=secrets.token_hex(16)
  boundary='\nmkdir -p /root/windows12-checks\n'
  if guest.count(boundary)!=1 or 'WINDOWS12_INSPECTION_PY' in inspection:raise SystemExit('Frozen guest prefix/inspection delimiter requires review')
  # Keep the frozen shell's host-refusal guard, tee, bounded export and shutdown.
  # No packaging, apt or live-build recipe stage is executed in inspection mode.
  guest=guest.split(boundary,1)[0]+"\npython3 - --nonce "+inspection_nonce+(' --package-stage' if args.package_stage else '')+" <<'WINDOWS12_INSPECTION_PY'\n"+inspection+"\nWINDOWS12_INSPECTION_PY\n"


 if args.plan_package_downloads:
  helper=bounded(ROOT/'build/export-package-plan.py')
  if helper.is_symlink():raise SystemExit('Planning helper symlink refused')
  planning_bytes=helper.read_bytes();planning=planning_bytes.decode('utf-8')
  if not planning_bytes.endswith(b'\n') or planning_bytes.endswith(b'\n\n') or b'\r' in planning_bytes:raise SystemExit('Planning helper requires canonical LF source')
  planning_hash=hashlib.sha256(planning_bytes).hexdigest();planning_nonce=secrets.token_hex(16)
  boundary='\nmkdir -p /root/windows12-checks\n'
  if guest.count(boundary)!=1 or 'WINDOWS12_PACKAGE_PLAN_PY' in planning:raise SystemExit('Frozen planning prefix/delimiter requires review')
  guest=guest.split(boundary,1)[0]+"\npython3 - --nonce "+planning_nonce+" <<'WINDOWS12_PACKAGE_PLAN_PY'\n"+planning+"\nWINDOWS12_PACKAGE_PLAN_PY\n"


 if args.refresh_package_catalogs:
  helper=bounded(ROOT/'build/refresh-package-catalogs.py')
  if helper.is_symlink():raise SystemExit('Catalog refresh helper symlink refused')
  refresh_bytes=helper.read_bytes();refresh=refresh_bytes.decode('utf-8')
  if not refresh_bytes.endswith(b'\n') or refresh_bytes.endswith(b'\n\n') or b'\r' in refresh_bytes:raise SystemExit('Catalog refresh helper requires canonical LF source')
  catalog_refresh_hash=hashlib.sha256(refresh_bytes).hexdigest();catalog_refresh_nonce=secrets.token_hex(16)
  boundary='\nmkdir -p /root/windows12-checks\n'
  if guest.count(boundary)!=1 or 'WINDOWS12_CATALOG_REFRESH_PY' in refresh:raise SystemExit('Frozen catalog refresh prefix/delimiter requires review')
  guest=guest.split(boundary,1)[0]+"\ncd /root/windows12-build\npython3 - --nonce "+catalog_refresh_nonce+" <<'WINDOWS12_CATALOG_REFRESH_PY'\n"+refresh+"\nWINDOWS12_CATALOG_REFRESH_PY\n"


 if args.continue_package_stage:
  preparation=bounded(ROOT/'scripts/package-stage-inputs.py')
  if preparation.is_symlink():raise SystemExit('Package input preparation alias refused')
  preparation_bytes=preparation.read_bytes();stage_inputs_hash=hashlib.sha256(preparation_bytes).hexdigest()
  namespace={'__file__':str(preparation),'__name__':'windows12_package_stage_inputs'}
  exec(compile(preparation_bytes,str(preparation),'exec'),namespace)
  manifest_path=bounded(args.continue_package_stage if args.continue_package_stage.is_absolute() else ROOT/args.continue_package_stage)
  package_inputs=namespace['prepare'](ROOT,manifest_path)
  atexit.register(package_inputs.close)
  package_stage_nonce=secrets.token_hex(16)
  destinations=[('inspect-builder.py','/root/windows12-inspection.py'),('recover-builder.py','/root/windows12-recover.py'),
                ('import-package-cache.py','/root/windows12-import.py'),('run-package-stage.py','/root/windows12-package-stage.py')]
  for filename,destination in destinations:
   helper=bounded(ROOT/'build'/filename)
   if helper.is_symlink():raise SystemExit('Package-stage helper alias refused')
   data=helper.read_bytes();text=data.decode('utf-8')
   if not data.endswith(b'\n') or data.endswith(b'\n\n') or b'\r' in data:raise SystemExit('Package-stage helper requires canonical LF source')
   recovery_hashes[filename]=hashlib.sha256(data).hexdigest();recovery_files.append((destination,text))
  boundary='\nlb build\n'
  if guest.count(boundary)!=1:raise SystemExit('Frozen package-stage boundary requires review')
  command=['python3','-B','/root/windows12-package-stage.py','--nonce',package_stage_nonce,
           '--plan-nonce',package_inputs.plan_nonce,'--manifest-sha256',package_inputs.manifest_sha256,
           '--inspection-sha256',recovery_hashes['inspect-builder.py'],'--recovery-sha256',recovery_hashes['recover-builder.py'],
           '--importer-sha256',recovery_hashes['import-package-cache.py']]
  safety_boundary='\nmkdir -p /root/windows12-checks\n'
  if guest.count(safety_boundary)!=1:raise SystemExit('Frozen safety/export prefix requires review')
  guest=guest.split(safety_boundary,1)[0]+'\ncd /root/windows12-build\n'+shlex.join(command)+'\n'

 if args.continue_after_bootstrap:
  recovery_nonce=secrets.token_hex(16)
  for filename,destination in [('inspect-builder.py','/root/windows12-inspection.py'),('recover-builder.py','/root/windows12-recover.py')]:
   helper=bounded(ROOT/'build'/filename)
   if helper.is_symlink():raise SystemExit('Recovery helper symlink refused')
   data=helper.read_bytes();text=data.decode('utf-8')
   if not data.endswith(b'\n') or data.endswith(b'\n\n') or b'\r' in data or text.splitlines()!=text[:-1].split('\n'):raise SystemExit('Recovery helper requires canonical single-terminal-LF source')
   recovery_hashes[filename]=hashlib.sha256(data).hexdigest();recovery_files.append((destination,text))
  boundary='\nlb build\n'
  if guest.count(boundary)!=1:raise SystemExit('Frozen build stage boundary requires review')
  guest=guest.replace(boundary,'\npython3 /root/windows12-recover.py --nonce '+recovery_nonce+' --inspection-sha256 '+recovery_hashes['inspect-builder.py']+(' --refresh-target-indexes' if args.refresh_target_indexes else '')+'\nexport_results 0 checkpoint\nlb chroot\nlb installer\nlb binary\nlb source\n')
 guest_recipe_hash=hashlib.sha256(guest.encode()).hexdigest()
 user_data='#cloud-config\nwrite_files:\n  - path: /run/windows12-build-vm\n    content: "contained full VM build\\n"\n  - path: /root/build.sh\n    permissions: "0700"\n    content: |\n'+''.join('      '+line+'\n' for line in guest.splitlines())
 for destination,text in recovery_files:
  user_data+='  - path: '+destination+'\n    permissions: "0700"\n    content: |\n'+''.join('      '+line+'\n' for line in text.splitlines())
 if proxy_guest:
  user_data+='  - path: /etc/apt/apt.conf.d/80windows12-build-proxy\n    content: |\n      Acquire::http::Proxy "'+proxy_guest+'";\n      Acquire::https::Proxy "'+proxy_guest+'";\n'
 cert_source=env.get('CODEX_PROXY_CERT')
 if proxy_guest and cert_source:
  cert=Path(cert_source).read_text()
  output_file(WORK/'build-proxy.crt').write_text(cert)
  user_data+='  - path: /usr/local/share/ca-certificates/windows12-build-proxy.crt\n    permissions: "0644"\n    content: |\n'+''.join('      '+line+'\n' for line in cert.splitlines())
 export_token=secrets.token_hex(32)
 seed_prefix='/'+secrets.token_urlsafe(16)+'/'
 expected_authorization='Bearer '+export_token
 runner=['env','WINDOWS12_MEDIA='+('graphical' if args.graphical_only else 'compact' if args.compact else 'dual'),'WINDOWS12_BUILD_SOURCE_SHA256='+source_hash,'WINDOWS12_BUILD_EXPORT_TOKEN='+export_token]
 if proxy_guest:runner+=['http_proxy='+proxy_guest,'https_proxy='+proxy_guest,'HTTP_PROXY='+proxy_guest,'HTTPS_PROXY='+proxy_guest,'no_proxy=10.0.2.2,127.0.0.1,localhost','NO_PROXY=10.0.2.2,127.0.0.1,localhost']
 user_data+='runcmd:\n  - [ update-ca-certificates ]\n  - '+json.dumps(runner+['bash','/root/build.sh'])+'\n'
 seed={
  seed_prefix+'meta-data':('instance-id: windows12-builder-'+str(time.time_ns())+'\nlocal-hostname: windows12-builder\n').encode(),
  seed_prefix+'user-data':user_data.encode(), seed_prefix+'vendor-data':b'',
  seed_prefix+'network-config':b'version: 2\nethernets:\n  build:\n    match:\n      name: "en*"\n    dhcp4: true\n    dhcp6: false\n',
 }
 upload_lock=threading.Lock()
 uploaded_package=None
 class Handler(http.server.BaseHTTPRequestHandler):
  def do_PUT(self):
   nonlocal uploaded_package
   headers=self.headers.get_all('Authorization',[])
   if len(headers)!=1 or not headers[0].isascii() or not secrets.compare_digest(headers[0],expected_authorization):
    self.send_error(403);return
   name=self.path.removeprefix('/output/')
   package=bool(re.fullmatch(r'windows12-desktop_[A-Za-z0-9.+~_-]{1,96}_all\.deb',name))
   limit=64*MIB if package else EXPORT_LIMITS.get(name)
   if not self.path.startswith('/output/') or limit is None:self.send_error(403);return
   lengths=self.headers.get_all('Content-Length',[])
   if len(lengths)!=1 or not re.fullmatch(r'[0-9]{1,12}',lengths[0]) or self.headers.get('Transfer-Encoding') is not None:
    self.send_error(411);return
   length=int(lengths[0])
   if not upload_lock.acquire(blocking=False):self.send_error(409);return
   try:
    if package and uploaded_package not in (None,name):self.send_error(403);return
    if length>limit or shutil.disk_usage(OUT).free<length+256*MIB:self.send_error(413);return
    if length>=MIB:
     try:RUNS['require_space'](ROOT,env,length)
     except (OSError,ValueError,subprocess.TimeoutExpired) as error:
      print('Export storage check failed:',error,flush=True)
      self.send_error(507);return
    save_export(OUT/name,self.rfile,length)
    if package:uploaded_package=name
   except SystemExit:self.send_error(403);return
   except (OSError,EOFError):self.send_error(400);return
   finally:upload_lock.release()
   self.send_response(201);self.send_header('Content-Length','0');self.end_headers()
  def do_GET(self):
   if self.path=='/checks.tar':
    payload=checks
    self.send_response(200);self.send_header('Content-Length',str(payload.stat().st_size));self.end_headers()
    with payload.open('rb') as f:shutil.copyfileobj(f,self.wfile)
   elif package_inputs is not None and self.path=='/package-plan.json':
    data=package_inputs.raw_manifest;self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
   elif package_inputs is not None and re.fullmatch(r'/package-cache/[0-9a-f]{64}\.deb',self.path):
    try:opened=package_inputs.open_payload(self.path.split('/')[-1][:-4])
    except (OSError,ValueError):self.send_error(409);return
    if opened is None:self.send_error(404);return
    source,length=opened
    with source:
     self.send_response(200);self.send_header('Content-Length',str(length));self.end_headers()
     remaining=length
     while remaining:
      block=source.read(min(1024*1024,remaining))
      if not block:raise OSError('Verified package stream truncated')
      self.wfile.write(block);remaining-=len(block)
   elif self.path in seed:
    data=seed[self.path];self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
   else:self.send_error(404)
  def log_message(self,format,*arguments):
   path=getattr(self,'path','')
   if path in seed:route='/seed/'+path[len(seed_prefix):]
   elif path in ('/checks.tar','/package-plan.json'):route=path
   elif path.startswith('/package-cache/'):route='/package-cache/'
   elif path.startswith('/output/') and (path.removeprefix('/output/') in EXPORT_LIMITS or re.fullmatch(r'/output/windows12-desktop_[A-Za-z0-9.+~_-]{1,96}_all\.deb',path)):route=path
   else:route='unrecognized'
   with output_file(OUT/'http-requests.log').open('a') as log:log.write(json.dumps({'time':time.time(),'method':self.command,'route':route,'status':str(arguments[1]) if len(arguments)>1 else ''})+'\n')
 old_status=OUT/'build.exit'
 if old_status.exists():old_status.rename(OUT/f'build.exit.previous-{time.time_ns()}')
 server=BuilderHTTPServer(EXPORT_ADDRESS,Handler)
 threading.Thread(target=server.serve_forever,daemon=True).start()
 qmp=BASE_WORK/'qmp'
 for extension in ['.in','.out']:
  fifo=Path(str(qmp)+extension)
  if fifo.is_symlink() or (fifo.exists() and not stat.S_ISFIFO(fifo.stat().st_mode)):raise SystemExit('Unexpected QMP path; reconcile before launch')
  if fifo.exists():fifo.unlink()
  os.mkfifo(fifo,0o600)
 try:
  with tempfile.TemporaryFile(dir=WORK) as smbios:
   smbios.write(seed_smbios('ds=nocloud-net;s=http://10.0.2.2:8765'+seed_prefix))
   smbios.flush()
   descriptor=smbios.fileno()
   cmd=common+['-qmp','pipe:'+str(qmp),'-serial','stdio','-drive',f'file={disk},if=virtio,format=qcow2,discard=unmap','-netdev','user,id=net0','-device','virtio-net-pci,netdev=net0,romfile=','-smbios','file=/proc/self/fd/'+str(descriptor)]
   output_file(OUT/'run.json').write_text(json.dumps({'command':cmd,'disk':str(disk),'output':str(OUT),'fresh_run':args.fresh_run,'compact':args.compact,'graphical_only':args.graphical_only,'run_work':str(WORK),'accelerator':args.accelerator,'cpu_profile':args.cpu_profile,'active_run_nonce':active_record['nonce'] if active_record else None,'resume':args.resume,'package_stage_only':bool(args.continue_package_stage),'package_stage_nonce':package_stage_nonce,'package_stage_inputs':package_inputs.provenance if package_inputs is not None else None,'stage_inputs_helper_sha256':stage_inputs_hash,'package_planning':args.plan_package_downloads,'catalog_refresh':args.refresh_package_catalogs,'catalog_refresh_helper_sha256':catalog_refresh_hash,'catalog_refresh_nonce':catalog_refresh_nonce,'planning_helper_sha256':planning_hash,'planning_nonce':planning_nonce,'inspection':args.inspect_resume,'package_stage_inspection':args.package_stage,'inspection_helper_sha256':inspection_hash,'inspection_nonce':inspection_nonce,'continue_after_bootstrap':args.continue_after_bootstrap,'refresh_target_indexes':args.refresh_target_indexes,'recovery_nonce':recovery_nonce,'recovery_helper_sha256':recovery_hashes,'guest_recipe_sha256':guest_recipe_hash,'source_sha256':source_hash,'artifact_authorization':'per-run bearer from private NoCloud seed','proxy_guest':proxy_guest,'proxy_transport':proxy_transport.provenance,'proxy_helper_sha256':proxy_helper_hash,'host_wrapper_sha256':HOST_WRAPPER_SHA256},indent=2)+'\n')
   with private_serial_log(OUT/'serial.log') as log:
    run(cmd,stdout=log,stderr=subprocess.STDOUT,pass_fds=(descriptor,))
 finally:
  server.shutdown()
  server.server_close()
  proxy_transport.close()
  if package_inputs is not None:package_inputs.close()
 status=OUT/'build.exit'
 if not status.exists() or status.read_text().strip()!='0':raise SystemExit('Build/task incomplete or failed; inspect '+str(OUT/'serial.log')+' and guest-build.log')
 if args.continue_package_stage:
  report=output_file(OUT/'package-stage-result.json')
  if not report.is_file() or not 0<report.stat().st_size<=2*1024**2:raise SystemExit('Missing/oversized package-stage result')
  stage=json.loads(report.read_text())
  if (not isinstance(stage,dict) or stage.get('schema')!=1 or stage.get('nonce')!=package_stage_nonce
      or stage.get('plan_nonce')!=package_inputs.plan_nonce or stage.get('manifest_sha256')!=package_inputs.manifest_sha256
      or stage.get('chroot_completed') is not True or stage.get('iso_verified') is not False):raise SystemExit('Package-stage proof schema/freshness mismatch')
  installed=output_file(OUT/'package-stage.packages')
  if not installed.is_file() or not 0<installed.stat().st_size<=2*1024**2 or hashlib.sha256(installed.read_bytes()).hexdigest()!=stage['installed_manifest']['sha256']:raise SystemExit('Installed package manifest proof mismatch')
  print('Public package/chroot stage completed:',OUT,'; ISO/boot/install/GUI remain unverified.')
  return
 if args.refresh_package_catalogs:
  report=output_file(OUT/'package-catalog-refresh.json')
  if not report.is_file() or not 0<report.stat().st_size<=16*1024**2:raise SystemExit('Missing/oversized catalog refresh report')
  refresh_result=json.loads(report.read_text())
  if not isinstance(refresh_result,dict) or refresh_result.get('schema')!=1 or refresh_result.get('nonce')!=catalog_refresh_nonce or refresh_result.get('refresh_completed') is not True:raise SystemExit('Catalog refresh report schema/freshness mismatch')
  print('Catalog metadata refresh exported to',OUT,'; independent signature audit and install remain required.')
  return
 if args.plan_package_downloads:
  report=output_file(OUT/'package-download-plan.json')
  if not report.is_file() or not 0<report.stat().st_size<=2*1024**2:raise SystemExit('Missing/oversized package plan')
  plan=json.loads(report.read_text())
  if not isinstance(plan,dict) or plan.get('schema')!=1 or plan.get('planning_only') is not True or plan.get('nonce')!=planning_nonce or not isinstance(plan.get('packages'),list):raise SystemExit('Package plan schema/freshness mismatch')
  print('Package download plan exported to',OUT,'; no download/install/build success certified.')
  return
 if args.inspect_resume:
  report=output_file(OUT/'builder-inspection.json')
  if not report.is_file() or report.stat().st_size==0 or report.stat().st_size>256*1024:raise SystemExit('Missing/oversized inspection report')
  inventory=json.loads(report.read_text())
  if not isinstance(inventory,dict) or inventory.get('schema')!=1 or inventory.get('inspection_only') is not True or inventory.get('inspection_complete') is not True or inventory.get('inspection_nonce')!=inspection_nonce or inventory.get('cleanup_performed') is not False or inventory.get('resume_verified') is not False:raise SystemExit('Inspection report schema/freshness mismatch')
  print('Builder inspection exported to',OUT,'; no build/ISO success certified.')
  return
 if args.continue_after_bootstrap:
  report=output_file(OUT/'builder-recovery.json')
  if not report.is_file() or report.stat().st_size>256*1024:raise SystemExit('Missing/oversized recovery report')
  recovery=json.loads(report.read_text())
  if not isinstance(recovery,dict) or recovery.get('schema')!=1 or recovery.get('recovery_nonce')!=recovery_nonce or recovery.get('recovery_performed') is not True:raise SystemExit('Recovery report schema/freshness mismatch')
  if args.refresh_target_indexes and (recovery.get('refresh_target_indexes') is not True or recovery.get('target_index_quarantine_performed') is not True):raise SystemExit('Target index refresh proof missing')
 iso=OUT/'windows12-amd64-preview.iso'
 if not iso.is_file() or iso.stat().st_size==0:raise SystemExit('Guest reported success without nonempty ISO; refusing success.')
 expected_iso=(OUT/'SHA256SUMS').read_text().split()[0]
 actual_iso=hashlib.sha256()
 with iso.open('rb') as source:
  for block in iter(lambda:source.read(2**20),b''):actual_iso.update(block)
 if actual_iso.hexdigest()!=expected_iso:raise SystemExit('Exported ISO SHA256 mismatch')
 print('Built',iso,'; boot/install validation remains required.')
if __name__=='__main__':main()
