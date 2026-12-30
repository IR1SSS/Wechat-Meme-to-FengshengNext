// Runs in the extension worker, independently of the inbox renderer.
;(() => {
  const name='wechat-inbox-health'
  const windowMs=30*60000
  let running=false
  function report(kind){
    chrome.runtime.sendNativeMessage('org.wechatnext.login',{kind},()=>{void chrome.runtime.lastError})
  }
  function eligible(tab){
    if (!tab?.url || tab.pendingUrl || tab.status==='loading' || tab.discarded || tab.frozen) return false
    const u=new URL(tab.url)
    return u.origin===origin && u.pathname==='/cgi-bin/message'
  }
  async function responds(id){
    let timer
    try {
      const answer=await Promise.race([
        chrome.tabs.sendMessage(id,{inboxPing:true},{frameId:0}),
        new Promise(resolve=>{timer=setTimeout(()=>resolve(null),5000)})
      ])
      return answer?.alive===true
    } catch { return false } finally { clearTimeout(timer) }
  }
  async function check(){
    const tabs=await chrome.tabs.query({url:origin+'/cgi-bin/message*'})
    const tab=tabs.length===1 ? tabs[0] : null
    const state=(await chrome.storage.session.get(name))[name] || {}
    const now=Date.now()
    const times=(state.times||[]).filter(t=>now-t<windowMs)
    const save=value=>chrome.storage.session.set({[name]:{times,...value}})
    if (!eligible(tab) || await responds(tab.id)) {
      if (state.missed) await save({})
      return
    }
    if (state.id!==tab.id || !state.missed || now-state.missed>75*60000) {
      await save({id:tab.id,missed:now})
      return
    }
    if (now-state.missed<30000) return
    if (times.length>=3) {
      if (!state.limited) report('tab_limit')
      await save({id:tab.id,missed:now,limited:true})
      return
    }
    if (times.length && now-times.at(-1)<120000) return
    const current=await chrome.tabs.get(tab.id)
    if (!eligible(current) || current.url!==tab.url) return
    times.push(now)
    await save({})
    await chrome.tabs.reload(tab.id)
    report('tab_reload')
  }
  function schedule(now){
    return chrome.alarms.create(name,{when:wxNext(now,'health')})
  }
  chrome.alarms.onAlarm.addListener(async alarm=>{
    if (alarm.name!==name || running) return
    running=true
    try {
      await schedule(Date.now())
      await check()
    } catch { report('tab_error') } finally { running=false }
  })
  // Preserve the deadline across worker sleeps. Replace legacy periodic alarms.
  chrome.alarms.get(name).then(alarm=>{
    if (!alarm || alarm.periodInMinutes) return schedule(Date.now())
  }).catch(()=>report('tab_error'))
})()
