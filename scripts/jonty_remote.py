"""Run an installer/read-only inspection through the Work Anywhere cloud host."""
import subprocess,shlex,sys
sys.stdout.reconfigure(encoding='utf-8')
SSH=['ssh','-i',r'C:\Users\wanli\.ssh\ideasearch_deploy','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','root@47.250.220.160']
def remote(code,timeout=45):
    command=['ssh','-i','/root/.ssh/workanywhere_jonty_217','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','jghuang@100.81.183.30','/home/jghuang/anaconda3/bin/python3 -']
    return subprocess.run(SSH+[shlex.join(command)],input=code,text=True,encoding="utf-8",capture_output=True,timeout=timeout)
if __name__=='__main__':
    r=remote(sys.stdin.read());print(r.stdout);print(r.stderr);raise SystemExit(r.returncode)
