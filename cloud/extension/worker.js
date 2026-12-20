const VERSION='0.4.1'
const origin='https://mp.weixin.qq.com'
const active=new Map(), saved=new Set()
let database
function openLedger(){
  if(!database) database=new Promise((resolve,reject)=>{
    const r=indexedDB.open('wechat-local-saved',1)
    r.onupgradeneeded=()=>r.result.createObjectStore('ids')
    r.onerror=()=>reject(r.error)
    r.onsuccess=()=>resolve(r.result)
  })
  return database
}
async function ledger(mid,write=false){
  if(!globalThis.indexedDB) return false
  const db=await openLedger()
  return new Promise((resolve,reject)=>{
    const tx=db.transaction('ids',write?'readwrite':'readonly')
    const store=tx.objectStore('ids')
    const op=write?store.put(true,mid):store.get(mid)
    tx.oncomplete=()=>resolve(Boolean(op.result))
    tx.onabort=()=>reject(tx.error)
  })
}
async function remember(mid){
  saved.add(mid)
  await ledger(mid,true).catch(()=>{})
}
async function exists(mid){
  if(saved.has(mid) || await ledger(mid).catch(()=>false)) return true
  const rows=await chrome.downloads.search({query:[mid],state:'complete',limit:100})
  const match=new RegExp('(?:^|/)WeChat-GIF/'+mid+'(?: \\([0-9]+\\))?\\.(?:gif|png|jpe?g|webp)$','i')
  if(rows.some(r=>r.exists && match.test((r.filename||'').replaceAll('\\','/')))){
    await remember(mid)
    return true
  }
  return false
}
async function badge(tabId,text,title) {
  await chrome.action.setBadgeBackgroundColor({tabId,color:['041','OK','ON'].includes(text)?'#137357':'#ac281a'})
  await chrome.action.setBadgeText({tabId,text})
  await chrome.action.setTitle({tabId,title:VERSION+' '+title})
}
chrome.action.onClicked.addListener(async tab=>{
  try {
    if(new URL(tab.url).origin!==origin) throw Error()
    const [{result}]=await chrome.scripting.executeScript({target:{tabId:tab.id},files:['listen.js']})
    if(result==='missing') return badge(tab.id,'!','请先进入公众号私信页')
    if(result==='init') return badge(tab.id,'INIT','请打开一次含有图片的对话')
    await badge(tab.id,result?'041':'',result?'已开启，补存已加载图片并监听新消息，点击停止':'已停止，点击重新开启')
  } catch { await badge(tab.id,'!','请在微信公众平台消息页点击') }
})
function format(data) {
  if(typeof data!=='string' || data.length<20 || data.length>14000000 ||
     data.length%4 || /[^A-Za-z0-9+/]/.test(data.slice(0,-2))) return
  try {
    const head=atob(data.slice(0,24))
    const end=atob(data.slice(-4))
    if(/^GIF8[79]a/.test(head) && end.endsWith(';')) return ['gif','gif']
    if(head.startsWith('\x89PNG\r\n\x1a\n') && head.slice(12,16)==='IHDR') return ['png','png']
    if(head.startsWith('\xff\xd8\xff')) return ['jpeg','jpg']
    if(head.startsWith('RIFF') && head.slice(8,16).match(/^WEBPVP8[ LX]/)) return ['webp','webp']
  } catch {}
}
async function write(msg,[mime,ext]) {
  if(await exists(msg.mid)) return {ok:true,duplicate:true}
  let id
  try {
    id=await chrome.downloads.download({
      url:'data:image/'+mime+';base64,'+msg.data,
      filename:'WeChat-GIF/'+msg.mid+'.'+ext,
      saveAs:false,conflictAction:'uniquify'
    })
  } catch(e) {
    return {error:/invalid url|url too long/i.test(e.message)?'URL':'SAVE'}
  }
  for(let i=0;i<45;i++) {
    const [item]=await chrome.downloads.search({id})
    if(item?.state==='complete') {
      await remember(msg.mid)
      return {ok:true}
    }
    if(item?.state==='interrupted') return {error:'FAIL',detail:item.error||'UNKNOWN'}
    await new Promise(resolve=>setTimeout(resolve,500))
  }
  return {error:'WAIT'}
}
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(!sender.tab || sender.frameId!==0 || sender.origin!==origin) return
  const id=sender.tab.id
  if(msg.versionCheck){reply({version:VERSION});return}
  if(msg.status) {
    badge(id,msg.status,msg.title)
    reply({})
    return
  }
  if(!/^\d{1,20}$/.test(msg.mid)) return
  if(msg.check) {
    exists(msg.mid).then(value=>reply({exists:value}),()=>reply({error:'HIST'}))
    return true
  }
  const kind=format(msg.data)
  if(!kind){reply({error:'IMG'});return}
  if(!active.has(msg.mid)){
    const task=write(msg,kind).catch(()=>({error:'HIST'})).finally(()=>active.delete(msg.mid))
    active.set(msg.mid,task)
  }
  active.get(msg.mid).then(result=>{
    if(result.ok && !result.duplicate) badge(id,'OK','已保存 '+kind[1]+'，继续监听中')
    reply(result)
  })
  return true
})
