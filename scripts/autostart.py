"""로그인(부팅 후 FileVault 잠금 해제) 때 로컬 개발 서버를 자동으로 켜는 macOS LaunchAgent를 관리한다.

python3 scripts/autostart.py install    LaunchAgent 등록(다음 로그인부터, 등록 즉시 한 번 실행)
python3 scripts/autostart.py uninstall  LaunchAgent 해제(실행 중인 서버는 그대로 둔다)
python3 scripts/autostart.py run        launchd가 부르는 진입점: 사설망 주소를 기다린 뒤 dev.py start
"""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
LABEL = 'local.central-server'
PLIST = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
LOG = ROOT / '.artifacts/local-dev/autostart.log'


def log(message):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), message, flush=True)


def media_host():
    for line in (ROOT / '.env').read_text().splitlines():
        if line.startswith('MEDIA_HOST='):
            return line.split('=', 1)[1].strip()
    return ''


def wait_address(host, seconds=12 * 3600):
    """MediaMTX가 Tailscale 주소에 바인딩하므로 로그인 직후 Tailscale 앱이 주소를 받을 때까지 기다린다."""
    if not host or host.startswith('127.'):
        return
    for _ in range(seconds // 5):
        if host in subprocess.run(['ifconfig'], capture_output=True, text=True).stdout:
            log('사설망 주소 확인')
            return
        time.sleep(5)
    log('사설망 주소를 확인하지 못했지만 시작을 시도합니다.')


def run():
    host = media_host()
    wait_address(host)
    # Tailscale 주소가 늦게 잡히거나 잠깐 빠지면 MediaMTX 바인딩이 실패하므로 약 1시간 동안 다시 시도한다.
    for attempt in range(1, 31):
        log(f'dev.py start 시도 {attempt}')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/dev.py'), 'start'], cwd=ROOT)
        if result.returncode == 0:
            log('시작 완료')
            return
        time.sleep(60)
        wait_address(host)
    log('시작 실패. .artifacts/local-dev 로그를 확인하세요.')
    sys.exit(1)


def install():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    path = ':'.join([str(Path.home() / '.local/bin'), '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', '/usr/sbin', '/sbin'])
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps({
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(ROOT / 'scripts/autostart.py'), 'run'],
        'WorkingDirectory': str(ROOT),
        'RunAtLoad': True,
        # dev.py start는 서비스를 띄우고 끝나므로 재시작하지 않고, 띄운 자식 프로세스는 남겨 둔다.
        'AbandonProcessGroup': True,
        'EnvironmentVariables': {'PATH': path, 'LANG': 'ko_KR.UTF-8', 'PYTHONIOENCODING': 'utf-8'},
        'StandardOutPath': str(LOG),
        'StandardErrorPath': str(LOG),
    }))
    domain = f'gui/{os.getuid()}'
    subprocess.run(['launchctl', 'bootout', domain, str(PLIST)], stderr=subprocess.DEVNULL)
    subprocess.run(['launchctl', 'bootstrap', domain, str(PLIST)], check=True)
    print('등록:', PLIST)


def uninstall():
    if PLIST.exists():
        subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}', str(PLIST)], stderr=subprocess.DEVNULL)
        PLIST.unlink()
    print('해제:', PLIST)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['install', 'uninstall', 'run'])
    command = parser.parse_args().command
    {'install': install, 'uninstall': uninstall, 'run': run}[command]()
