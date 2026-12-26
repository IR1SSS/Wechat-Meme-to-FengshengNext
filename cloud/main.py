"""Single deployment entry point for the Ubuntu services."""
import argparse
import os
import subprocess
import sys
import zipfile

def main():
    parser = argparse.ArgumentParser(description="微信公众号 → 丰声 Next")
    parser.add_argument("action", nargs="?", default="guide",
                        choices=["guide", "verify", "install", "check", "configure", "logs", "login"])
    action = parser.parse_args().action
    with zipfile.ZipFile(sys.argv[0]) as bundle:
        if action == "guide":
            print(bundle.read("README.md").decode())
            return
        if action == "verify":
            import hashlib
            from browser_install import SHA
            if bundle.testzip():
                sys.exit("Damaged archive")
            digest = hashlib.sha256()
            with bundle.open("chrome-linux64.zip") as stream:
                for chunk in iter(lambda:stream.read(1048576), b""):
                    digest.update(chunk)
            if digest.hexdigest() != SHA:
                sys.exit("Browser hash mismatch")
            print("OK", SHA)
            return
    if sys.platform != "linux" or os.geteuid():
        sys.exit("Run as root on Ubuntu 22.04 x86_64")
    import browser_install as browser
    import relay_install as relay
    if action == "login":
        from login_setup import setup
        setup(browser.FILES)
        return
    if action == "logs":
        subprocess.run(["journalctl","-u","wechat-relay","-n","25","-f"])
        return
    if action == "install":
        os.umask(0o022)
        browser.install()
        if not relay.ENV.exists():
            print("Sign in via noVNC and open the inbox. Wait for historical downloads to finish.")
            input("Press Enter when ready to configure forwarding: ")
        relay.install()
    elif action == "configure":
        if not relay.UNIT.exists():
            sys.exit("Run install first")
        relay.install(configure=True)
    for unit in ("wechat-cloud","wechat-relay"):
        for query in ("is-enabled","is-active"):
            print(unit,query,flush=True)
            subprocess.run(["systemctl",query,unit],check=True)
    browser.check()
    print("Verify the WeChat session separately. Last relay events:", flush=True)
    subprocess.run(["journalctl","-u","wechat-relay","-n","8","--no-pager"])

if __name__ == "__main__":
    main()
