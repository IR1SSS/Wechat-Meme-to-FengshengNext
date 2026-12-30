const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const files=JSON.parse(fs.readFileSync(0,'utf8'))
const manifest=JSON.parse(files['extension/manifest.json'])
const worker=files['extension/'+manifest.background.service_worker]
const origin='https://mp.weixin.qq.com'
assert.deepEqual(manifest.host_permissions,[origin+'/*'])
let now=Date.parse("2026-12-28T10:00:00+08:00"),check,alarm,alive=true,loads=0
const state={},logs=[]
const tab={id:10,url:origin+'/cgi-bin/message?token=example',status:'complete'}
const chrome={
  runtime:{onMessage:{addListener(){}},onConnect:{addListener(){}},
    sendNativeMessage(host,event,cb){logs.push(event.kind);cb()}},
  alarms:{onAlarm:{addListener:f=>{check=f}},get:async()=>alarm,create:(name,opts)=>{alarm={name,...opts}}},
  storage:{session:{get:async()=>state,set:async obj=>Object.assign(state,obj)}},
  tabs:{query:async()=>[tab],get:async()=>tab,reload:async id=>{assert.equal(id,10);loads++},
    sendMessage:async(id,msg)=>{assert(msg.inboxPing);if(!alive)throw Error('no receiver');return {alive:true}}}
}
const start=()=>vm.runInNewContext(worker,{chrome,URL,Date:{now:()=>now},setTimeout,clearTimeout})
async function run(){
  start()
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(alarm.when-now,60000)
  const step=async()=>{now+=60000;await check(alarm)}
  await step()
  alive=false;await step()
  alive=true;await step()
  alive=false;await step()
  assert.equal(loads,0)
  start();await step()
  assert.equal(loads,1)
  tab.status='loading';await step();await step()
  tab.status='complete';tab.url=origin+'/';await step();await step()
  assert.equal(loads,1)
  tab.url=origin+'/cgi-bin/message'
  for(let i=0;i<9;i++)await step()
  assert.equal(loads,3)
  assert.deepEqual(logs,['tab_reload','tab_reload','tab_reload','tab_limit'])
  assert(!JSON.stringify(state).includes('token'))
  now+=1800000;await step();await step()
  assert.equal(loads,4)
  now=Date.parse('2026-12-28T20:00:00+08:00')
  await check(alarm)
  assert.equal(alarm.when-now,3600000)
  now=alarm.when
  await check(alarm)
  assert.equal(loads,5)
}
run().catch(e=>{console.error(e);process.exitCode=1})
