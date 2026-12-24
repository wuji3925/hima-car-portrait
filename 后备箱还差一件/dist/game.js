import * as ui from './ui.js'
import {journey,places,today,dayCode} from './trips.js'
import {profile,invite,unlocked,resumeLevel,loadPath,saved} from './player.js'
import {starsFor,pieces} from './engine.js'
import {drive} from './board.js'
import {sound,unlock,toggle} from './foley.js'

const $=sel=>document.querySelector(sel)
const safe=$('#safe'), screen=$('#screen'), popup=$('#popup'), toast=$('#toast')
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
const cache={}
let session,level,rival=0,guest=false,page=0,dialog='',previousFocus
let toastTimer=0,carTimer=0,carAnim=0,carPos=0,carBusy=false
let result=null,sharing=null
const loader=$('#loader')
let loading=false, retry=null
function scale() {
  const {width:w,height:h}=safe.getBoundingClientRect()
  const unit=Math.min(w/390,h/650,1.6)
  document.documentElement.style.fontSize=unit+'px'
  document.body.classList.toggle('short',h/unit<728)
  document.body.classList.toggle('wide',w/h>.78)
  session?.stop()
}
scale()
if('ResizeObserver' in window) new ResizeObserver(scale).observe(safe)
window.addEventListener('resize',scale)
window.addEventListener('blur',()=>session?.stop())
window.addEventListener('pointerdown',unlock,{passive:true,capture:true})
window.addEventListener('keydown',unlock,{passive:true,capture:true})
function say(str) {
  clearTimeout(toastTimer)
  toast.textContent=str
  toast.hidden=false
  toastTimer=setTimeout(()=>toast.hidden=true,1960)
}
function preload(n) {
  if(!cache[n]){
    const img=new Image()
    img.decoding='async'
    img.src='art/'+n+'.webp'
    cache[n]=img
  }
  return cache[n]
}
async function decoded(name) {
  const image=preload(name)
  try {
    await image.decode()
  } catch {
    if (image.naturalWidth && image.complete) return
    if (!image.decode) {
      if (image.complete && !image.naturalWidth) { delete cache[name]; throw new Error(name) }
      await new Promise((resolve,reject)=>{
        image.addEventListener('load',resolve,{once:true})
        image.addEventListener('error',reject,{once:true})
      })
      return
    }
    if (cache[name]===image) delete cache[name]
    throw new Error(name)
  }
}
function essentials(l) {
  return ['trunk','haima','star','hint','hand',places[l.chapter][1],pieces[l.goal][0],...l.bags.map(n=>pieces[n][0])]
}
function warm(l) {
  for (const src of essentials(l)) preload(src)
}
async function prepare(l) {
  const prepareImages=Promise.all(essentials(l).map(decoded))
  let stop
  try {
    await Promise.race([prepareImages,new Promise((_,fail)=>{stop=setTimeout(()=>fail(new Error('timeout')),14000)})])
  } finally { clearTimeout(stop) }
}
function loadCar() {
  const all=[]
  for(let i=0;i<=16;i++) all.push(preload('g9-'+i).decode().catch(()=>{}))
  return Promise.all(all)
}
function setCar(i) {
  const img=screen.querySelector('.vehicle')
  if(!img)return
  const a=preload('g9-'+i)
  if(a.naturalWidth)img.src=a.src
  carPos=i
}
function openLid(auto=false) {
  const car=screen.querySelector('.car')
  if (!car||carBusy)return
  clearTimeout(carTimer)
  if(!auto){
    sound('click')
    if(!cache['g9-1'])loadCar()
  }
  const open=carPos<8
  car.setAttribute('aria-label',open?'关上享界 G9 的尾门':'打开享界 G9 的尾门')
  if(reduced.matches||!cache['g9-1']?.naturalWidth){
    decoded(open?'g9-16':'g9-0').then(()=>{if(car.isConnected)setCar(open?16:0)}).catch(()=>say('图片还没加载好'))
    return
  }
  carBusy=true
  const start=performance.now()
  function frame(t) {
    if(!car.isConnected)return
    const v=Math.min(1,(t-start)/(open?760:620))
    setCar(Math.max(0,Math.min(16,Math.floor((open?v:1-v)*16))))
    if(v<1)carAnim=requestAnimationFrame(frame)
    else{
      carBusy=false
      if(!auto)sound('snap')
      if(open)sparkles(car)
    }
  }
  carAnim=requestAnimationFrame(frame)
}
function sparkles(el) {
  if (reduced.matches || !el)return
  for(const [x,y,t] of [[64,24,160],[34,45,0],[79,31,300],[18,48,360],[63,69,205]]){
    const a=document.createElement('i')
    a.className='sparkle'
    a.style.cssText=`left:${x}%;top:${y}%;animation-delay:${t}ms`
    a.innerHTML=ui.icon('glint')
    el.append(a)
    setTimeout(()=>a.remove(),1350)
  }
}
function confetti() {
  if(reduced.matches)return
  const wrap=$('#effects')
  for(let i=0;i<42;i++) {
    const item=document.createElement('i')
    const r=Math.random()
    item.style.cssText=`left:${(r*108)-4}%;background:${['#ff6150','#ffdf2e','#66e7d0','#fff2b0','#58a2fc'][i%5]};--dx:${Math.random()*116-58}rem;--rot:${Math.random()*690-345}deg;animation-duration:${1.35+Math.random()}s;animation-delay:${Math.random()*.62}s`
    wrap.append(item)
    setTimeout(()=>item.remove(),3200)
  }
}
function modal(view,html) {
  session?.stop()
  if(popup.hidden)previousFocus=document.activeElement
  popup.hidden=false
  screen.inert=true
  dialog=view
  popup.dataset.panel=view
  popup.innerHTML=html
  const pane=popup.firstElementChild
  pane.setAttribute('role','dialog')
  pane.setAttribute('aria-modal','true')
  pane.setAttribute('aria-label',pane.querySelector('h2')?.textContent||'游戏')
  pane.tabIndex=-1
  pane.focus({preventScroll:true})
}
function close() {
  dialog=''
  popup.hidden=true
  popup.replaceChildren()
  screen.inert=false
  previousFocus?.focus?.({preventScroll:true})
  previousFocus=null
}
function show(view,chapter,html) {
  close()
  clearTimeout(toastTimer)
  clearTimeout(carTimer)
  cancelAnimationFrame(carAnim)
  carBusy=false
  toast.hidden=true
  $('#effects').replaceChildren()
  session?.destroy()
  session=null
  result=null
  sharing=null
  const name=places[chapter][1]
  const bg=$('#scenery')
  if(bg.dataset.name!==name) {
    bg.dataset.name=name
    bg.src='art/'+name+'.webp'
  }
  document.body.dataset.theme=name
  document.body.dataset.page=view
  screen.dataset.view=view
  screen.innerHTML=html
}
function home() {
  guest=false
  rival=0
  level=null
  show('home',0,ui.welcome())
  carPos=0
  const car=$('.vehicle')
  if (!navigator.connection?.saveData)warm(resumeLevel())
  const wasReady=cache['g9-16']?.naturalWidth
  const showOpen=()=>{if(car.isConnected&&!carBusy)setCar(16)}
  decoded('g9-16').then(()=>{
    if(!car.isConnected)return
    if(wasReady||reduced.matches||navigator.connection?.saveData)showOpen()
    if(navigator.connection?.saveData)return
    loadCar().then(()=>{
      if(car.isConnected&&!carBusy&&carPos===0)carTimer=setTimeout(()=>{if(carPos===0)openLid(true)},540)
    })
  }).catch(()=>{})
  if(!saved)say('本次可以玩，浏览器未开启存档')
}
function map(at) {
  page=(at+places.length)%places.length
  show('map',page,ui.atlas(page))
}
async function play(l,{challenge=false,vs=0,again=false}={}) {
  if(loading)return
  loading=true
  retry=null
  loader.hidden=true
  loader.classList.remove('failed')
  const timer=setTimeout(()=>{loader.hidden=false},160)
  try {
    await prepare(l)
    loader.hidden=true
  } catch {
    retry=()=>play(l,{challenge,vs,again})
    loader.classList.add('failed')
    loader.hidden=false
    return
  } finally {
    clearTimeout(timer)
    loading=false
  }
  guest=challenge
  rival=vs
  level=l
  const path=guest||again?'':loadPath(l)
  const best=guest?0:profile.best[l.id]
  show('game',l.chapter,ui.boardView(l,rival,guest))
  session=drive({level:l,history:path,guest,say,done(run){
    const count=starsFor(run.length,l.min)
    result={l,run,modal:ui.results(l,run.length,count,vs,guest,!!best&&run.length<best)}
    modal('result',result.modal)
    sound('end')
    confetti()
    if(!saved)say('本次成绩未能存到浏览器里')
  }})
  if(!guest&&!l.day&&journey[l.id+1]&&!navigator.connection?.saveData)warm(journey[l.id+1])
}
async function share() {
  const r=result
  if(!r)return
  try {
    const pack=await import('./share.js')
    if(r!==result||dialog!=='result')return
    $('#effects').replaceChildren()
    const card=pack.card(r.l,r.run,say)
    sharing=card
    modal('share',card.html)
    await card.draw(popup.querySelector('.poster'))
  } catch { say('海报加载失败，可以复制链接') }
}
function doAction(act,el) {
  if(loading)return
  if(!loader.hidden){
    if(act==='retry')retry?.()
    if(act==='quit-load'){loader.hidden=true;home()}
    return
  }
  if(act==='audio'){
    toggle()
    el.outerHTML=ui.speaker()
    return
  }
  if(session?.won&&!dialog)return
  if(act!=='car')sound('click')
  switch(act){
    case 'home':home();break
    case 'car':openLid();break
    case 'start':play(resumeLevel());break
    case 'daily':play(today());break
    case 'map':map(level && !guest&&!level.day ? level.chapter:unlocked()/6|0);break
    case 'prev':map(page-1);break
    case 'more':map(page+1);break
    case 'level': {
      const id=Number(el.dataset.id)
      if(id>unlocked())say('先装好第 '+(unlocked()+1)+' 关的行李')
      else if(journey[id])play(journey[id])
      break
    }
    case 'help':modal('help',ui.help(level||journey[0],!!session));break
    case 'close':
      if(dialog==='share'&&result)modal('result',result.modal)
      else if(dialog==='result')home()
      else close()
      break
    case 'undo':session?.undo();break
    case 'reset':session?.reset();break
    case 'hint':session?.hint();break
    case 'again':play(level,{challenge:guest,vs:rival,again:true});break
    case 'next':
      if(guest)play(resumeLevel())
      else if(level.day)home()
      else if(level.id===journey.length-1)map(level.chapter)
      else play(journey[level.id+1])
      break
    case 'share':share();break
    case 'copy':sharing?.copy();break
    case 'send':sharing?.send();break
  }
}
document.addEventListener('click',e=>{
  const el=e.target.closest('button[data-act]')
  if(el && !el.disabled && (!dialog || popup.contains(el) || loader.contains(el))) doAction(el.dataset.act,el)
  else if(e.target===popup && dialog==='help')close()
})
document.addEventListener('keydown',e=>{
  if(!loader.hidden||loading)return
  if(e.key==='Escape'){
    if(dialog)doAction('close')
    else if(screen.dataset.view!=='home')home()
  }
  if(dialog&&e.key==='Tab'){
    const list=[...popup.querySelectorAll('button:not([disabled])')]
    if(!list.length)return
    const pos=list.indexOf(document.activeElement)
    e.preventDefault()
    list[(pos+(e.shiftKey?-1:1)+list.length)%list.length].focus()
  }
})
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)session?.stop()
  else if(screen.dataset.view==='home' && !dialog && dayCode()!==activeDate){
    activeDate=dayCode()
    home()
  }
})
let activeDate=dayCode()
const challenge=invite(location.href)
if(challenge){
  play(challenge.level,{challenge:true,vs:challenge.rival})
  if(location.search)try {history.replaceState(null,'',location.pathname)} catch {}
} else home()
