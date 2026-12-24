import {art,closeButton,cta,icon,nameOf} from './ui.js'
import {places} from './trips.js'
import {sharedURL} from './player.js'
import {pieces} from './engine.js'
import qrcode from './vendor/code.js'

const image=async n=>{
  const item=new Image()
  item.src='art/'+n+'.webp'
  await item.decode()
  return item
}
function stamp(c,url,x,y,w) {
  const qr=qrcode(0,'M')
  qr.addData(url,'Byte')
  qr.make()
  const size=qr.getModuleCount()
  const unit=Math.floor(w/(size+8))
  const inset=Math.floor((w-unit*size)/2)
  c.fillStyle='#fff'
  c.fillRect(x,y,w,w)
  c.fillStyle='#0d2434'
  for(let r=0;r<size;r++) for(let t=0;t<size;t++) {
    if(qr.isDark(r,t)) c.fillRect(x+inset+t*unit,y+inset+r*unit,unit,unit)
  }
}
async function poster(level,steps,url) {
  const canvas=document.createElement('canvas')
  canvas.width=900
  canvas.height=1230
  const c=canvas.getContext('2d')
  const [bg,car,star,badge]=await Promise.all([places[level.chapter][1],'g9-16','star','badge'].map(image))
  await document.fonts.ready
  const sky=c.createLinearGradient(0,0,0,660)
  sky.addColorStop(0,['#38b7fc','#1882ec','#7969c7','#708fd3'][level.chapter])
  sky.addColorStop(.93,['#e8fbff','#befdff','#ffebae','#f2faff'][level.chapter])
  c.fillStyle=sky;c.fillRect(0,0,900,1230)
  c.drawImage(bg,-604,-46,2108,1054)
  function label(text,x,y,size,fill,outline=0,align='center') {
    c.font=size+'px Trip, sans-serif'
    c.lineJoin='round'
    c.textBaseline='middle'
    c.textAlign=align
    c.fillStyle=fill
    if(outline){
      c.strokeStyle='#163551';c.lineWidth=outline
      c.strokeText(text,x,y+6);c.strokeText(text,x,y)
    }
    c.fillText(text,x,y)
  }
  c.save();c.translate(450,0);c.rotate(-.054)
  label('后备箱还差一件！',-6,115,91,'#fff9dc',17)
  label(steps+' 步装下'+pieces[level.goal][3],-8,226,75,'#ffdf32',14)
  c.restore()
  c.save()
  c.translate(408,753);c.scale(1,.2)
  const shadow=c.createRadialGradient(0,0,13,0,0,352)
  shadow.addColorStop(0,'#301e13de');shadow.addColorStop(1,'#301e1300')
  c.fillStyle=shadow;c.fillRect(-367,-367,734,734);c.restore()
  c.drawImage(car,-18,211,936,662)
  c.drawImage(star,38,264,103,103)
  c.drawImage(star,750,215,76,76)
  c.fillStyle='#fff7d9';c.fillRect(0,888,900,342)
  c.fillStyle='#f7c65a';c.fillRect(0,878,900,12)
  c.drawImage(badge,37,927,76,76)
  label('嗨马出游记',127,965,41,'#1f3a56',0,'left')
  label(nameOf(level)+' · '+places[level.chapter][0],46,1040,42,'#365370',0,'left')
  label('扫码试试你要几步',42,1140,57,'#102c46',0,'left')
  stamp(c,url,578,909,300)
  return canvas.toDataURL('image/png')
}
export function card(level,path,notify) {
  const url=sharedURL(location.href,level,path)
  const title='后备箱还差一件！'
  const text=`我用 ${path.length} 步帮嗨马装下了${pieces[level.goal][3]}，你能用几步？`
  const canShare=!!navigator.share
  const html=`<div class="paper share">
    ${closeButton()}<h2>挑战好友</h2>
    <div class="print">${art('haima','waiting')}<img class="poster" alt="同关挑战海报" hidden></div>
    <p>长按海报保存，扫码玩同一关</p>
    ${cta(canShare?'send':'copy',canShare?'分享挑战':'复制链接','green',icon('share'))}
    ${canShare?'<button class="also" data-act="copy">复制挑战链接</button>':''}
    <input class="url" aria-label="挑战链接" readonly hidden>
    </div>`
  async function copy(){
    try {
      await navigator.clipboard.writeText(url)
      notify('挑战链接已复制')
    } catch {
      const input=document.querySelector('.url')
      if(!input)return
      input.hidden=false
      input.value=url
      input.focus();input.select();input.setSelectionRange(0,url.length)
      try {
        if(document.execCommand('copy')){input.hidden=true;notify('挑战链接已复制');return}
      } catch {}
      notify('长按下方链接复制')
    }
  }
  return {html,copy,async send(){
    try {await navigator.share({title,text,url})}
    catch (err){if(err.name!=='AbortError')await copy()}
  },async draw(img){
    const data=await poster(level,path.length,url)
    if(!img.isConnected)return
    img.src=data
    img.hidden=false
    img.previousElementSibling.hidden=true
  }}
}
