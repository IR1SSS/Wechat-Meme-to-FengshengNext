// Dedicated cloud profile only. Login images never enter the extension download queue.
(() => {
  const origin = 'https://mp.weixin.qq.com'
  if (window !== window.top || location.origin !== origin) return
  const scan = '.login__type__container__scan'
  const qr = scan + '__qrcode'
  const visible = el => !!el?.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'
  let warning
  function requestLogin(loginEvent,png) {
    return new Promise(resolve=>{
      const port=chrome.runtime.connect({name:'wechat-login-v1'})
      let done=false
      const finish=result=>{
        if(done) return
        done=true
        clearTimeout(timer)
        port.disconnect()
        resolve(result)
      }
      const timer=setTimeout(()=>finish({action:'unavailable',reason:'TIMEOUT'}),45000)
      port.onMessage.addListener(finish)
      port.onDisconnect.addListener(()=>{
        const error=chrome.runtime.lastError
        finish({action:'unavailable',reason:error?'NO_PORT':'DISCONNECTED'})
      })
      port.postMessage(png ? {loginEvent,png} : {loginEvent})
    })
  }
  async function notify(loginEvent, png) {
    const result = await requestLogin(loginEvent,png).catch(()=>null)
    if (!result || result.action==='unavailable') {
      if (!warning && document.body) {
        warning=document.createElement('div')
        warning.style.cssText='position:fixed;left:20px;bottom:78px;z-index:2147483647;background:#80271f;color:white;padding:8px'
        document.body.appendChild(warning)
      }
      if(warning) warning.textContent='登录提醒未连接 · '+(result?.reason || (result?'SOCKET':'WORKER'))
    } else if (warning) {
      warning.remove()
      warning=null
    }
    return result
  }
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
    const status = visible(box) ? box.innerText : ''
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
    if (!visible(box) || !loginPage()) return
    if (!/微信扫一扫/.test(box.innerText)) return notify('no_image')
    let png
    try { png = capture(box.querySelector(qr)) } catch { return notify('capture_failed') }
    if (!png) return notify('no_image')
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
      // The inbox often mounts after document_idle, while the first fetch is still pending.
      const dialog=expiredDialog()
      if (!strikes && inbox() && !dialog && Date.now()-lastOnline >= 60000) {
        lastOnline=Date.now()
        await notify('online')
      }
      // Reuse a successful list poll in the same extension world, never its contents.
      const age=Date.now()-globalThis.wechatInboxSuccessAt
      if (!dialog && age>=0 && age<30000) {
        strikes=0
        return
      }
      if (Date.now() - lastProbe < (strikes ? 15000 : 60000)) return
      lastProbe = Date.now()
      const expired = dialog || await probe()
      if (expired === true) {
        if (++strikes >= 2) await notify('expired')
      } else {
        strikes = 0
      }
    } catch { strikes = 0 } finally { busy = false }
  }
  notify('page').catch(() => {})
  setInterval(tick, 5000)
  tick()
})()
