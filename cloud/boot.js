/* Only the dedicated server profile loads this entry point. */
(() => {
  if (location.origin !== 'https://mp.weixin.qq.com' || window !== window.top) return
  // A paused switcher or an empty inbox is still a responsive renderer.
  chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
    if(sender.id===chrome.runtime.id && msg?.inboxPing===true) reply({alive:true})
  })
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
