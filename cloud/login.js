// Dedicated cloud profile only. Login images never enter the extension download queue.
(() => {
  const origin = 'https://mp.weixin.qq.com'
  if (window !== window.top || location.origin !== origin) return
  const scan = '.login__type__container__scan'
  const qr = scan + '__qrcode'
  const visible = el => !!el?.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'
  const notify = (loginEvent, png) => chrome.runtime.sendMessage({loginEvent, png})
  const inbox = () => document.querySelector('.recent_main_con .left_con .list_type')
  const loginPage = () => [...document.querySelectorAll(
    scan + ', .login__type__container__account, .login__type__container__select-type__scan'
  )].some(visible)
  const expiredDialog = () => [...document.querySelectorAll(
    '.weui-desktop-dialog, .weui-desktop-toast, .page_msg, .page_msg__inner, .weui-msg'
  )].some(el => visible(el) && /登录超时|登录已过期|登录态失效|请重新登录|登录已失效/.test(el.innerText))

  function capture(img) {
    if (!visible(img) || !img.complete || !img.naturalWidth ||
        img.naturalWidth !== img.naturalHeight || img.naturalWidth > 1024 ||
        img.naturalWidth < 80) return
    const url = new URL(img.currentSrc || img.src, location.href)
    if (url.origin !== origin && !/^data:image\/(png|jpeg|gif);base64,/.test(url.href)) return
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = img.naturalWidth
    canvas.getContext('2d').drawImage(img, 0, 0)
    return canvas.toDataURL('image/png').split(',')[1]
  }

  let busy = false, strikes = 0, lastProbe = -Infinity, lastRefresh = -Infinity
  let nextLogin = 0, lastOnline = -Infinity, lastImage = null
  async function login() {
    if (Date.now() < nextLogin) return
    nextLogin = Date.now() + 10000
    const box = document.querySelector(scan)
    const status = box?.innerText || ''
    if (/扫码成功|确认账号登录|选择账号登录|没有可登录账号/.test(status)) return
    const result = await notify('login')
    if (result?.action !== 'ready') {
      nextLogin = Date.now() + (result?.wait || 20) * 1000
      return
    }
    if (!visible(box)) {
      const swap = document.querySelector('.login__type__container__select-type__scan')
      if (visible(swap)) swap.click()
      nextLogin = Date.now() + 3000
      return
    }
    if (/二维码已过期|二维码加载失败|登录失败/.test(status)) {
      const refresh = [...box.querySelectorAll('a')].find(a => visible(a) && /^(点击刷新|重新扫码)$/.test(a.innerText.trim()))
      if (refresh && Date.now() - lastRefresh > 30000) {
        lastRefresh = Date.now()
        refresh.click()
        nextLogin = Date.now() + 3000
      }
      return
    }
    const manual = [...box.querySelectorAll('a')].find(a => visible(a) && a.innerText.trim() === '扫码登录')
    if (manual && !visible(box.querySelector(qr))) {
      manual.click()
      nextLogin = Date.now() + 3000
      return
    }
    if (!/微信扫一扫/.test(box.innerText) || !visible(box) || !loginPage()) return
    const png = capture(box.querySelector(qr))
    if (png && png !== lastImage) {
      const reply = await notify('qr', png)
      if (reply?.action === 'sent') lastImage = png
    }
  }

  // A stale inbox may remain visible. Only explicit login responses count.
  async function probe() {
    const res = await fetch(location.href, {credentials:'same-origin', mode:'same-origin',
      cache:'no-store', signal:AbortSignal.timeout(12000)})
    if (res.status === 401) return true
    if (!res.ok || !/text\/html/i.test(res.headers.get('content-type') || '')) return null
    const html = await res.text()
    if (res.redirected && /^\/(cgi-bin\/(loginpage|bizlogin|login))?$/.test(new URL(res.url).pathname)) return true
    if (/class=["'][^"']*login__type__container__(scan|account)/.test(html) ||
        /<(?:title|h[1-3]|p)[^>]*>\s*(登录超时|请重新登录|登录已过期)/.test(html) ||
        /(?:err_msg|errmsg|errMsg)["']?\s*:\s*["'](?:登录超时|请重新登录|登录已过期)/.test(html)) return true
    if (new URL(res.url).pathname === '/cgi-bin/message' && inbox()) return false
    return null
  }

  async function tick() {
    if (busy) return
    busy = true
    try {
      if (loginPage()) return await login()
      if (location.pathname !== '/cgi-bin/message' && !expiredDialog()) return
      if (Date.now() - lastProbe < (strikes ? 15000 : 60000)) return
      lastProbe = Date.now()
      const expired = expiredDialog() || await probe()
      if (expired === true) {
        if (++strikes >= 2) await notify('expired')
      } else {
        strikes = 0
        if (expired === false && inbox() && Date.now() - lastOnline >= 60000) {
          await notify('online')
          lastOnline = Date.now()
        }
      }
    } catch { strikes = 0 } finally { busy = false }
  }
  if (inbox() && !loginPage() && !expiredDialog()) notify('online').catch(() => {})
  setInterval(tick, 5000)
  tick()
})()
