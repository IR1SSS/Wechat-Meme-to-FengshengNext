chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg?.loginEvent || !sender.tab || sender.frameId !== 0 || sender.origin !== origin ||
      sender.id !== chrome.runtime.id || !sender.url?.startsWith(origin + '/')) return
  if (!['page','online','expired','login','qr','no_image','capture_failed'].includes(msg.loginEvent)) return
  const event = {kind:msg.loginEvent}
  if (event.kind === 'qr') {
    if (!/^\/(cgi-bin\/(loginpage|bizlogin|login|message|home))?$/.test(new URL(sender.url).pathname)) return
    if (typeof msg.png !== 'string' || msg.png.length > 350000) return
    event.png = msg.png
  }
  chrome.runtime.sendNativeMessage('org.wechatnext.login', event).then(reply, error => {
    const reason = /not found/i.test(error.message) ? 'HOST' :
      /forbidden/i.test(error.message) ? 'ORIGIN' :
      /exited/i.test(error.message) ? 'EXIT' : 'NATIVE'
    badge(sender.tab.id, 'QR!', '登录提醒服务未连接')
    reply({action:'unavailable',reason,wait:15})
  })
  return true
})
