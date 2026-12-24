// Standalone Playwright audit. No user data or driver hooks inside the shipped app.
import path from 'node:path'
import assert from 'node:assert/strict'
import {mkdir, writeFile} from 'node:fs/promises'
import {createRequire} from 'node:module'
import {journey,today} from '../dist/trips.js'
import {puzzle,decode,way,directions} from '../dist/engine.js'
const require=createRequire(import.meta.url)
const pw=require(process.env.PLAYWRIGHT_PATH||'playwright-core')
const engine=process.argv[2]||'chromium'
const [width,height]=(process.argv[3]||'390x844').split('x').map(Number)
const base=process.env.GAME_URL||'http://127.0.0.1:8773/'
const out=path.resolve(process.env.SCREENSHOTS||'../output/playwright/proof',engine+'-'+width+'x'+height)
await mkdir(out,{recursive:true})
const browser=await pw[engine].launch({headless:true})
const faults=[]
const screen=async (p,tag)=>p.screenshot({path:path.join(out,tag+'.png'),scale:'css'})
const act=(p,id)=>p.locator('[data-act="'+id+'"]:visible').last().tap()
const ctx=async (settings={})=>{
  const context=await browser.newContext({deviceScaleFactor:2,hasTouch:true,isMobile:true,reducedMotion:'reduce',
    locale:'zh-CN',timezoneId:'Asia/Shanghai',viewport:{width,height},...settings})
  const page=await context.newPage()
  page.setDefaultTimeout(8500)
  page.on('pageerror',e=>faults.push(e.message))
  page.on('response',r=>{if (r.status()>=400 && r.url().startsWith(base))faults.push(r.url()+':'+r.status())})
  return page
}
async function loaded(page) {
  await page.locator('#popup').waitFor({state:'hidden'})
  await page.locator('#loader').waitFor({state:'hidden'})
  await page.locator('#grid').waitFor()
  await page.waitForFunction(()=>[...document.images].every(i=>i.complete&&i.naturalWidth))
  await page.evaluate(async()=>{
    await document.fonts.ready
    await Promise.all([...document.images].map(i=>i.decode()))
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  })
}
async function layout(page) {
  const errs=await page.evaluate(()=>{
    const test=[]
    const box=s=>document.querySelector(s)?.getBoundingClientRect()
    const header=box('.level-header'), grid=box('#grid'), footer=box('.tools'), foot=box('.trunk')
    if(header.bottom>box('.bubble').top-6)test.push('header')
    if(foot.bottom+34>footer.top || box('.metrics').bottom+1>footer.top)test.push('footer')
    if(grid.left<0||grid.right>window.innerWidth)test.push('grid')
    const text=document.querySelector('.bubble strong')
    if(text.scrollWidth>text.clientWidth+2)test.push('text '+text.scrollWidth+'/'+text.clientWidth)
    for(const q of ['.tool','.level-header','.bar','#grid','.where']){
      const b=box(q)
      if(b.bottom>window.innerHeight+.25||b.right>window.innerWidth+.25||b.y<0||b.x<-.25)test.push('edges '+q)
    }
    return test
  })
  if(errs.length)faults.push((await page.locator('h1').innerText())+' '+errs.join(', '))
}
async function finish(page,l) {
  await loaded(page)
  assert.equal(await page.locator('h1').innerText(),l.day?'每日挑战':'第 '+(l.id+1)+' 关')
  await layout(page)
  const n=l.id
  if(['0','1','2','5','8','9','12','13','15','18','22','23'].includes(String(n)))await screen(page,'before-'+n)
  const game=puzzle(l),path=game.plan(l.start)
  let b=l.start
  for(const [k,c] of Array.from(path).entries()) {
    const [i,d]=decode(c)
    const tile=page.locator('[data-tile="'+i+'"]')
    const choices=game.options(b,i)
    await tile.tap()
    if(choices.length>1 && await page.locator('[data-dir]').count())await page.locator('[data-dir="'+d+'"]').tap()
    b=game.move(b,i,d)
    const step=await page.locator('#moves').textContent()
    assert.equal(+step,k+1,'move '+n+' '+k+' '+i+way[directions.indexOf(d)])
    const positions=await page.locator('.piece').evaluateAll(els=>els.map(t=>parseFloat(t.style.left)/20+parseFloat(t.style.top)/5))
    assert.deepEqual(positions,b)
  }
  await page.locator('.result').waitFor()
  assert.equal(await page.locator('.result .lit').count(),3)
  if(n===23)await screen(page,'all-clear')
}
async function gestures() {
  const page=await ctx()
  await page.goto(base)
  await page.locator('.vehicle').waitFor()
  await act(page,'audio')
  await act(page,'start')
  await loaded(page)
  const item=i=>page.locator('[data-tile="'+i+'"]')
  const move=async(i,dx,dy)=>{
    const b=await item(i).boundingBox()
    const x=b.x+b.width/2,y=b.y+b.height/2
    const size=(await page.locator('#grid').boundingBox()).width/5
    if(engine==='chromium'){
      const cdp=await page.context().newCDPSession(page)
      for(const [t,v] of [['touchStart',0],['touchMove',.2],['touchMove',.85],['touchMove',1],['touchEnd',1]]){
        await cdp.send('Input.dispatchTouchEvent',{type:t,touchPoints:t==='touchEnd'?[]:[{x:x+v*size*dx,y:y+v*size*dy,id:1}]})
      }
      await cdp.detach()
    }else{
      await page.mouse.move(x,y)
      await page.mouse.down()
      await page.mouse.move(x+size*dx,y+size*dy,{steps:7})
      await page.mouse.up()
    }
  }
  const steps=async n=>assert.equal(await page.locator('#moves').textContent(),String(n))
  await move(6,-1,0)
  await steps(0)
  await move(6,0,1)
  await steps(1)
  await page.reload()
  await page.locator('[aria-label="打开音效"]').waitFor()
  await act(page,'start')
  await loaded(page)
  await steps(1)
  await act(page,'undo');await steps(0)
  await move(6,0,2.5)
  await steps(1)
  await act(page,'reset');await steps(0)
  await act(page,'hint')
  assert.equal(await page.locator('.choice').getAttribute('data-dir'),'5')
  await page.locator('.choice').tap()
  await steps(1)
  await move(4,1,0);await steps(2)
  await move(2,0,-1);await steps(3)
  await page.locator('.result').waitFor()
  await act(page,'share')
  const poster=page.locator('.poster')
  await poster.waitFor({state:'visible'})
  const payload=await poster.getAttribute('src')
  await writeFile(path.join(out,'challenge.png'),Buffer.from(payload.split(',')[1],'base64'))
  await screen(page,'share')
  await act(page,'close')
  await act(page,'next')
  await loaded(page)
  assert.equal(await page.locator('h1').innerText(),'第 2 关')
  await act(page,'home')
  await act(page,'daily')
  await loaded(page)
  await finish(page,today(await page.evaluate(async()=> (await import('./trips.js')).dayCode())))
  await act(page,'next')
  await page.locator('.day.tick, .daily .tick').waitFor()
  await page.context().close()
  const guest=await ctx()
  await guest.goto(base+'?play=0&run=qh8')
  await loaded(guest)
  assert.match(await guest.locator('.where').innerText(),/3 步/)
  await finish(guest,journey[0])
  await act(guest,'next')
  await loaded(guest)
  assert.equal(await guest.locator('h1').innerText(),'第 1 关')
  await guest.context().close()
  console.log('Passed drag, invalid move, undo, restart, hints, reload, mute, daily, challenge and isolated guest.')
}
async function full() {
  const page=await ctx()
  await page.goto(base)
  await act(page,'start')
  for (const l of journey) {
    await finish(page,l)
    await act(page,'next')
    if ((l.id+1)%6===0)console.log('Chapter complete',l.id+1)
  }
  await page.locator('.route').waitFor()
  assert.equal(await page.locator('.cleared').count(),6)
  await page.reload()
  await page.locator('.tally').waitFor()
  assert.match(await page.locator('.tally').textContent(),/72\s*\/\s*72/)
  await page.context().close()
}
try {
  if (!process.env.FULL_ONLY)await gestures()
  if (!process.env.SMOKE_ONLY)await full()
  assert.deepEqual(faults,[])
  console.log('OK',engine,width,height,base)
} finally {await browser.close()}
