from pathlib import Path
import json, hashlib, zipfile
from urllib.request import urlopen
root=Path(__file__).parent.parent
cloud=root/'cloud'
def read(p):
    return p.read_text(encoding='utf-8-sig')
local=cloud/'extension'
manifest=json.loads(read(local/'manifest.json'))
manifest.update(name='微信表情包 · 云端接收',description='在专用云端浏览器的公众号私信页自动启动下载和会话轮巡，可能标记消息已读。',permissions=['downloads'],content_scripts=[dict(matches=['https://mp.weixin.qq.com/cgi-bin/message*'],js=['boot.js'],run_at='document_idle')],background={'service_worker':'worker.js'})
manifest['content_scripts'].append(dict(matches=['https://mp.weixin.qq.com/cgi-bin/home*'],js=['home.js'],run_at='document_idle'))
manifest['action']={'default_title':'私信页自动运行，点击页面轮巡按钮可暂停切换'}
schedule=read(cloud/'schedule.js')+';\n'
worker=schedule+read(local/'worker.js')
worker=worker[:worker.index('chrome.action.onClicked')]+worker[worker.index('function format'):]
listener=read(local/'listen.js')
assert listener.count('    document.body.appendChild(button)')==1
listener=listener.replace('    document.body.appendChild(button)','    document.body.appendChild(button)\n    on=true\n    due=deadline(Date.now(),\'refresh\')\n    tick()')
manifest['permissions'].extend(['nativeMessaging','alarms','storage'])
manifest['host_permissions']=['https://mp.weixin.qq.com/*']
manifest['content_scripts'].append(dict(matches=['https://mp.weixin.qq.com/*'],js=['login.js'],run_at='document_idle'))
worker+='\n'+read(cloud/'login_worker.js')
worker+='\n'+read(cloud/'tab_watch.js')
# A changed entry URL prevents an existing profile reusing an old background worker.
entry='worker-'+hashlib.sha256(worker.encode()).hexdigest()[:12]+'.js'
manifest.update(version='0.5.2',background={'service_worker':entry})
files={
 'extension/manifest.json':json.dumps(manifest,ensure_ascii=False,indent=2),
 'extension/'+entry:worker,'extension/home.js':read(cloud/'home.js'),
 'extension/boot.js':schedule+read(cloud/'boot.js').replace('/* INJECT_LISTENER */',listener),
 'run.sh':read(cloud/'run.sh'),'wechat-cloud.service':read(cloud/'wechat-cloud.service')}
files['extension/login.js']=schedule+read(cloud/'login.js')
for name in ('login_watch.py','login_host.py','wechat-login.service'):
    files[name]=read(cloud/name)
url='https://storage.googleapis.com/chrome-for-testing-public/159.0.8154.112/linux64/chrome-linux64.zip'
sha='6b10f4a9d82f26bff4c2ad4884f3ff955245de7cd8c9ec0745eee485fdd2f4eb'
cache=root/'data/cloud-build'
source=read(cloud/'installer.py')+f"\nURL={url!r}\nSHA={sha!r}\nFILES={files!r}\n"
entries={'__main__.py':read(cloud/'main.py'), 'browser_install.py':source,
         'login_setup.py':read(cloud/'login_setup.py'), 'relay_install.py':read(cloud/'relay_install.py'), 'ding_relay.py':read(root/'ding_relay.py'),
         'ding_probe.py':read(root/'ding_probe.py'), 'README.md':read(root/'README.md')}
for name,code in entries.items():
    if name.endswith('.py'):
        compile(code,name,'exec')
if __name__ == '__main__':
    out=root/'wechat-next.pyz'
    tmp=out.with_suffix('.building')
    browser=cache/'offline/chrome-linux64.zip'
    digest=hashlib.sha256()
    with zipfile.ZipFile(tmp,'w') as z:
        for name,code in entries.items():
            z.writestr(name,code,compress_type=zipfile.ZIP_DEFLATED)
        with z.open('chrome-linux64.zip','w') as dest:
            def copy(src):
                for block in iter(lambda:src.read(1048576),b''):
                    digest.update(block)
                    dest.write(block)
            if browser.exists():
                with browser.open('rb') as f: copy(f)
            elif out.exists():
                with zipfile.ZipFile(out) as old, old.open('chrome-linux64.zip') as f: copy(f)
            else:
                print('Downloading Chrome for Testing from Google...', flush=True)
                with urlopen(url, timeout=90) as f: copy(f)
    if digest.hexdigest()!=sha:
        tmp.unlink()
        raise ValueError('Invalid Chrome archive. Check the download or provide a verified offline ZIP.')
    with zipfile.ZipFile(tmp) as z:
        if z.testzip(): raise ValueError('Bad bundle')
    tmp.replace(out)
    print('Build OK',len(files),sha or 'TLS download')
