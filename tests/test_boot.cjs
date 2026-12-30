const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const files=JSON.parse(fs.readFileSync(0,'utf8'))
const manifest=JSON.parse(files['extension/manifest.json'])
assert.deepEqual(manifest.permissions,['downloads','nativeMessaging','alarms','storage'])
assert.deepEqual(manifest.content_scripts[0].matches,['https://mp.weixin.qq.com/cgi-bin/message*'])
const source=files['extension/boot.js']
const origin='https://mp.weixin.qq.com'
const now=Date.parse("2026-12-28T10:00:00+08:00")
let clicks=0,periodic,ready=false,button,waited=false
const row={getClientRects:()=>[{}],classList:{contains:()=>false},isConnected:true,
querySelector(q){if(q==='.user-info__name')return {textContent:'test'}; if(q==='.user-msg-image.in-msg-user')return {}},
click(){clicks++}}
const document={
  body:{appendChild(node){button=node}},scripts:[],
  querySelector(q){return ready && q.startsWith('.recent_main_con .left_con .list_type') || ready&&q.includes('.msg-user-item')},
  querySelectorAll(q){return q==='.msg-user-item'?[row]:[]},addEventListener(){},
  createElement(){return {style:{},addEventListener(){},remove(){}}}
}
const window={};window.top=window
let ping
const chrome={runtime:{id:'local',onMessage:{addListener:f=>{ping=f}}}}
const env=vm.createContext({document,window,chrome,Date:{now:()=>now},location:{origin,href:origin+'/cgi-bin/message'},AbortController,URL,
  setInterval(f,ms){if(ms===1500) periodic=f;return ms},clearInterval(){},
  setTimeout(f,ms){if(ms===30000)waited=true},clearTimeout(){},MutationObserver:class{observe(){}disconnect(){}}})
vm.runInContext(source,env)
let alive=false
ping({inboxPing:true},{id:'local'},response=>{alive=response.alive})
assert(alive)
assert.equal(clicks,0)
ready=true
periodic()
assert(button&&waited)
assert.equal(clicks,1)
periodic()
assert.equal(clicks,1)
env.stopWeChatGif()
console.log('PASS: waits for inbox, auto-starts once, activates switcher, stops cleanly')
let route,redirect
const a=(href,textContent)=>({href,textContent,getClientRects:()=>[1]})
vm.runInNewContext(files['extension/home.js'],{
 window,URL,location:{origin,href:origin+'/cgi-bin/home',pathname:'/cgi-bin/home',assign(url){redirect=url}},
 document:{querySelectorAll:()=>[a('https://other.invalid/cgi-bin/message','私信'),a('/cgi-bin/message','私信')]},
 setInterval(cb){route=cb},clearInterval(){}
})
route()
assert.equal(redirect,origin+'/cgi-bin/message')
console.log('PASS: home navigation only follows the matching WeChat link')
