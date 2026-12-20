const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const files = []
const origin='https://mp.weixin.qq.com'
const url=id=>({src:origin+'/cgi-bin/getimgdata?msgid='+id})
const imgs=[url(10),url(9)]
const row = id => "msg_items: '" + JSON.stringify(JSON.stringify({msg_item:[{id,type:47}]})).slice(1,-1) + "'"
const doc=row(20)
let skippedFetches=0, downloadCount=0
let poll
let next=row(30)
let watch, onMessage, errors=0
const saved=new Map(), samples=new Map()
const sharp=require('sharp')
const chrome={
 action:{onClicked:{addListener(){}},setBadgeBackgroundColor(){},setBadgeText(a){if(a.text==='AUTH') errors++},setTitle(){}},
 downloads:{async search(q){
   if(q.query || q.filenameRegex) return [{filename:'C:\\Downloads\\WeChat-GIF\\9 (1).gif',exists:true,state:'complete',byExtensionId:'older'}]
   return [{state:"complete"}]
 },async download({url,filename}){
   downloadCount++
   const ext=path.extname(filename).slice(1)
   assert(url.startsWith('data:image/'+(ext==='jpg'?'jpeg':ext)+';base64,'))
   assert(!saved.has(filename))
   saved.set(filename,Buffer.from(url.split(',')[1],'base64'))
   return saved.size
 }},
 runtime:{id:"local",onMessage:{addListener(fn){onMessage=fn}},sendMessage(msg){
   return new Promise(resolve=>{if(!onMessage(msg,{tab:{id:1},origin,frameId:0},resolve)) resolve()})
 }}
}
vm.runInNewContext(fs.readFileSync('cloud/extension/worker.js','utf8'),{chrome,atob})
const env=vm.createContext({
 chrome,location:{origin,href:origin+'/'},URL,Blob,AbortController,AbortSignal,setTimeout:(fn,ms)=>ms>=15000?(poll=fn,0):setTimeout(fn,ms),clearTimeout,btoa,
 document:{scripts:[{textContent:doc}],querySelector:()=>true,querySelectorAll:()=>imgs},
 MutationObserver:class {constructor(cb){watch=cb}observe(){}disconnect(){}},
 async fetch(link,opt){
   if(link===origin+'/') return new Response(next,{headers:{'content-type':'text/html'}})
   if(new URL(link).searchParams.get('msgid')==='30') return new Response(files[0])
   const id=Number(new URL(link).searchParams.get('msgid'))
   assert.equal(opt.mode,'same-origin')
   if(id===9) skippedFetches++
   if(id===20) return new Response('<html>login</html>',{headers:{'Content-Type':'text/html'}})
   if(samples.has(id)) return new Response(samples.get(id))
   if(id===21) return new Response('jpeg')
   return new Response(files[id-11])
 }
})
function addRow(id,type,escaped=false) {
 const obj=JSON.stringify({msg_item:[{id,type}]})
 const raw=JSON.stringify(obj).slice(1,-1)
 next+="msg_items: '"+(escaped?raw.replaceAll(String.fromCharCode(92,34),'\\x22'):raw)+"'"
}
const run=()=>vm.runInContext(fs.readFileSync('cloud/extension/listen.js','utf8'),env)
const delay=()=>new Promise(resolve=>setTimeout(resolve,850))
async function main(){
 for (let i=0;i<5;i++) {
   const frame = await sharp({create:{width:6+i,height:5,channels:3,background:'blue'}}).gif().toBuffer()
   files.push(frame)
 }
 samples.set(10,await sharp({create:{width:8,height:8,channels:3,background:'blue'}}).png().toBuffer())
 assert.equal(run(),"ready")
 await delay()
 assert.deepEqual(saved.get('WeChat-GIF/10.png'),samples.get(10))
 saved.delete('WeChat-GIF/10.png')
 imgs.push(...[11,12,13,14,15,15,20,21].map(url),{src:'https://example.org/cgi-bin/getimgdata?msgid=89'})
 watch();watch();await delay()
 assert.equal(saved.size,5)
 files.forEach((f,i)=>assert.deepEqual(saved.get('WeChat-GIF/'+(11+i)+'.gif'),f))
 assert.equal(errors,1)
 watch();await delay()
 assert.equal(saved.size,5)
 await poll();await delay()
 assert.equal(saved.size,6)
 assert(saved.has('WeChat-GIF/30.gif'))
 await poll();await delay()
 assert.equal(saved.size,6)
 const formats=['png','jpeg','webp','png']
 for (const [i,fmt] of formats.entries()){
   const id=31+i
   const blob=await sharp({create:{width:4,height:5,channels:3,background:'red'}}).toFormat(fmt).toBuffer()
   samples.set(id,blob)
   const data=JSON.stringify({msg_item:[{id,type:i===3?2:47}]})
   next+="msg_items: '"+JSON.stringify(data).slice(1,-1)+"'"
 }
 await poll();await delay()
 assert.equal(saved.size,10)
 for(const [i,ext] of ['png','jpg','webp','png'].entries()){
   assert.deepEqual(saved.get('WeChat-GIF/'+(31+i)+'.'+ext),samples.get(31+i))
 }
 imgs.push(url(31),url(34))
 watch();await poll();await delay()
 assert.equal(saved.size,10)
 samples.set(41,samples.get(31))
 samples.set(42,samples.get(32))
 addRow(41,1)
 addRow(42,47,true)
 await poll();await delay()
 imgs.push(url(41))
 watch();await delay()
 assert.deepEqual(saved.get('WeChat-GIF/41.png'),samples.get(41))
 assert.deepEqual(saved.get('WeChat-GIF/42.jpg'),samples.get(42))
 assert.equal(skippedFetches,0)
 const payload={mid:'1000',data:samples.get(10).toString('base64')}
 const original=chrome.downloads.download
 chrome.downloads.download=async()=>{throw Error('invalid URL')}
 assert.equal((await chrome.runtime.sendMessage(payload)).error,'URL')
 chrome.downloads.download=original
 const beforeParallel=downloadCount
 const parallel=await Promise.all([chrome.runtime.sendMessage(payload),chrome.runtime.sendMessage(payload)])
 assert(parallel.every(r=>r.ok))
 assert.equal(downloadCount,beforeParallel+1)
 const before=downloadCount
 const duplicate=await chrome.runtime.sendMessage({mid:'10',data:samples.get(10).toString('base64')})
 assert(duplicate.ok)
 assert.equal(downloadCount,before)
 assert.equal(run(),false)
 console.log('PASS: startup PNG, existing GIF skipped, late image and escaped list, 5/5 files byte-identical; PNG JPEG WebP and type 2 photo identical; repeats ignored')
}
main().catch(e=>{console.error(e.message.slice(0,100));process.exitCode=1})
