const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const files=JSON.parse(fs.readFileSync(0,'utf8'))
const origin='https://mp.weixin.qq.com', window={}
window.top=window
const messages=[], listeners=[], native=[]
let delay,tick,now=Date.parse("2026-12-28T10:00:00+08:00"),login=false,mounted=false,draws=0,refreshed=0
const location={origin,pathname:'/cgi-bin/message',href:origin+'/cgi-bin/message'}
const visible={getClientRects:()=>[1]}
const img={...visible,complete:true,naturalWidth:180,naturalHeight:180,src:origin+'/qr'}
const box={...visible,innerText:'微信扫一扫',querySelector:()=>img,
  querySelectorAll:()=>[{...visible,innerText:'点击刷新',click(){refreshed++}}]}
const document={
  querySelectorAll:q=>login && q.startsWith('.login__')?[box]:[],
  querySelector:q=>q.includes('list_type')?mounted&&!login:box,
  createElement(tag){
    assert.equal(tag,'canvas')
    return {getContext:()=>({drawImage(source){assert.equal(source,img);draws++}}),
      toDataURL(){assert.equal(this.width,180);return 'data:image/png;base64,example'}}
  }
}
const sender={id:'local',tab:{id:1},frameId:0,origin,url:origin+'/'}
let connect
const chrome={alarms:{onAlarm:{addListener(){}},get:async()=>({})},runtime:{id:'local',onMessage:{addListener:f=>listeners.push(f)},
  onConnect:{addListener:f=>{connect=f}},
  sendNativeMessage(host,msg,reply){
    assert.equal(host,'org.wechatnext.login')
    native.push(msg)
    reply({action:({login:'ready',qr:'sent'})[msg.kind]||'ok'})
  },
  connect({name}){
    let receive,respond
    connect({name,sender,onMessage:{addListener:f=>{receive=f}},postMessage:r=>respond(r)})
    return {disconnect(){},onDisconnect:{addListener(){}},onMessage:{addListener:f=>{respond=f}},
      postMessage(msg){messages.push(msg);receive(msg)}}
  }}}
const entry=JSON.parse(files['extension/manifest.json']).background.service_worker
assert.match(entry,/^worker-[a-f0-9]{12}\.js$/)
vm.runInNewContext(files['extension/'+entry],{chrome,URL})
for(const source of [{...sender,frameId:1},{...sender,origin:'https://other.invalid'},sender]){
  let receive
  connect({name:'wechat-login-v1',sender:source,onMessage:{addListener:f=>{receive=f}},postMessage(){}})
  receive?.({loginEvent:'qr',png:'example'})
}
assert.equal(native.length,1)
native.length=0
let status=401,fetches=0
const context={window,location,document,chrome,URL,AbortSignal,setTimeout(f,ms){if(f.name==="tick"){tick=f;delay=ms;return}return setTimeout(f,ms)},clearTimeout,
  getComputedStyle:()=>({}),Date:{now:()=>now},setInterval:f=>{tick=f},
  fetch:async()=>{fetches++;if(!status)throw Error();return {status}}}
vm.runInNewContext(files['extension/login.js'],context)
async function run(){
  await new Promise(resolve=>setImmediate(resolve))
  async function step(){now+=60000;await tick()}
  assert.equal(messages[0].loginEvent,'page')
  assert(!messages.some(m=>m.loginEvent==='online'))
  assert.equal(delay,60000)
  status=0;now+=300000;await tick()
  mounted=true;now+=5000;await tick()
  assert.equal(messages.at(-1).loginEvent,'online')
  const before=fetches
  context.wechatInboxSuccessAt=now+60000
  await step()
  assert.equal(fetches,before)
  status=401;await step()
  assert.equal(fetches,before)
  now+=300000;await tick()
  assert(!messages.some(m=>m.loginEvent==='expired'))
  now+=300000;await tick()
  assert.equal(messages.at(-1).loginEvent,'expired')
  login=true;location.pathname='/'
  await step()
  assert.equal(delay,10000)
  now+=delay;await tick()
  assert.equal(messages.filter(m=>m.loginEvent==='qr').length,1)
  assert.deepEqual(native.map(m=>m.kind),messages.map(m=>m.loginEvent))
  assert.equal(draws,2)
  box.innerText='扫码成功';await step()
  box.innerText='二维码已过期';await step()
  assert.equal(refreshed,1)
  assert.equal(draws,2)
}
run().catch(e=>{console.error(e);process.exitCode=1})
