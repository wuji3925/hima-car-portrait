import {pieces} from './engine.js'
import {journey,today,places} from './trips.js'
import {profile,resumeLevel,unlocked,stars,totals,streak} from './player.js'
export const art=(src,c='',alt='')=>`<img class="${c}" src="art/${src}.webp" alt="${alt}" draggable="false">`
export const icon=(name,c='')=>`<svg viewBox="0 0 48 48" class="icon ${c}" aria-hidden="true"><use href="#i-${name}"/></svg>`
export const circle=(act,label,symbol=act,c='')=>`<button class="round ${c}" data-act="${act}" aria-label="${label}">${icon(symbol)}</button>`
export const speaker=()=>circle('audio',profile.mute?'打开音效':'关闭音效',profile.mute?'mute':'sound','speaker')
export const homeButton=()=>circle('home','返回首页')
export const closeButton=()=>circle('close','关闭','close','close red')
export const rating=(n,c='')=>`<span class="rating ${c}" role="img" aria-label="${n} 星">${[1,2,3].map(i=>art('star',i<=n?'lit':'dim')).join('')}</span>`
export const cta=(act,text,c='',end='')=>`<button class="cta ${c}" data-act="${act}"><span>${text}</span>${end}</button>`
const score=()=>`<button class="tally" data-act="map" aria-label="选关，已得 ${totals()} 颗星">${art('star')}<span>${totals()} <b>/ ${journey.length*3}</b></span></button>`
const charm=(id,txt,img,done=false)=>`<button class="charm ${id}" data-act="${id}">${art(img)}<span class="outline">${txt}</span>${done?icon('check','tick'):''}</button>`
export const nameOf=l=>l.day?'每日挑战':`第 ${l.id+1} 关`
export function caption(level) {
  const [,w,h]=pieces[level.goal]
  return w===h?'腾出 2 × 2 格':w>h?'横着腾出 3 格':'竖着腾出 3 格'
}
export function shape(level) {
  const [,w,h]=pieces[level.goal]
  return `<span class="shape w${w}" aria-hidden="true">${'<i></i>'.repeat(w*h)}</span>`
}
export function horse() {
  return `<span class="horse">${art('haima','pose','嗨马')}</span>`
}

export function welcome() {
  const l=resumeLevel()
  const text=profile.best[journey.length-1]&&!profile.unfinished[l.id]?'再来一局':l.id>0||profile.unfinished[0]?'继续第 '+(l.id+1)+' 关':'开始装车'
  return `<header class="bar">${score()}<div class="sound-tools">${circle('help','玩法说明')}${speaker()}</div></header>
    <h1 class="logo"><img src="art/title.svg" alt="后备箱还差一件！" draggable="false">${art('star','s1')}${icon('glint','shine g1')}${icon('glint','shine g2')}<i class="ray"></i></h1>
    <button class="car" data-act="car" aria-label="打开或关上享界 G9 的尾门">
      <span class="contact"></span>${art('g9-0','vehicle','墨岭绿享界 G9')}
    </button>
    <div class="launch">
      ${cta('start',text,text.includes('关')?'green returning':'green')}
    </div>
    <nav class="extras" aria-label="出游玩法">${charm('map','选关地图','map')}${charm('daily','每日挑战','day',!!stars(today()))}</nav>`
}

function tool(act,label,symbol,kind) {
  return `<button class="tool ${kind||''}" data-act="${act}"><span class="round">${symbol||icon(act)}</span><span class="outline">${label}</span></button>`
}
export function boardView(l,rival,guest) {
  const [src,w,h,name]=pieces[l.goal]
  const top=guest?(rival?'好友用了 '+rival+' 步':'好友挑战'):l.day?('已连玩 '+streak()+' 天'):places[l.chapter][0]
  return `<header class="bar">${homeButton()}
     <div class="level-header">
       <h1 class="outline">${nameOf(l)}</h1>
       <button data-act="${guest||l.day?'help':'map'}" class="where">${top}</button>
     </div>${speaker()}
    </header>
    <div class="table">
      <div class="mission">
        ${horse()}<div class="bubble">
          <b>嗨马</b>
          <div><strong>${l.line}</strong><span>${shape(l)}${caption(l)}</span></div>
          <span class="cargo form-${w}-${h}">${art(src,'target',name)}</span>
        </div>
      </div>
      <section class="trunk" aria-label="后备箱，五列四行">
        ${art('trunk','frame')}
        <div id="grid" role="group" aria-label="滑动行李，点按也可移动">
          <div id="guide"></div>
        </div>
        <div class="live"></div>
      </section>
      <div class="metrics">
        <span>已走 <b id="moves">0</b> 步</span><i></i>
        <span>${art('star','small-star')} 三星 <b>${l.min}</b> 步</span>
      </div>
    </div>
    <nav class="tools" aria-label="关卡工具">
      ${tool('undo','撤销')}${tool('reset','重来')}${tool('hint','提示',art('hint'),'yellow')}${tool('help','玩法')}
    </nav>`
}

const dots=[[79,391],[232,357],[296,252],[119,246],[85,119],[246,73]]
export function atlas(chapter) {
  const levels=journey.slice(chapter*6,chapter*6+6)
  const current=unlocked()
  const path='M-26 481 Q-4 403 79 391 C150 377 176 411 232 357 C265 325 300 296 296 252 C290 183 179 254 119 246 C17 236 19 132 85 119 C187 101 194 141 246 73 Q280 29 371 -7'
  const nodes=levels.map((level,i)=>{
    const open=level.id<=current, active=open&&!stars(level)
    const [x,y]=dots[i]
    return `<button style="left:${x}rem;top:${y}rem" class="node ${active?'current':open?'cleared':'locked'}"
      data-act="level" ${i===5?'data-last':''} data-id="${level.id}" aria-label="${nameOf(level)}，${open?(stars(level)+' 星'):'尚未解锁'}">
        ${active?art('haima','navigator'):''}
        <span class="round">${open?level.id+1:icon('lock')}</span>
        ${open?rating(stars(level)):`<small class="outline">${level.id+1}</small>`}</button>`
  }).join('')
  return `<header class="bar">${homeButton()}${score()}</header>
    <h1 class="map-title outline">${places[chapter][0]}</h1>
    <div class="route">
      <svg class="trail" viewBox="0 0 375 460" aria-hidden="true">
        <path d="${path}" stroke="#b77543" stroke-width="31"/>
        <path d="${path}" stroke="#ffcb75" stroke-width="26"/>
        <path d="${path}" stroke="#fff5c1" stroke-width="4" stroke-dasharray="9 11"/>
      </svg>
      ${art(pieces[levels[3].goal][0],'souvenir')}
      ${nodes}
    </div>
    <nav class="pager">
      <button class="round" data-act="prev" aria-label="上一站">上站</button>
      <span class="outline">第 ${chapter+1} 站 / 4</span>
      <button class="round" data-act="more" aria-label="下一站">下站</button>
    </nav>`
}

export function help(l=journey[0],game=false) {
  return `<div class="paper how">
      ${closeButton()}<h2>怎么玩？</h2>
      <div class="example"><span></span><span></span><span></span>${art('camera','demo-tile')}${art('hand','demo-hand')}${icon('arrow')}</div>
      <p><b>滑动行李</b>，每挪一格算一步。<br>也可以点行李，再选箭头。</p>
      <p>给<b>${pieces[l.goal][3]}</b>${caption(l)}，<br>留好空位，嗨马会自动装车。</p>
      <p class="rule">${art('star')} 最少步数过关，集齐三星</p>
      ${cta(game?'close':'start',game?'知道了':'去装车','green')}
      <small>游戏为趣味拼图，空间与装载方式均为虚构</small>
    </div>`
}

export function results(l,n,count,rival,guest,record) {
  const end=l.id===journey.length-1 && !guest
  const label=guest?'去闯关':l.day?'回到首页':end?'回看旅程':l.id%6===5?'下一站':'下一关'
  const line=guest&&rival?(n===rival?'和好友打成平手！':n<rival?`比好友少用 ${rival-n} 步！`:`好友用了 ${rival} 步`):
    end?`四站到齐，收下了 ${totals()} 颗星！`:l.day?`今天装好了，明天还有新任务！`:count===3?'一步都没浪费！':`${l.min} 步装好就能拿三星`
  return `<div class="paper result">
      ${circle('home','返回首页','home','close')}
      ${horse()}
      <h2>${end?'旅程圆满！':'装好啦！'}</h2>
      ${rating(count,'big')}
      <p class="result-info">${nameOf(l)}<span>·</span>用了 <b>${n}</b> 步</p>
      <p class="verdict">${line}</p>
      ${record?'<div class="record">新纪录</div>':''}
      ${cta('next',label,'green')}
      <div class="minor">
        <button data-act="again">${icon('reset')}再玩一次</button>
        <button data-act="share">${icon('share')}挑战好友</button>
      </div>
    </div>`
}
