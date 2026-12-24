import {journey,today,dayCode} from './trips.js'
import {puzzle,starsFor} from './engine.js'

const KEY='hima.boot.trips.v1'
const ok = (x,n) => Number.isInteger(x) && x>=0 && x<n
const data = {best:{},unfinished:{},last:0,mute:false,intro:false}
export let saved = true
try {
  const v=JSON.parse(localStorage.getItem(KEY))
  if (v) {
    for (const [k,best] of Object.entries(v.best||{})) {
      const level=fromKey(k)
      if (level && Number.isInteger(best) && best>=level.min && best<1e7) data.best[k]=best
    }
    for (const [k,path] of Object.entries(v.unfinished||{})) {
      if (fromKey(k) && typeof path==='string' && path.length<=50000) data.unfinished[k]=path
    }
    data.mute = v.mute===true
    data.intro = v.intro===true
    if (ok(v.last,journey.length)) data.last=v.last
  }
} catch { saved=false }
export function persist() {
  try { localStorage.setItem(KEY,JSON.stringify(data)); saved=true } catch { saved=false }
}
export function fromKey(k) {
  if (/^d[1-9][0-9]{4}$/.test(k)) return today(Number(k.slice(1)))
  if (/^(0|[1-9][0-9]?)$/.test(k)) return journey[Number(k)] || null
  return null
}
export const profile=data
export function stars(level) {return data.best[level.id] ? starsFor(data.best[level.id],level.min) : 0}
export function totals() {return journey.reduce((a,l) => a + stars(l),0)}
export function unlocked() {
  const next=journey.findIndex(l=>!data.best[l.id])
  return next===-1 ? journey.length-1 : next
}
export function resumeLevel() {
  if (data.unfinished[data.last] && data.last <= unlocked()) return journey[data.last]
  return journey[unlocked()]
}
export function streak() {
  let d=dayCode(),n=0
  if (!data.best['d'+d]) d--
  while (data.best['d'+d--]) n++
  return n
}
export function invite(input) {
  const params=new URL(input).searchParams
  const level=fromKey(params.get('play')??'')
  if (!level) return null
  const proof=params.get('run')||''
  if (!proof||proof.length>96) return {level,rival:0}
  const board=puzzle(level),end=board.replay(proof)
  const rival=end && board.slot(end)>=0 ? proof.length : 0
  return {level,rival}
}
export function sharedURL(input,level,path='') {
  const url=new URL(input)
  url.search=''; url.hash=''
  url.searchParams.set('play',level.id)
  if (path && path.length<=96) url.searchParams.set('run',path)
  return url.href
}
export function loadPath(level) {
  const path=data.unfinished[level.id]
  if (path) {
    const game=puzzle(level), b=game.replay(path)
    if (b && game.slot(b)<0) return path
    delete data.unfinished[level.id]
    persist()
  }
  return ''
}
export function record(level,path,complete) {
  if (typeof level.id==='number') data.last=level.id
  if (complete) {
    data.best[level.id]=Math.min(data.best[level.id]||Infinity,path.length)
    delete data.unfinished[level.id]
    if (typeof level.id==='number') data.last=unlocked()
  } else if (path) data.unfinished[level.id]=path
  else delete data.unfinished[level.id]
  persist()
}
