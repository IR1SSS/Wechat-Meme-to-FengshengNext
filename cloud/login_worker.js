// Only the top-level WeChat content script may use this one-request port.
chrome.runtime.onConnect.addListener(port => {
  if (port.name !== 'wechat-login-v1') return
  const sender = port.sender
  const fail = reason => reply({action:'unavailable', reason, wait:15})
  function reply(value) {
    try { port.postMessage(value) } catch { /* document navigated */ }
  }
  if (!sender?.tab || sender.frameId !== 0 || sender.id !== chrome.runtime.id ||
      sender.origin !== origin || !sender.url?.startsWith(origin + '/')) {
    fail('SOURCE')
    return
  }
  let used = false
  port.onMessage.addListener(msg => {
    if (used) return
    used = true
    if (!['page','online','expired','login','qr','no_image','capture_failed'].includes(msg?.loginEvent)) {
      return fail('EVENT')
    }
    const event = {kind:msg.loginEvent}
    if (event.kind === 'qr') {
      if (!/^\/(cgi-bin\/(loginpage|bizlogin|login|message|home))?$/.test(new URL(sender.url).pathname)) return fail('PATH')
      if (typeof msg.png !== 'string' || !msg.png.length || msg.png.length > 350000) return fail('IMAGE')
      event.png = msg.png
    }
    if (typeof chrome.runtime.sendNativeMessage !== 'function') return fail('PERMISSION')
    try {
      chrome.runtime.sendNativeMessage('org.wechatnext.login', event, result => {
        const error = chrome.runtime.lastError
        if (!error && result?.action) return reply(result)
        const message = error?.message || ''
        fail(/not found/i.test(message) ? 'HOST' :
             /forbidden/i.test(message) ? 'ORIGIN' :
             /exited/i.test(message) ? 'EXIT' : 'NATIVE')
      })
    } catch { fail('NATIVE_API') }
  })
})
