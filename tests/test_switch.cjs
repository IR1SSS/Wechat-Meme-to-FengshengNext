const vm=require('node:vm'), fs=require('node:fs'), assert=require('node:assert/strict')
const src=fs.readFileSync('cloud/extension/listen.js','utf8')
const root='https://mp.weixin.qq.com'
let now=Date.parse("2026-12-28T10:00:00+08:00"),tick=()=>{},click,pause,selected=0,removed=false,scanCount=0
const calls=[]
const rows=[0,1,2,3].map(n=>({
 isConnected:true, classList:{contains:()=>selected===n},
 getClientRects:()=>[{}],time:1,
 querySelector(q){
   if(q==='.user-info__name')return {textContent:'user'+n}
   if(q==='.user-info__time')return {textContent:this.time}
   if(q==='.user-msg-image.in-msg-user')return n!==2
 },
 click(){calls.push(n);selected=n}
}))
const draft={isContentEditable:true,textContent:'',getClientRects:()=>[1],querySelector:()=>null}
const modal={getClientRects:()=>[]}
const doc={body:{appendChild(){}},createElement:()=>({style:{},addEventListener(t,f){click=f},remove(){removed=true}}),
 querySelector:()=>null,querySelectorAll:q=>q==='.msg-user-item'?rows:q==='imgs'?[{mid:String(selected)}]:q.startsWith('.msg-sender')?[draft]:[modal],
 addEventListener(t,f){if(t==='pointerdown')pause=f}}
const settings={}
vm.runInNewContext(fs.readFileSync('cloud/schedule.js','utf8'),settings)
const wxNext=settings.wxNext
const ctrl=new AbortController()
vm.runInNewContext(src.slice(src.indexOf('  function installSwitcher'),src.indexOf('  return sample?')),{
 document:doc,ctrl,getComputedStyle:()=>({}),MutationObserver:class{observe(){}disconnect(){}},Date:{now:()=>now},
 stopped:()=>false,location:{href:root},page:root,busy:new Set(),selector:'imgs',identify:x=>x,
 wxNext,setTimeout(f){tick=f},clearTimeout(){},scan(){scanCount++}
})
tick();click({isTrusted:false});assert.equal(calls.length,0)
click({isTrusted:true});assert.deepEqual(calls,[1])
for(let i=0;i<12;i++){now+=1000;tick()}
assert.deepEqual(calls,[1,3])
pause({isTrusted:true});rows[0].time=2;now+=5000;tick();assert.deepEqual(calls,[1,3])
doc.activeElement=draft;draft.textContent='draft';now+=16000;tick();assert.deepEqual(calls,[1,3])
draft.textContent='\u200b';modal.getClientRects=()=>[1];tick();assert.deepEqual(calls,[1,3])
modal.getClientRects=()=>[];tick();assert.deepEqual(calls,[1,3,0])
click({isTrusted:true});rows[1].time=3;now+=30000;tick();assert.equal(calls.length,3)
ctrl.abort();assert(removed);assert(scanCount>0)
console.log('PASS: opt-in, multiple image chats, skip text, no idle repeat, pause, stop')

let filter='全部',changes=[], count=0
const tabs=['全部','未读','全部已读'].map(textContent=>({
 textContent,getClientRects:()=>[{}],
 classList:{contains:()=>filter===textContent},
 click(){filter=textContent;changes.push(filter)}
}))
doc.querySelector=q=>q==='.recent_main_con .left_con'?{querySelectorAll:()=>tabs,getAttribute:()=>count}:null
const ctrl2=new AbortController()
vm.runInNewContext(src.slice(src.indexOf('  function installSwitcher'),src.indexOf('  return sample?')),{
 document:doc,ctrl:ctrl2,getComputedStyle:()=>({}),MutationObserver:class{observe(){}disconnect(){}},Date:{now:()=>now},
 stopped:()=>false,location:{href:root},page:root,busy:new Set(),selector:'imgs',identify:x=>x,
 wxNext,setTimeout(f){tick=f},clearTimeout(){},scan(){scanCount++}
})
const advance=n=>{while(n--){now+=1000;tick()}}
click({isTrusted:true})
advance(179)
assert.deepEqual(changes,[])
doc.activeElement=draft;draft.textContent='draft'
advance(3)
assert.deepEqual(changes,[])
draft.textContent=''
advance(1)
assert.deepEqual(changes,['未读'])
const before=calls.length
rows.push({...rows[1],querySelector(q){return q==='.user-info__name'?{textContent:'new'}:rows[1].querySelector(q)},click(){calls.push(4);selected=4}})
advance(2)
assert.deepEqual(changes,['未读','全部'])
assert.equal(calls.length,before)
advance(4)
assert.equal(calls.at(-1),4)
advance(10)
filter='未读'
advance(180)
assert.deepEqual(changes,['未读','全部','全部','未读'])
count=1
advance(1)
assert.equal(changes.length,4)
advance(163)
assert.equal(filter,'全部')
click({isTrusted:true})
assert.equal(filter,'未读')
ctrl2.abort()
console.log('PASS: both filters restored, draft pause, new contact, no early refresh and cancellation')
