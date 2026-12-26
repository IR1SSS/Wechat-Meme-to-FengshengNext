chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg?.loginEvent || !sender.tab || sender.frameId !== 0 || sender.origin !== origin ||
      sender.id !== chrome.runtime.id || !sender.url?.startsWith(origin + '/')) return
  if (!['online','expired','login','qr'].includes(msg.loginEvent)) return
  const event = {kind:msg.loginEvent}
  if (event.kind === 'qr') {
    if (!/^\/(cgi-bin\/(loginpage|bizlogin|login|message|home))?$/.test(new URL(sender.url).pathname)) return
    if (typeof msg.png !== 'string' || msg.png.length > 350000) return
    event.png = msg.png
  }
  chrome.runtime.sendNativeMessage('org.wechatnext.login', event).then(reply, () => {
    badge(sender.tab.id, 'QR!', '登录提醒服务未连接')
    reply({action:'unavailable',wait:60})
  })
  return true
})
