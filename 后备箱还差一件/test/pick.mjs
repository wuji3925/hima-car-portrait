// Deterministic candidate search for level design. Run with node test/pick.mjs.
import {pieces,puzzle,decode} from '../dist/engine.js'
let seed = Number(process.argv[2] || 97621)
const random = n => ((seed = Math.imul(seed,1664525) + 1013904223 >>> 0) * n / 2 ** 32) | 0
const pick = a => a[random(a.length)]
const shuffle = a => {
  for (let n=a.length; n>1;) { const i=random(n--); [a[i],a[n]]=[a[n],a[i]] }
  return a
}
const extra = Array.from({length:20},(_,i) => i)
function sample(ids) {
  function fill(i,used,board) {
    if (i===ids.length) return board
    const [,w,h] = pieces[ids[i]]
    for (const p of shuffle(extra.slice())) {
      if (p%5+w>5 || (p/5|0)+h>4) continue
      let mask = 0
      for(let j=0;j<h;j++) mask |= ((1<<w)-1)<<(p+j*5)
      if (used & mask) continue
      const b = fill(i+1,used|mask,board.concat(p))
      if (b) return b
    }
  }
  return fill(0,0,[])
}
const kinds = [
  [[0,1,2,3,4,5,6],[0,4,2,7,3,5,8,6],[0,1,2,4,7,5,6],[0,1,3,5,8,7,9]],
  [[0,1,2,3,4,5,6],[0,4,2,7,3,5,8,6],[0,1,3,5,8,7,6],[0,1,2,4,7,3,6]],
  [[0,1,3,2,4,6,9],[0,1,3,5,2,7],[0,1,3,5,8,2],[0,1,4,2,7,3],[0,1,3,5,8,6,9],[0,4,2,7,3,5,8],[0,1,2,7,4,6,9]]
]
for (const t of [0,1,2]) {
  const set = new Map()
  for(let runs=0; runs<8500; ++runs) {
    const ids = pick(kinds[t]).slice()
    const flips = [[0,1],[2,4,7],[3,5,8],[6,9]].map(a=>[a,shuffle(a.slice())])
    const bags = ids.map(id => {const [group,p] = flips.find(([a])=>a.includes(id)); return p[group.indexOf(id)]})
    const start = sample(bags)
    if (!start) continue
    const game = puzzle({bags,start,goal:10+t})
    const choices = bags.map((_,i)=>game.options(start,i))
    if (choices.flat().length>8 || choices.flat().length<3 || game.slot(start)>=0) continue
    const path = game.plan(start,16000,24)
    if (!path || path.length<4) continue
    const first = decode(path[0])[0]
    if (choices[first].length!==1 && path.length<9) continue
    if (new Set([...path].map(c=>decode(c)[0])).size<Math.min(5,path.length-1)) continue
    if ((set.get(path.length)||0)>=4) continue
    console.log(JSON.stringify([t,path.length,bags,start,path]))
    set.set(path.length,(set.get(path.length)||0)+1)
    if (Array.from({length:13},(_,i)=>i+5).every(n=>set.get(n)>=4)) break
  }
}
