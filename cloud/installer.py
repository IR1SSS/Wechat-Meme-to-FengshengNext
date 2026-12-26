"""Cloud browser installation from the all-in-one zipapp."""
import hashlib, os, platform, shutil, socket, subprocess, sys, time, zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT=Path('/opt/wechat-cloud')
HOME=Path('/var/lib/wechat-cloud')
UNIT=Path('/etc/systemd/system/wechat-cloud.service')
USER='wxinbox'
def run(*args):
    subprocess.run(args,check=True)

def verify(src):
    size=src.stat().st_size
    if size!=209036698:
        sys.exit(f'{src}: expected 209036698 bytes, found {size}. Check the uploaded zipapp.')
    digest=hashlib.sha256()
    transport=hashlib.md5()
    with src.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):
            digest.update(chunk)
            transport.update(chunk)
    if digest.hexdigest()!=SHA or transport.hexdigest()!='7048c2f8a68e3bf5c932645ac42e530e':
        sys.exit(f'{src}: SHA-256 {digest.hexdigest()}, expected {SHA}. Check the browser version.')
    with zipfile.ZipFile(src) as z:
        if 'chrome-linux64/chrome' not in z.namelist() or z.testzip():
            sys.exit('Invalid browser archive')
        for item in z.namelist():
            if not item.startswith('chrome-linux64/') or '..' in Path(item).parts:
                sys.exit('Unexpected ZIP entry')

def browser():
    target=ROOT/'chrome-linux64/chrome'
    if target.exists() and (ROOT/'version').exists() and (ROOT/'version').read_text()==URL:
        return None
    src=ROOT/'browser.zip'
    with zipfile.ZipFile(sys.argv[0]) as archive, archive.open('chrome-linux64.zip') as inp, src.open('wb') as out:
        shutil.copyfileobj(inp, out)
    verify(src)
    return src

def alive(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1): return True
    except OSError:
        return False

def check():
    run('systemctl','is-active','wechat-cloud')
    for port in [5900,6080]:
        if not alive(port): sys.exit('Desktop port not listening: '+str(port))
    with urlopen('http://127.0.0.1:6080/vnc.html',timeout=5) as r:
        if r.status!=200: sys.exit('noVNC unavailable')
    run('ss','-lnt','( sport = :5900 or sport = :6080 )')
    folder=HOME/'Downloads/WeChat-GIF'
    print('Desktop available locally. Verify login and inbox in browser.')
    print('Image directory:',folder,'files:',sum(f.is_file() for f in folder.glob('*')))
    print('Free disk MiB:',shutil.disk_usage(HOME).free//1048576)

def install():
    import pwd
    if platform.machine()!='x86_64' or 'Ubuntu 22.04' not in Path('/etc/os-release').read_text():
        sys.exit('For Ubuntu 22.04 x86_64 only')
    if shutil.disk_usage('/').free<2500*1048576: sys.exit('Need 2.5 GiB free on /')
    if not UNIT.exists() and (alive(5900) or alive(6080)):sys.exit('Port 5900 or 6080 occupied')
    if ROOT.exists() and not (ROOT/'.managed').exists():
        sys.exit('Non-managed installation directory already exists')
    ROOT.mkdir(exist_ok=True)
    ROOT.chmod(0o755)
    (ROOT/'.managed').touch()
    src=browser()
    os.environ['DEBIAN_FRONTEND']='noninteractive'
    run('apt-get','update')
    deps='python3-venv xvfb xauth openbox x11vnc novnc websockify fonts-noto-cjk fonts-noto-color-emoji unzip libnss3 libnspr4 libatk-bridge2.0-0 libatk1.0-0 libcups2 libdrm2 libgbm1 libgtk-3-0 libxkbcommon0 libasound2 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libxss1 libxshmfence1 libatspi2.0-0 libdbus-1-3 libu2f-udev libvulkan1 xdg-utils'
    run('apt-get','install','-y','--no-install-recommends',*deps.split())
    try: pw=pwd.getpwnam(USER)
    except KeyError:
        run('useradd','--system','--create-home','--home-dir',HOME,'--user-group','--shell','/usr/sbin/nologin',USER)
        pw=pwd.getpwnam(USER)
    if pw.pw_dir!=str(HOME) or pw.pw_uid==0: sys.exit('Unexpected service account')
    for path in (HOME,HOME/'.vnc',HOME/'Downloads',HOME/'Downloads/WeChat-GIF',HOME/'.config'):
        run('install','-d','-m','700','-o',USER,'-g',USER,path)
    run('runuser','-u',USER,'--','sh','-c','echo \'XDG_DOWNLOAD_DIR="$HOME/Downloads"\' > "$HOME/.config/user-dirs.dirs"')
    if not (HOME/'.vnc/passwd').exists():
        print('Choose a NEW VNC-only password (8 random characters). Do not use your WeChat password.',flush=True)
        run('runuser','-u',USER,'--','x11vnc','-storepasswd',HOME/'.vnc/passwd')
    if not (HOME/'.vnc/passwd').is_file(): sys.exit('Missing VNC password')
    if UNIT.exists(): run('systemctl','stop','wechat-cloud')
    if src:
        run('unzip','-oq',src,'-d',ROOT)
        (ROOT/'version').write_text(URL)
        if src==ROOT/'browser.zip': src.unlink()
    run('runuser','-u',USER,'--',ROOT/'chrome-linux64/chrome','--version')
    (ROOT/'extension').mkdir(exist_ok=True)
    for name,content in FILES.items():
        path=UNIT if name=='wechat-cloud.service' else ROOT/name
        if name == 'extension/login.js' and not Path('/etc/wechat-login.env').exists():
            content = '// Optional login notifications disabled'
        path.write_text(content)
        path.chmod(0o755 if name == 'login_host.py' else 0o644)
    run('systemctl','daemon-reload')
    run('systemctl','enable','--now','wechat-cloud')
    time.sleep(8)
    check()
