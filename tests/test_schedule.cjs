const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const scheduler={}
vm.runInNewContext(fs.readFileSync('cloud/schedule.js','utf8'),scheduler)
const stamp=t=>Date.parse('2026-12-'+t+':00+08:00')
const seconds={list:30,poll:30,refresh:180,login:60,probe:300,health:60,qr:10}
for(const [task,n] of Object.entries(seconds)){
  const due=t=>scheduler.wxNext(stamp(t),task)
  for(const t of ['25T09:30','28T12:00','29T18:00']) assert.equal(due(t)-stamp(t),n*1000)
  for(const t of ['25T19:00','26T10:00','27T09:00','28T01:00']) assert.equal(due(t)-stamp(t),3600000)
  assert.equal(due('28T09:20'),stamp('28T09:30'))
  assert.equal(due('25T09:29'),stamp('25T09:30'))
  const end=stamp('25T19:00')
  assert.equal(scheduler.wxNext(end-1000,task),end+3600000)
}
console.log('PASS: all seven intervals, weekend, opening and closing boundaries')
