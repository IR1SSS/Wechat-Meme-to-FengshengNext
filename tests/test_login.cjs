const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const files=JSON.parse(fs.readFileSync(0,'utf8'))
const origin='https://mp.weixin.qq.com', window={}
window.top=window
const messages=[], listeners=[], native=[]
let tick,now=0,login=false,mounted=false,draws=0,refreshed=0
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
const chrome={runtime:{id:'local',onMessage:{addListener:f=>listeners.push(f)},
  sendNativeMessage:async(host,msg)=>{native.push(msg);return {action:'sent'}},
  sendMessage:async msg=>{messages.push(msg);return {action:({login:'ready',qr:'sent'})[msg.loginEvent]||'ok'}}}}
vm.runInNewContext(files['extension/worker.js'],{chrome,URL})
const sender={id:'local',tab:{id:1},frameId:0,origin,url:origin+'/'}
for(const source of [{...sender,frameId:1},{...sender,origin:'https://other.invalid'},sender]){
  for(const f of listeners) f({loginEvent:'qr',png:'example'},source,()=>{})
}
assert.equal(native.length,1)
let status=401
vm.runInNewContext(files['extension/login.js'],{window,location,document,chrome,URL,AbortSignal,
  getComputedStyle:()=>({}),Date:{now:()=>now},setInterval:f=>{tick=f},
  fetch:async()=>{if(!status)throw Error();return {status}}})
async function run(){
  await new Promise(resolve=>setImmediate(resolve))
  async function step(){now+=60000;await tick()}
  assert.equal(messages[0].loginEvent,'page')
  assert(!messages.some(m=>m.loginEvent==='online'))
  status=0;await step()
  mounted=true;now+=5000;await tick()
  assert.equal(messages.at(-1).loginEvent,'online')
  status=401;await step()
  assert(!messages.some(m=>m.loginEvent==='expired'))
  await step()
  assert.equal(messages.at(-1).loginEvent,'expired')
  login=true;location.pathname='/'
  await step();await step()
  assert.equal(messages.filter(m=>m.loginEvent==='qr').length,1)
  assert.equal(draws,2)
  box.innerText='扫码成功';await step()
  box.innerText='二维码已过期';await step()
  assert.equal(refreshed,1)
  assert.equal(draws,2)
}
run().catch(e=>{console.error(e);process.exitCode=1})
