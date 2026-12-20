/* Only the dedicated server profile loads this entry point. */
(() => {
  if (location.origin !== 'https://mp.weixin.qq.com' || window !== window.top) return
  let started=false
  function init(){
    if (started || !document.querySelector('.recent_main_con .left_con .list_type') ||
        !document.querySelector('.msg-user-item,.chat-msg-list')) return
    started=true
    clearInterval(wait)
    startListener()
  }
  function startListener(){
    /* INJECT_LISTENER */
  }
  const wait=setInterval(init,1500)
  init()
})()
