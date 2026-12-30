// Absolute deadlines in Beijing time. A transition to work always wakes the timer.
globalThis.wxNext = (now, task) => {
  const seconds={list:30,poll:30,refresh:180,login:60,probe:300,health:60,qr:10}
  const hour=3600000, day=24*hour
  const local=now+8*hour, index=Math.floor(local/day)
  const weekday=(index+3)%7 // Monday=0
  const start=index*day-8*hour
  const opens=start+9.5*hour, closes=start+19*hour
  if (weekday<5 && now>=opens && now<closes) {
    const due=now+seconds[task]*1000
    return due<closes ? due : closes+hour
  }
  const nextOpen=now<opens ? opens : opens+day
  const nextWeekday=now<opens ? weekday : (weekday+1)%7
  return nextWeekday<5 ? Math.min(nextOpen,now+hour) : now+hour
}
