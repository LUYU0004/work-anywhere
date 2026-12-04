"""Create an independent cloud checkout from this project's Git history."""
import base64
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
SSH=['ssh','-i',str(Path.home()/'.ssh/ideasearch_deploy'),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=15','root@47.250.220.160']
REMOTE=r'''
import base64,json,os,pathlib,pwd,subprocess,sys,tempfile
payload=json.load(sys.stdin);target=pathlib.Path('/opt/voice-ide')
assert target.parent.resolve()==pathlib.Path('/opt')
try:account=pwd.getpwnam('voiceide')
except KeyError:
 subprocess.run(['useradd','--system','--user-group','--home-dir','/nonexistent','--shell','/usr/sbin/nologin','voiceide'],check=True)
 account=pwd.getpwnam('voiceide')
if target.exists():
 current=subprocess.check_output(['runuser','-u','voiceide','--','git','-C',str(target),'rev-parse','HEAD'],text=True).strip()
 assert current==payload['revision'],'Existing cloud checkout has a different revision; use a reviewed update.'
 print(json.dumps({'status':'already_present','path':str(target),'revision':current}));sys.exit(0)
with tempfile.NamedTemporaryFile(suffix='.bundle') as bundle:
 bundle.write(base64.b64decode(payload['bundle']));bundle.flush()
 subprocess.run(['git','clone','--quiet',bundle.name,str(target)],check=True)
 subprocess.run(['git','-C',str(target),'remote','remove','origin'],check=True)
for directory,dirs,files in os.walk(target):
 os.chown(directory,account.pw_uid,account.pw_gid);os.chmod(directory,0o750)
 for name in files:
  p=pathlib.Path(directory)/name
  if not p.is_symlink():os.chown(p,account.pw_uid,account.pw_gid);os.chmod(p,0o640)
revision=subprocess.check_output(['runuser','-u','voiceide','--','git','-C',str(target),'rev-parse','HEAD'],text=True).strip()
assert revision==payload['revision']
for name in ('knowyou','ideasearch','nginx'):subprocess.run(['systemctl','is-active','--quiet',name],check=True)
print(json.dumps({'status':'created','path':str(target),'revision':revision,'service_started':False,'runtime_user':'voiceide'}))
'''
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        bundle=Path(folder)/'voice-ide.bundle'
        subprocess.run(['git','bundle','create',str(bundle),'--all'],cwd=ROOT,check=True)
        revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
        payload={'bundle':base64.b64encode(bundle.read_bytes()).decode(),'revision':revision}
        result=subprocess.run(SSH+['python3 -u -c '+shlex.quote(REMOTE)],input=json.dumps(payload).encode(),capture_output=True,timeout=100)
        print(result.stdout.decode(errors='replace'))
        if result.returncode:print(result.stderr.decode(errors='replace'))
        raise SystemExit(result.returncode)
