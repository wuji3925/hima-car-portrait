import {pieces, directions, way, puzzle, encode, decode} from './engine.js'
import {art, icon} from './ui.js'
import {profile,record} from './player.js'
import {sound} from './foley.js'

const cssPos = (pos,w=1,h=1) =>
  `left:${pos%5*20}%;top:${(pos/5|0)*25}%;width:${w*20}%;height:${h*25}%`
const vector = d => d===5?[0,1]:d===-5?[0,-1]:[d,0]
const arrow = d => icon('arrow','dir d'+directions.indexOf(d))
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches
export function drive({level,history,guest,done,say}) {
  const game=puzzle(level)
  const grid=document.querySelector('#grid')
  const moveEl=document.querySelector('#moves')
  const guide=grid.querySelector('#guide')
  const message=document.querySelector('.live')
  const target=document.querySelector('.target')
  const frame=document.querySelector('.trunk')
  const undoBtn=document.querySelector('[data-act="undo"]')
  const resetBtn=document.querySelector('[data-act="reset"]')
  let b=game.replay(history)||level.start.slice()
  let path=history, selected=-1, drag=null, complete=false, guidance=false
  let tutorial=0, notices=0, winTimer=0
  let manual=!profile.intro && !path
  let lastPlan=null
  const tiles=level.bags.map((id,i)=>{
    const [src,w,h,label]=pieces[id]
    const tag=document.createElement('button')
    tag.className='piece'
    tag.dataset.tile=i
    tag.setAttribute('aria-label',label+'，宽'+w+'格高'+h+'格')
    tag.innerHTML=art(src)
    tag.style.cssText=cssPos(b[i],w,h)
    grid.append(tag)
    return tag
  })
  function render() {
    for(let i=0;i<tiles.length;i++){
      const el=tiles[i]
      el.style.left=b[i]%5*20+'%'
      el.style.top=(b[i]/5|0)*25+'%'
      el.classList.remove('picked','point','grip')
      el.style.transform=''
    }
    moveEl.textContent=path.length
    undoBtn.disabled=!path||complete
    resetBtn.disabled=!path||complete
    if (!guest) record(level,path,complete)
  }
  function clear() {
    clearTimeout(tutorial)
    clearTimeout(notices)
    guide.replaceChildren()
    message.textContent=''
    selected=-1
    guidance=false
    tiles.forEach(t=>t.classList.remove('picked','point'))
  }
  function tell(str,delay=1400) {
    clearTimeout(notices)
    message.textContent=str
    if(delay)notices=setTimeout(()=>message.textContent='',delay)
  }
  function arrows(i,dirs) {
    clear()
    selected=i
    tiles[i].classList.add('picked')
    for(const d of dirs) {
      const spots=game.entering(b,i,d)
      const vertical=Math.abs(d)===5
      const btn=document.createElement('button')
      btn.className='choice'
      btn.dataset.dir=d
      btn.setAttribute('aria-label','向'+way[directions.indexOf(d)]+'移一格')
      btn.style.cssText=cssPos(spots[0],vertical?spots.length:1,vertical?1:spots.length)
      btn.innerHTML=arrow(d)
      guide.append(btn)
    }
  }
  function point(tutorial=false) {
    if(complete || drag)return
    clear()
    const plan=lastPlan||(lastPlan=game.plan(b))
    if(!plan){say('可以撤销一步，再试试');return}
    const [i,d]=decode(plan[0])
    arrows(i,[d])
    guidance=true
    const [dx,dy]=vector(d)
    const [,w,h,label]=pieces[level.bags[i]]
    tiles[i].classList.add('point')
    const x=(b[i]%5+w/2)*20, y=((b[i]/5|0)+h/2)*25
    guide.insertAdjacentHTML('beforeend',`<div class="finger" style="left:${x}%;top:${y}%;--x:${dx*46}rem;--y:${dy*46}rem">${art('hand')}</div>`)
    tell(tutorial?'把'+label+'往'+way[directions.indexOf(d)]+'滑一格':label+'往'+way[directions.indexOf(d)]+'挪一格',0)
  }
  function intro() {
    if(manual) tutorial=setTimeout(()=>{if(!document.querySelector('#popup:not([hidden])'))point(true)},820)
  }
  function bump(i) {
    sound('bump')
    if(!reduced())tiles[i]?.animate([{translate:'0'},{translate:'-4px'},{translate:'4px'},{translate:'-2px'},{translate:'0'}],{duration:194})
    tell('这个方向挪不动')
    if (manual) tutorial=setTimeout(()=>point(true),1620)
  }
  function fill(pos) {
    const [src,w,h,label]=pieces[level.goal]
    const fitted=document.createElement('div')
    fitted.className='last-piece'
    fitted.style.cssText=cssPos(pos,w,h)
    fitted.innerHTML=art(src,'',label)
    grid.append(fitted)
    const a=target.getBoundingClientRect(),z=fitted.getBoundingClientRect()
    const start=`translate(${a.left-z.left+(a.width-z.width)/2}px,${a.top-z.top+(a.height-z.height)/2}px) scale(${Math.max(a.width/z.width,a.height/z.height)}) rotate(-9deg)`
    frame.classList.add('packed')
    target.style.visibility='hidden'
    if(!reduced()) {
      fitted.animate([{transform:start},{transform:'scale(1.16)',offset:.76},{transform:'scale(.94)',offset:.9},{transform:'scale(1)'}],
        {duration:600,delay:170,fill:'both',easing:'cubic-bezier(.25,.3,.32,1)'})
    }
    winTimer=setTimeout(()=>{
      sound('snap')
      frame.classList.add('land')
      tell('刚刚好！',0)
      winTimer=setTimeout(()=>{
        if(grid.isConnected)done(path)
      },reduced()?170:560)
    },reduced()?80:600)
  }
  function play(i,d,count=1) {
    if(complete)return
    clear()
    if(game.room(b,i,d)<count){bump(i);return}
    const addition=encode(i,d).repeat(count)
    lastPlan=lastPlan?.startsWith(addition)?lastPlan.slice(count):null
    profile.intro=true
    manual=false
    for(let k=0;k<count;k++) {
      b=game.move(b,i,d)
      path+=encode(i,d)
      if(game.slot(b)>=0){complete=true;break}
    }
    render()
    sound('slide')
    if(complete)fill(game.slot(b))
  }
  function tap(i) {
    if(selected===i && !guidance){clear();return}
    const opts=game.options(b,i)
    if(guidance && selected===i){
      play(i,decode(lastPlan[0])[1])
    }else if(!opts.length){clear();bump(i)}
    else if(opts.length===1)play(i,opts[0])
    else {arrows(i,opts);sound('click')}
  }
  function press(e) {
    if(drag || complete || !e.isPrimary || e.button!==0)return
    const el=e.target.closest('[data-tile]')
    if(!el)return
    const i=Number(el.dataset.tile)
    clearTimeout(tutorial)
    drag={el,i,x:e.clientX,y:e.clientY,size:grid.getBoundingClientRect().width/5,pid:e.pointerId,moved:false}
    el.setPointerCapture(e.pointerId)
    el.classList.add('grip')
  }
  function position(e) {
    if(!drag || e.pointerId!==drag.pid)return
    const {el,i,x,y,size}=drag
    const dx=e.clientX-x,dy=e.clientY-y
    const pixels=Math.max(Math.abs(dx),Math.abs(dy))
    if(!drag.moved && pixels<Math.min(7,size*.12))return
    if(!drag.moved){clear();drag.moved=true}
    const d=Math.abs(dx)>Math.abs(dy)?Math.sign(dx):5*(Math.sign(dy)||1)
    const [mx,my]=vector(d)
    const steps=game.room(b,i,d)
    const dist=Math.min(pixels,steps*size)+Math.min(size*.09,Math.max(0,pixels-steps*size)*.15)
    el.style.transform=`translate3d(${mx*dist}px,${my*dist}px,0)`
    drag.d=d
    drag.count=pixels<size*.235?0:Math.min(steps,Math.max(1,Math.round(pixels/size)))
    drag.blocked=!steps && pixels>size*.22
  }
  function release(e) {
    if(!drag || drag.pid!==e.pointerId)return
    position(e)
    const {el,i,moved,d,count,blocked}=drag
    drag=null
    el.classList.remove('grip')
    el.style.transform=''
    if(!moved)tap(i)
    else if(count)play(i,d,count)
    else if(blocked)bump(i)
    else intro()
  }
  function stop(e) {
    if(drag && (!e || e.pointerId===drag.pid)){
      drag.el.classList.remove('grip')
      drag.el.style.transform=''
      drag=null
    }
  }
  grid.addEventListener('pointerdown',press)
  grid.addEventListener('pointermove',position)
  grid.addEventListener('pointerup',release)
  grid.addEventListener('pointercancel',stop)
  grid.addEventListener('lostpointercapture',stop)
  grid.addEventListener('click',e=>{
    if(complete||drag)return
    const choice=e.target.closest('[data-dir]')
    if(choice&&selected>=0)play(selected,Number(choice.dataset.dir))
    else if(e.detail===0 && e.target.closest('[data-tile]'))tap(Number(e.target.closest('[data-tile]').dataset.tile))
    else if(e.target===grid)clear()
  })
  grid.addEventListener('keydown',e=>{
    if(complete||drag)return
    const i=Number(e.target.dataset.tile),d={ArrowUp:-5,ArrowRight:1,ArrowDown:5,ArrowLeft:-1}[e.key]
    if(Number.isInteger(i)&&d){e.preventDefault();play(i,d)}
  })
  render()
  intro()
  return {
    get won(){return complete},
    get path(){return path},
    hint(){if(!drag)point()},
    undo(){
      if(!path||complete||drag)return
      clear()
      const [i,d]=decode(path.slice(-1))
      b=game.move(b,i,-d)
      path=path.slice(0,-1)
      lastPlan=null
      render()
    },
    reset(){
      if(complete||drag)return
      clear()
      b=level.start.slice()
      path=''
      lastPlan=null
      render()
    },
    stop,
    destroy(){clear();stop();clearTimeout(winTimer)}
  }
}
