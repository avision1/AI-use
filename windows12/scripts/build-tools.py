#!/usr/bin/env python3
"""Extract signature-verified VM, ISO or UEFI firmware tools locally; never install packages.
Supports amd64 Ubuntu 24.04, Noble-based Mint 22.3 and Debian 13 hosts, without apt state.
"""
from pathlib import Path
import hashlib, lzma, os, re, subprocess, json, sys, shutil
from concurrent.futures import ThreadPoolExecutor
import tarfile, io, argparse, fcntl, errno, stat, tempfile
ROOT=Path(__file__).resolve().parents[1]
def bounded(path):
 if not path.resolve().is_relative_to(ROOT):raise SystemExit('Path escapes project: '+str(path))
 return path
WORK=bounded(ROOT/'.work/builder')
TOOLS=WORK/'tools'
ENV=os.environ.copy()
WRITABLE_ENV={'HOME':WORK/'home','TMPDIR':WORK/'tmp','XDG_CACHE_HOME':WORK/'cache','GNUPGHOME':WORK/'gnupg','XDG_CONFIG_HOME':WORK/'config','XDG_DATA_HOME':WORK/'data','XDG_STATE_HOME':WORK/'state'}
def run(args,**kw):return subprocess.run(args,check=True,env=ENV,**kw)
def get(url,path):
 bounded(path)
 if path.is_symlink() or (path.exists() and not path.is_file()):raise SystemExit('Download cache must be a regular file')
 if path.exists():return
 with tempfile.TemporaryDirectory(dir=path.parent,prefix='.download-') as temporary:
  partial=Path(temporary)/path.name
  run(['curl','-q','--fail','--location','--proto','=https','--proto-redir','=https','--retry','2','--max-time','180','--output',str(partial),url])
  partial.replace(path)

def verified_release(verifier,keyring,release):
 # The clearsigned envelope can contain bytes outside the signed records.
 # Consume only the plaintext emitted by a successful verification.
 if Path(verifier).name=='gpgv':
  command=[verifier,'--homedir',str(WORK/'gnupg'),'--keyring',str(keyring),'--output','-',str(release)]
  return run(command,stdout=subprocess.PIPE).stdout.decode('utf-8')
 with tempfile.TemporaryDirectory(dir=WORK,prefix='.verified-release-') as temporary:
  cleartext=Path(temporary)/'Release'
  run([verifier,'--keyring',str(keyring),'--output',str(cleartext),'--cleartext',str(release)])
  return cleartext.read_text(encoding='utf-8')

def verify_index(index,release,suite):
 table=re.search(r'^SHA256:\n((?:[ \t][^\n]+\n)+)',release,re.M)
 matches=re.findall(r'^[ \t]+([0-9a-f]{64})[ \t]+(\d+)[ \t]+main/binary-amd64/Packages\.xz$',table[1],re.M) if table else []
 if len(matches)==1:
  digest,size=matches[0]
  with index.open('rb') as payload:
   if os.fstat(payload.fileno()).st_size==int(size) and hashlib.file_digest(payload,'sha256').hexdigest()==digest:
    return
 raise SystemExit('Signed Packages size/SHA256 mismatch: '+suite)
INDEX_FIELDS=frozenset(('Package','Version','Filename','SHA256','Pre-Depends','Depends','Provides'))
def index_records(index):
 # Only retain fields consumed by resolution, verification and the lock file.
 record={}
 with lzma.open(index,'rt',encoding='utf-8') as lines:
  for line in lines:
   if line=='\n':
    if 'Package' in record:yield record
    record={}
   elif not line.startswith(' '):
    key,separator,value=line.partition(': ')
    if separator and key in INDEX_FIELDS:record[key]=value.rstrip('\n')
 if 'Package' in record:yield record

def main():
 global TOOLS
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--profile',choices=['vm','iso','firmware'],default='vm',help='vm: QEMU; iso: separate read-only ISO inspection tools; firmware: separate OVMF firmware files')
 arguments=parser.parse_args()
 profiles={'vm':('tools','tools-lock.json',['qemu-system-x86','qemu-utils','seabios']),
           'iso':('iso-tools','iso-tools-lock.json',['xorriso','squashfs-tools']),
           'firmware':('firmware-tools','firmware-tools-lock.json',['ovmf'])}
 tool_directory,lock_filename,seeds=profiles[arguments.profile]
 TOOLS=WORK/tool_directory
 if TOOLS.is_symlink() or not TOOLS.resolve().is_relative_to(ROOT):raise SystemExit('Tool destination escapes project or aliases another toolset')
 for path in [WORK,TOOLS,WORK/'debs',ROOT/'build',*WRITABLE_ENV.values()]:bounded(path)
 for key,value in WRITABLE_ENV.items():value.mkdir(parents=True,exist_ok=True);ENV[key]=str(value)
 if arguments.profile=='vm':
  lock=WORK/'runner.lock'
  if lock.is_symlink():raise SystemExit('Runner lock symlink refused')
  runner_lock=lock.open('a')
  try:fcntl.flock(runner_lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise SystemExit('A build runner is active; never overwrite its mapped QEMU tools')
  qmp=WORK/'qmp.in'
  if qmp.is_symlink() or (qmp.exists() and not stat.S_ISFIFO(qmp.stat().st_mode)):raise SystemExit('Unexpected QMP control; reconcile before replacing VM tools')
  if qmp.exists():
   try:listener=os.open(qmp,os.O_WRONLY|os.O_NONBLOCK)
   except OSError as error:
    if error.errno!=errno.ENXIO:raise SystemExit('Cannot reconcile QMP listener')
   else:
    os.close(listener);raise SystemExit('A VM has live QMP controls; never overwrite its mapped QEMU tools')

 host=dict(line.split('=',1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
 identity=(host.get('ID','').strip(chr(34)),host.get('VERSION_ID','').strip(chr(34)))
 mint_noble=False
 if identity==('linuxmint','22.3'):
  upstream=Path('/etc/upstream-release/lsb-release')
  base=dict(line.split('=',1) for line in upstream.read_text().splitlines() if '=' in line) if upstream.is_file() else {}
  mint_noble=(host.get('UBUNTU_CODENAME','').strip(chr(34))=='noble' and base.get('DISTRIB_ID')=='Ubuntu' and base.get('DISTRIB_RELEASE')=='24.04' and base.get('DISTRIB_CODENAME')=='noble')
 if identity==('ubuntu','24.04') or mint_noble:
  repositories=[('noble','https://archive.ubuntu.com/ubuntu'),('noble-updates','https://archive.ubuntu.com/ubuntu'),('noble-security','https://security.ubuntu.com/ubuntu')]
  keyring=Path('/usr/share/keyrings/ubuntu-archive-keyring.gpg')
 elif identity==('debian','13'):
  repositories=[('trixie','https://deb.debian.org/debian'),('trixie-updates','https://deb.debian.org/debian'),('trixie-security','https://security.debian.org/debian-security')]
  keyring=Path('/usr/share/keyrings/debian-archive-keyring.gpg')
 else:sys.exit('Bootstrap requires amd64 Ubuntu 24.04, verified Noble-based Mint 22.3 or Debian 13; no host changes attempted.')
 if os.uname().machine!='x86_64':sys.exit('Local bootstrap requires x86_64; provide a host-compatible QEMU instead.')
 if not keyring.is_file():sys.exit('Host archive keyring missing; refusing unauthenticated tools.')
 verifier=shutil.which('gpgv') or shutil.which('sqv')
 if not verifier:sys.exit('Host needs an existing gpgv or sqv signature verifier; no host installation attempted.')
 packages={}
 for suite,base in repositories:
  rel=WORK/f'{identity[0]}-{suite}-InRelease';get(f'{base}/dists/{suite}/InRelease',rel)
  authenticated=verified_release(verifier,keyring,rel)
  ix=WORK/f'{identity[0]}-{suite}-Packages.xz';get(f'{base}/dists/{suite}/main/binary-amd64/Packages.xz',ix)
  verify_index(ix,authenticated,suite)
  for f in index_records(ix):
   f['base']=base;packages.setdefault(f['Package'],[]).append(f)
 actual_names=set(packages)
 for candidates in list(packages.values()):
  for candidate in candidates:
   for provided in candidate.get('Provides','').split(','):
    alias=provided.strip().split(' ')[0]
    if alias and alias not in actual_names:
     provider=candidate.copy();declared=re.search(r'\(= ([^)]+)\)',provided)
     provider['_ProvidedVersion']=declared[1] if declared else None
     packages.setdefault(alias,[]).append(provider)
 todo=list(seeds);selected={};constraints=[]
 while todo:
  name=todo.pop()
  if name in selected:continue
  if name not in packages:sys.exit('Dependency unavailable in authenticated main index: '+name)
  candidates=packages[name]
  if name not in actual_names and len({f['Package'] for f in candidates})!=1:sys.exit('Ambiguous virtual dependency requires explicit selection: '+name)
  f=candidates[0]
  for candidate in candidates[1:]:
   if subprocess.run(['dpkg','--compare-versions',candidate['Version'],'gt',f['Version']],env=ENV).returncode==0:f=candidate
  selected[name]=f
  for dep in (f.get('Pre-Depends','')+','+f.get('Depends','')).split(','):
   choices=[re.split(r'[ (:\[]',s.strip())[0] for s in dep.split('|') if s.strip()]
   if choices:
    chosen=next((x for x in choices if x in packages),None)
    if not chosen:sys.exit('Unresolved dependency: '+dep)
    predicate=re.search(r'\((>=|<=|=|<<|>>) ([^)]+)\)',next(s for s in dep.split('|') if s.strip().split()[0].split(':')[0]==chosen))
    if predicate:
     constraints.append((chosen,predicate[1],predicate[2]))
     versions=packages[chosen]
     if not any(subprocess.run(['dpkg','--compare-versions',v['Version'] if chosen in actual_names else v['_ProvidedVersion'],predicate[1],predicate[2]],env=ENV).returncode==0 for v in versions if (v['Version'] if chosen in actual_names else v.get('_ProvidedVersion')) is not None):sys.exit('Unsatisfied version constraint: '+dep)
    todo.append(chosen)
 for name,operator,version in constraints:
  if subprocess.run(['dpkg','--compare-versions',selected[name]['Version'] if name in actual_names else selected[name]['_ProvidedVersion'],operator,version],env=ENV).returncode!=0:sys.exit('Selected dependency version conflicts: '+name+' '+operator+' '+version)
 del packages,actual_names,constraints
 TOOLS.mkdir(parents=True,exist_ok=True)
 bounded(WORK/'debs').mkdir(exist_ok=True)
 def download(item):
  name,f=item;deb=WORK/'debs'/Path(f['Filename']).name;get(f['base']+'/'+f['Filename'],deb)
  with deb.open('rb') as stream:
   if hashlib.file_digest(stream,'sha256').hexdigest()!=f['SHA256']:raise RuntimeError('Package SHA256 mismatch: '+name)
  return deb
 with ThreadPoolExecutor(max_workers=6) as pool:
  unique={f['Filename']:(name,f) for name,f in selected.items()}
  archives=list(pool.map(download,unique.values()))
 for deb in archives:
  payload=run(['dpkg-deb','--fsys-tarfile',str(deb)],stdout=subprocess.PIPE).stdout
  with tarfile.open(fileobj=io.BytesIO(payload)) as tf:
   members=[m for m in tf.getmembers() if not (m.issym() and Path(m.linkname).is_absolute())]
   tf.extractall(TOOLS,members=members,filter='data')
 lock_output=bounded(ROOT/'build'/lock_filename)
 if lock_output.is_symlink():raise SystemExit('Tool lock output symlink refused')
 lock_output.write_text(json.dumps({n:{k:v for k,v in f.items() if k in ['Package','Version','Filename','SHA256','base']} for n,f in selected.items()},indent=2)+'\n')
 print('Project-local '+arguments.profile+' tools extracted to',TOOLS)
if __name__=='__main__':main()
