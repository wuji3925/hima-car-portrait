import {profile,persist} from './player.js'

const AudioAPI=window.AudioContext||window.webkitAudioContext
let ctx
const clips={}
let last=''
let at=0
export function unlock() {
  if (!AudioAPI || profile.mute) return
  try {
    if (!ctx) {
      ctx=new AudioAPI()
      for (const id of ['click','slide','bump','snap','end']) {
        fetch('audio/'+id+'.mp3').then(r=>r.arrayBuffer()).then(bytes=>ctx.decodeAudioData(bytes)).then(b=>{clips[id]=b}).catch(()=>{})
      }
    }
    if (ctx.state==='suspended'||ctx.state==='interrupted') ctx.resume().catch(()=>{})
  } catch { /* private webviews can disable media */ }
}
export function sound(id) {
  if (!clips[id] || !ctx || profile.mute || document.hidden) return
  const now=performance.now()
  if (last===id && now-at<62) return
  last=id
  at=now
  const s=ctx.createBufferSource(), gain=ctx.createGain()
  gain.gain.value=({click:.46,bump:.39,slide:.45,snap:.56,end:.64})[id]
  s.buffer=clips[id]
  s.connect(gain)
  gain.connect(ctx.destination)
  s.start()
}
export function toggle() {
  profile.mute=!profile.mute
  persist()
  if (profile.mute) ctx?.suspend().catch(()=>{})
  else { unlock(); sound('click') }
}
