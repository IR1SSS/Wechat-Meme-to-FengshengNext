// Follow only a normal same-origin inbox link shown on the signed-in home page.
(() => {
  if (window!==window.top || location.origin!=='https://mp.weixin.qq.com' ||
      location.pathname!=='/cgi-bin/home') return
  let count=0
  const timer=setInterval(()=>{
    if (++count>20) {clearInterval(timer);return}
    for (const a of document.querySelectorAll('a[href]')) {
      if (!a.getClientRects().length || !/^(近期)?私信(?:管理)?$/.test(a.textContent.trim())) continue
      const target=new URL(a.href,location.href)
      if(target.origin!==location.origin || target.pathname!=='/cgi-bin/message') continue
      clearInterval(timer)
      location.assign(target.href)
      return
    }
  },1000)
})()
