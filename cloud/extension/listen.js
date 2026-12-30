(() => {
  if(location.origin!=='https://mp.weixin.qq.com') return 'missing'
  if(globalThis.stopWeChatGif) {
    globalThis.stopWeChatGif()
    return false
  }
  const selector='.chat-msg-list .msg-item-wrapper .user-msg-image.in-msg-chat img'
  if(!document.querySelector('.chat-msg-list,.msg-user-item')) return 'missing'
  const page=location.href
  const ctrl=new AbortController()
  const baseline=new Set()
  const seen=new Set(), waiting=new Map(), pending=[], busy=new Set(), attempts=new Map()
  const stopped=()=>ctrl.signal.aborted
  let sample,active=0,scanTimer,pollTimer,initialized=false

  function records(html) {
    const rows=new Map()
    for(const m of html.matchAll(/\bmsg_items\s*:\s*'((?:\\[\s\S]|[^'\\])*)'/g)) {
      try {
        const encoded=m[1].replace(/\\x([\da-f]{2})/gi,(_,hex)=>'\\u00'+hex).replace(/\\'/g,"'")
        const payload=JSON.parse('"'+encoded+'"')
        for(const row of JSON.parse(payload).msg_item) {
          const id=String(row.id_64bit??row.id)
          if(/^\d{1,20}$/.test(id) && String(row.id)===id) rows.set(id,Number(row.type))
        }
      } catch {}
    }
    return rows
  }
  function status(text,title) {
    if(!stopped()) chrome.runtime.sendMessage({status:text,title}).catch(()=>{})
  }
  function identify(img) {
    try {
      const url=new URL(img.currentSrc||img.src,location.href)
      const mid=url.searchParams.get('msgid')
      if(url.origin===location.origin && url.pathname==='/cgi-bin/getimgdata' &&
        !url.username && !url.password && /^\d{1,20}$/.test(mid)) return {mid,url:url.href}
    } catch {}
  }
  function request(url) {
    return fetch(url,{credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',
      signal:AbortSignal.any([ctrl.signal,AbortSignal.timeout(20000)])})
  }
  async function save(item) {
    const version=await chrome.runtime.sendMessage({versionCheck:true})
    if(version?.version!=='0.4.1') throw Error('VER')
    const previous=await chrome.runtime.sendMessage({check:true,mid:item.mid})
    if(previous?.error) throw Error(previous.error)
    if(previous?.exists || stopped()) return
    const res=await request(item.url)
    const limit=10*1024*1024
    if(!res.ok || !res.body || Number(res.headers.get('content-length'))>limit) throw Error('IMG')
    const reader=res.body.getReader()
    const parts=[]
    let n=0
    try {
      while(true) {
        const {value,done}=await reader.read()
        if(done) break
        n+=value.length
        if(n>limit) throw Error('SIZE')
        parts.push(value)
      }
    } finally { await reader.cancel().catch(()=>{}) }
    const bytes=new Uint8Array(await new Blob(parts).arrayBuffer())
    if(!n || bytes[0]===60 || /html|json/i.test(res.headers.get('content-type')||'')) throw Error('AUTH')
    let binary=''
    for(let i=0;i<n;i+=16384) binary+=String.fromCharCode(...bytes.subarray(i,i+16384))
    if(stopped()) return
    const result=await chrome.runtime.sendMessage({mid:item.mid,data:btoa(binary)})
    if(!result?.ok) throw Object.assign(Error(result?.error||'PORT'),{detail:result?.detail})
  }
  function drain() {
    while(!stopped() && active<2 && pending.length) {
      const item=pending.shift()
      active++
      save(item).then(()=>seen.add(item.mid)).catch(e=>{
        const hints={VER:'插件后台版本不一致，请重新加载扩展并刷新微信页',PORT:'插件后台未响应',IMG:'图片格式未识别',SIZE:'文件超过10MB',AUTH:'微信返回登录页或非图片',NET:'网络或扩展连接异常',URL:'浏览器拒绝图片地址',SAVE:'浏览器未创建下载任务',FAIL:'浏览器中断下载',WAIT:'等待下载完成超时',HIST:'下载记录查询失败'}
        const reason=Object.hasOwn(hints,e.message)?e.message:'NET'
        status(reason,hints[reason]+(e.detail?' '+e.detail:''))
      }).finally(()=>{busy.delete(item.mid);active--;drain()})
    }
  }
  function submit(item) {
    if(seen.has(item.mid)||busy.has(item.mid)) return
    const last=attempts.get(item.mid)
    if(last && (last.count>=3 || Date.now()-last.time<12000)) return
    attempts.set(item.mid,{count:(last?.count||0)+1,time:Date.now()})
    busy.add(item.mid)
    pending.push(item)
    drain()
  }
  function flush() {
    if(!sample) {
      if(waiting.size) status('INIT','需要首次加载一张后台消息图片作为地址样本')
      return
    }
    for(const mid of waiting.keys()) {
      const url=new URL(sample)
      url.searchParams.set('msgid',mid)
      submit({mid,url:url.href})
    }
    waiting.clear()
  }
  function scan(first=false) {
    if(stopped()) return
    for(const img of document.querySelectorAll(selector)) {
      const item=identify(img)
      if(!item) continue
      if(!sample && !first) status('ON','已取得图片地址样本，正在监听')
      sample=item.url
      submit(item)
    }
    flush()
  }
  function accept(rows) {
    for(const [mid,type] of rows) {
      if(!initialized) baseline.add(mid)
      else if((type===47 || type===2) && !baseline.has(mid) && !seen.has(mid)) waiting.set(mid,true)
    }
    if(rows.size) initialized=true
    flush()
  }
  function schedulePoll(){
    const now=Date.now()
    const delay=globalThis.wxNext ? globalThis.wxNext(now,'poll')-now : 15000
    pollTimer=setTimeout(poll,delay)
  }
  async function poll() {
    if(stopped()) return
    if(location.href.split('#')[0]!==page.split('#')[0]) {status('STOP','页面已切换，请重新开启');globalThis.stopWeChatGif?.();return}
    try {
      const res=await request(page)
      if(!res.ok || !/text\/html/i.test(res.headers.get('content-type')||'')) throw Error()
      const rows=records(await res.text())
      if(!rows.size) throw Error()
      globalThis.wechatInboxSuccessAt=Date.now()
      accept(rows)
    } catch {
      if(stopped()) return
      status('LIST','未取得消息列表。仍监听当前对话，请检查登录和消息页')
    }
    if(!stopped()) schedulePoll()
  }
  scan(true)
  accept(records(Array.from(document.scripts||[],s=>s.textContent).join('\n')))
  const observer=new MutationObserver(()=>{
    if(!scanTimer) scanTimer=setTimeout(()=>{scanTimer=null;scan()},150)
  })
  observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['src','class']})
  schedulePoll()
  globalThis.stopWeChatGif=()=>{
    observer.disconnect()
    clearTimeout(scanTimer)
    clearTimeout(pollTimer)
    waiting.clear()
    pending.length=0
    ctrl.abort()
    delete globalThis.stopWeChatGif
  }
  // User-initiated pass over the currently rendered inbox. No contact data is persisted.
  function installSwitcher() {
    const button=document.createElement('button')
    button.type='button'
    button.style.cssText='position:fixed;bottom:22px;left:20px;z-index:2147483646;border:1px solid #168557;border-radius:8px;padding:9px 13px;color:#fff;background:#166447;cursor:pointer;font:14px sans-serif'
    button.title='开启后会打开列表中的图片会话，可能将消息标为已读。再次点击关闭。'
    const signal=ctrl.signal
    const history=new Map(), todo=new Set(), changed=new WeakSet()
    const updates=new MutationObserver(events=>{
      if(!on) return
      for(const event of events){
        const node=event.target.nodeType===1?event.target:event.target.parentElement
        const row=node?.closest('.msg-item-data,.user-info__time')?.closest('.msg-user-item')
        if(row) changed.add(row)
      }
    })
    updates.observe(document.body,{childList:true,characterData:true,subtree:true})
    let on=false,pauseUntil=0,notBefore=0,hold=null
    function show(text) {
      if(button.textContent!==text) button.textContent=text
    }
    show('开启会话轮巡（可能标为已读）')
    function pause(event) {
      if(event.isTrusted && event.target!==button) {
        pauseUntil=Date.now()+15000
        if(event.target?.closest?.('.select_tap .list_type')) refresh=null
      }
    }
    for(const type of ['pointerdown','keydown','wheel','input']){
      document.addEventListener(type,pause,{capture:true,passive:true,signal})
    }
    function pauseReason(now){
      if(now<pauseUntil) return '操作后 '+Math.ceil((pauseUntil-now)/1000)+' 秒恢复'
      const visible=el=>el.getClientRects().length && getComputedStyle(el).visibility!=='hidden'
      const drafts=document.querySelectorAll('.msg-sender-content textarea,.msg-sender-content [contenteditable=true],.msg-sender-content[contenteditable=true]')
      if(Array.from(drafts).some(el=>visible(el) &&
          ((el.value??el.textContent??'').replace(/[\s\u200b-\u200d\ufeff]/g,'') || el.querySelector('img')))) return '存在回复草稿'
      if(Array.from(document.querySelectorAll('[role="dialog"][aria-modal="true"]')).some(visible)) return '对话框未关闭'
      return ''
    }
    // Refresh only the two inbox filters. Never click read-all or reload the tab.
    const deadline=globalThis.wxNext || ((now,key)=>now+(key==='refresh'?60000:1000))
    let listDue=0,rows=new Map(),timer
    let due=0,refresh=null,settle=0,mode=''
    function filters(){
      const list=document.querySelector('.recent_main_con .left_con')
      if(!list) return
      const tabs=Array.from(list.querySelectorAll('.select_tap .list_type > span'))
      const tab=name=>tabs.find(t=>t.textContent.trim()===name && t.getClientRects().length)
      const all=tab('全部'), unread=tab('未读')
      if(!all || !unread || all.classList.contains('list_type_select')===unread.classList.contains('list_type_select')) return
      const selected=all.classList.contains('list_type_select')?'全部':'未读'
      return {selected,all,unread}
    }
    function goBack(tabs){
      if(refresh && tabs && tabs.selected!==refresh.original){
        const target=refresh.original==='全部'?tabs.all:tabs.unread
        target.click()
      }
      refresh=null
    }
    function refreshList(now,paused){
      const tabs=filters()
      mode=tabs?.selected||''
      if(refresh){
        if(!tabs){
          if(now>=refresh.deadline){refresh=null;status('TAB','列表刷新未完成，请检查筛选栏')}
          return true
        }
        if(now<refresh.until) return true
        if(tabs.selected!==refresh.original){
          if(refresh.returned){
            if(now>=refresh.deadline){refresh=null;status('TAB','未能恢复原筛选，请检查列表')}
            return true
          }
          refresh.returned=true
          const target=refresh.original==='全部'?tabs.all:tabs.unread
          target.click()
          settle=now+2000
          return true
        }
        refresh=null
        listDue=0
        settle=now+2000
      }
      if(now<settle) return true
      if(!tabs || paused || hold || busy.size || now<notBefore) return false
      if(now<due || (todo.size && now<due+15000)) return false
      due=deadline(now,'refresh')
      refresh={original:mode,until:now+2000,deadline:now+10000,returned:false}
      show('刷新私信列表中 · 点击关闭')
      ;(mode==='全部'?tabs.unread:tabs.all).click()
      return true
    }
    function tick(){
      clearTimeout(timer)
      if(!on || stopped()) return
      try { processQueue() } finally {
        if(on && !stopped()){
          const now=Date.now()
          const pending=refresh || now<settle || ((hold || todo.size) && !pauseReason(now))
          const wake=pending ? 1000 : Math.max(1000,Math.min(listDue,due>now?due:Infinity)-now)
          timer=setTimeout(tick,wake)
        }
      }
    }
    function processQueue() {
      const now=Date.now()
      if(location.href.split('#')[0]!==page.split('#')[0]){
        show('页面已改变，请重新开启插件')
        on=false
        return
      }
      const paused=pauseReason(now)
      if(paused) show('轮巡暂停 · '+paused+' · 点击关闭')
      if(refreshList(now,paused)) return
      if(now>=listDue){
        listDue=deadline(now,'list')
        rows=new Map()
        for(const row of document.querySelectorAll('.msg-user-item')) {
          if(!row.getClientRects().length) continue
          const preview=row.querySelector('.user-msg-image.in-msg-user')
          const key=JSON.stringify([row.querySelector('.user-info__avatar_img')?.src||'',row.querySelector('.user-info__name')?.textContent||''])
          if(key==='["",""]') continue
          if(rows.has(key)){rows.set(key,null);continue}
          rows.set(key,row)
          const stamp=JSON.stringify([row.querySelector('.user-info__time')?.textContent,
            !!preview,row.querySelector('[class*="unread"],[class*="badge"],[class*="red-dot"]')?.textContent??null])
          if(preview && (stamp!==history.get(key) || changed.has(row))) todo.add(key)
          changed.delete(row)
          if(!preview) todo.delete(key)
          history.set(key,stamp)
        }
      }
      if(paused) return
      if(hold) {
        scan()
        const current=rows.get(hold.key)
        const loaded=current?.classList.contains('msg-user-select') &&
          Array.from(document.querySelectorAll(selector)).some(img=>identify(img)?.mid && !hold.previous.has(identify(img).mid))
        if(loaded && !hold.ready) hold.ready=now+1500
        if(now<hold.until && (!hold.ready || now<hold.ready)) return
        hold=null
      }
      show('轮巡中 · '+(mode||'当前列表')+' · 待检查 '+todo.size+' · 点击关闭')
      if(now<notBefore || busy.size>=4) return
      for(const key of todo) {
        todo.delete(key)
        const row=rows.get(key)
        if(!row || !row.isConnected) continue
        if(row.classList.contains('msg-user-select')) {scan();continue}
        const previous=new Set(Array.from(document.querySelectorAll(selector),img=>identify(img)?.mid))
        hold={key,previous,until:now+8000}
        notBefore=now+3000
        row.click()
        return
      }
    }
    button.addEventListener('click',e=>{
      if(!e.isTrusted) return
      if(on) goBack(filters())
      clearTimeout(timer)
      on=!on
      due=deadline(Date.now(),'refresh')
      settle=0
      listDue=0
      history.clear()
      todo.clear()
      hold=null
      pauseUntil=0
      notBefore=0
      if(on) tick()
      else show('开启会话轮巡（可能标为已读）')
    },{signal})
    document.body.appendChild(button)
    signal.addEventListener('abort',()=>{clearTimeout(timer);updates.disconnect();goBack(filters());button.remove()},{once:true})
  }
  if(document.createElement) installSwitcher()

  return sample?'ready':'init'
})()
