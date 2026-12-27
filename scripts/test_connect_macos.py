"""Portable macOS Connect checks. These do not register a real launchd service."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from build_connect import SOURCE, client

sys.path[:0] = [str(SOURCE), str(SOURCE.parent/'bridge'), str(SOURCE.parent/'personal')]
import mac_launch
import macos_sessions
import native_sessions
from personal_access import unix_address


class MacConnect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = client()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.program = self.home/'.local/bin/workanywhere-connect'
        self.plist = self.home/'Library/LaunchAgents'/mac_launch.PLIST.name
        for override in (patch.object(mac_launch, 'PLIST', self.plist),
                         patch.object(Path, 'home', return_value=self.home)):
            override.start()
            self.addCleanup(override.stop)

    def test_piped_darwin_and_integrity(self):
        for name, output in [('uname','echo Darwin'), ('sha256sum','exit 9'), ('base64','exit 9')]:
            tool = self.home/name
            tool.write_text('#!/bin/sh\n'+output+'\n')
            tool.chmod(0o700)
        (self.home/'python3').symlink_to(sys.executable)
        env = dict(HOME=str(self.home), PATH=str(self.home)+':/bin:/usr/bin', LANG='en_US.UTF-8')
        def run(data):
            return subprocess.run(['bash','-s','--','--help'], input=data, env=env, timeout=12,
                                  capture_output=True)
        result = run(self.bundle)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'--autostart', result.stdout)
        modified = bytearray(self.bundle)
        pos = modified.index(b" <<'WA_PAYLOAD'\n") + len(b" <<'WA_PAYLOAD'\n")
        modified[pos] = ord('A')
        self.assertNotEqual(run(modified).returncode, 0)
        self.assertFalse(self.program.exists())

    def test_auto_bootstrap_python_selects_arch_verifies_sha256_and_reuses_runtime(self):
        # 1. Existing private runtime is reused without invoking curl or system python3.
        bin_dir = self.home/'fakebin'
        bin_dir.mkdir()
        for tool in ('mkdir', 'mktemp', 'rm', 'chmod', 'awk', 'tar', 'mv', 'shasum', 'sha256sum'):
            found = Path('/usr/bin')/tool
            if not found.exists():
                found = Path('/bin')/tool
            if found.exists():
                (bin_dir/tool).symlink_to(found)
        (bin_dir/'uname').write_text('#!/bin/sh\nif [ "$1" = "-m" ]; then echo arm64; else echo Darwin; fi\n')
        (bin_dir/'uname').chmod(0o700)
        # Simulate macOS built-in Python 3.9 (fails version check) across all candidate names
        for pyname in ('python3', 'python3.14', 'python3.13', 'python3.12', 'python3.11', 'python3.10'):
            (bin_dir/pyname).write_text('#!/bin/sh\nexit 1\n')
            (bin_dir/pyname).chmod(0o700)
        curl_log = self.home/'curl.log'
        (bin_dir/'curl').write_text(
            '#!/bin/sh\n'
            f'echo "$@" >> "{curl_log}"\n'
            'out=""\n'
            'while [ $# -gt 0 ]; do if [ "$1" = "-o" ]; then out="$2"; shift 2; else shift; fi; done\n'
            'printf "corrupted-payload" > "$out"\n'
        )
        (bin_dir/'curl').chmod(0o700)
        env = dict(HOME=str(self.home), PATH=str(bin_dir), LANG='en_US.UTF-8')
        # First: missing Python triggers download of aarch64-apple-darwin and aborts on SHA-256 mismatch.
        res = subprocess.run(['/bin/bash', '-s', '--', '--help'], input=self.bundle, env=env, timeout=15, capture_output=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('校验失败', res.stderr.decode('utf-8', 'replace'))
        logged = curl_log.read_text()
        self.assertIn('aarch64-apple-darwin-install_only_stripped.tar.gz', logged)
        self.assertFalse((self.home/'.local/share/workanywhere-connect/runtime').exists())
        # Second: x86_64 Mac selects x86_64-apple-darwin.
        curl_log.unlink()
        (bin_dir/'uname').write_text('#!/bin/sh\nif [ "$1" = "-m" ]; then echo x86_64; else echo Darwin; fi\n')
        res2 = subprocess.run(['/bin/bash', '-s', '--', '--help'], input=self.bundle, env=env, timeout=15, capture_output=True)
        self.assertNotEqual(res2.returncode, 0)
        self.assertIn('x86_64-apple-darwin-install_only_stripped.tar.gz', curl_log.read_text())
        # Third: symlinked runtime directory is rejected before downloading.
        curl_log.unlink()
        rt_parent = self.home/'.local/share/workanywhere-connect'
        rt_parent.mkdir(parents=True, exist_ok=True)
        (rt_parent/'runtime').symlink_to(self.home)
        res3 = subprocess.run(['/bin/bash', '-s', '--', '--help'], input=self.bundle, env=env, timeout=15, capture_output=True)
        self.assertNotEqual(res3.returncode, 0)
        self.assertIn('符号链接', res3.stderr.decode('utf-8', 'replace'))
        self.assertFalse(curl_log.exists())
        (rt_parent/'runtime').unlink()
        # Fourth: valid pre-existing private runtime is reused without invoking curl.
        (rt_parent/'runtime/bin').mkdir(parents=True)
        (rt_parent/'runtime/bin/python3').symlink_to(sys.executable)
        res4 = subprocess.run(['/bin/bash', '-s', '--', '--help'], input=self.bundle, env=env, timeout=15, capture_output=True)
        self.assertEqual(res4.returncode, 0, res4.stderr)
        self.assertIn(b'--autostart', res4.stdout)
        self.assertFalse(curl_log.exists())

    def test_agent_lifecycle(self):
        calls = []
        def control(*args):
            calls.append(args)
            return args != ('print', mac_launch.TARGET)
        with patch.object(mac_launch,'launchctl',side_effect=control), patch.dict(os.environ,SECRET='must-not-leak'):
            self.assertFalse(mac_launch.start(False,self.program))
            self.assertTrue(mac_launch.start(True,self.program))
            self.assertEqual(calls[-1], ('bootstrap',mac_launch.DOMAIN,str(self.plist)))
            self.assertTrue(mac_launch.owned())
            data = plistlib.loads(self.plist.read_bytes())
            self.assertEqual(data['EnvironmentVariables'].keys(), {'PATH'})
            self.assertEqual(data['KeepAlive'], {'SuccessfulExit':False})
            self.assertTrue(data['RunAtLoad'])
            self.assertEqual(self.plist.stat().st_mode & 0o077, 0)
        with patch.object(mac_launch,'launchctl',return_value=True) as ctl:
            self.assertTrue(mac_launch.start(False,self.program))
            ctl.assert_called_with('kickstart',mac_launch.TARGET)
            mac_launch.remove()
            ctl.assert_called_with('bootout',mac_launch.TARGET)
            self.assertFalse(self.plist.exists())

    def test_foreign_service_and_headless_fallback(self):
        with patch.object(mac_launch,'launchctl',return_value=False):
            self.assertFalse(mac_launch.start(True,self.program))
            self.plist.parent.mkdir(parents=True)
            self.plist.write_bytes(plistlib.dumps({'Label':'other'}))
            self.assertFalse(mac_launch.start(True,self.program))
            mac_launch.remove()
            self.assertTrue(self.plist.exists())

    def test_claude_session_guard(self):
        registry = self.home/'.claude/sessions'
        registry.mkdir(parents=True)
        with patch.object(macos_sessions,'processes', return_value={
                17:(1,'claude'),18:(os.getpid(),'claude')}) as p:
            with self.assertRaises(RuntimeError):
                macos_sessions.check_claude(self.home,'uncertain')
            for pid in (17,18,19):
                (registry/f'{pid}.json').write_text(json.dumps(dict(pid=pid,sessionId=str(pid),status='idle')))
            with self.assertRaises(RuntimeError):
                macos_sessions.check_claude(self.home,'17')
            for released in ['18','19']:
                macos_sessions.check_claude(self.home,released)
            p.side_effect = OSError()
            with self.assertRaises(RuntimeError):
                macos_sessions.check_claude(self.home,'17')

    def test_darwin_codex_lock_and_socket_limit(self):
        import fcntl
        locks = self.home/'.codex/thread-writer-locks'
        locks.mkdir(parents=True)
        with patch.object(sys,'platform','darwin'), patch.object(native_sessions,'HOME',self.home):
            with (locks/'one.lock').open('w') as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                self.assertTrue(native_sessions.codex_thread_open('one'))
                self.assertEqual(native_sessions.codex_terminal_writers(['one'],None),set())
            self.assertFalse(native_sessions.codex_thread_open('one'))
            with self.assertRaises(ValueError), unix_address(Path('/'+'a'*103)):
                self.fail()


if __name__ == '__main__':
    unittest.main()
