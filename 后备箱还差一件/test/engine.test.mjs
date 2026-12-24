import test from 'node:test'
import assert from 'node:assert/strict'
import {directions,decode,encode,pieces,puzzle,starsFor} from '../dist/engine.js'
import {journey,cycle,today,dayCode} from '../dist/trips.js'
import {invite,sharedURL,fromKey} from '../dist/player.js'

function occupied(level,b,except=-1){
  const tiles=new Set()
  for (const [i,p] of b.entries()) {
    if(i===except)continue
    const [,w,h]=pieces[level.bags[i]]
    for(let x=0;x<w;x++)for(let y=0;y<h;y++){
      const q=p+y*5+x
      assert.ok(p%5+x<5 && q>=0 && q<20 && !tiles.has(q),'valid packing')
      tiles.add(q)
    }
  }
  return tiles
}

const all = journey.concat(Array.from({length:cycle},(_,i)=>today(i+20170)))

test('every journey and daily layout is distinct, playable, and has the displayed minimum',()=>{
  const seen=new Set()
  for(const l of all){
    const g=puzzle(l)
    const key=l.start.join()+'|'+l.bags.join()
    assert.ok(!seen.has(key),'duplicate '+l.id);seen.add(key)
    assert.ok(g.valid(l.start))
    assert.equal(g.slot(l.start),-1)
    const path=g.plan(l.start)
    assert.equal(path.length,l.min,'distance '+l.id)
    assert.equal(g.plan(l.start,Infinity,l.min-1),null)
    let b=l.start
    const orig=b
    for (const [i,code] of [...path].entries()) {
      const [tile,d]=decode(code)
      assert.equal(encode(tile,d),code)
      assert.ok(g.options(b,tile).includes(d))
      assert.equal(g.slot(b),-1)
      b=g.move(b,tile,d)
      occupied(l,b)
      assert.deepEqual(g.replay(path.slice(0,i+1)),b)
    }
    const slot=g.slot(b)
    assert.ok(slot>=0,'solved '+l.id)
    occupied({...l,bags:l.bags.concat(l.goal)},b.concat(slot))
    assert.deepEqual(l.start,orig)
    assert.equal(g.plan(b),'')
    assert.equal(g.replay(path+'0'),null)
  }
})
test('long drags never jump over occupied squares or wrap the sides',()=>{
  for(const l of all){
    const g=puzzle(l),b=l.start
    for(const [i,p] of b.entries()) {
      const obstacles=occupied(l,b,i)
      const [,w,h]=pieces[l.bags[i]]
      for (const d of directions){
        let count=0
        const mx=Math.abs(d)===1?d:0,my=d===5?1:d===-5?-1:0
        scan:for(let k=1;k<6;k++){
          const x=p%5+k*mx,y=(p/5|0)+k*my
          if(x<0||y<0||x+w>5||y+h>4)break
          for(let a=0;a<w;a++)for(let z=0;z<h;z++)if(obstacles.has(x+a+5*(y+z)))break scan
          count++
        }
        assert.equal(g.room(b,i,d),count)
      }
    }
  }
})
test('links reproduce the same puzzle and validate scores by replaying moves',()=>{
  const host='https://example.com/travel/?user=missing#token'
  for(const l of all){
    const path=puzzle(l).plan(l.start)
    const url=sharedURL(host,l,path)
    assert.ok(!url.includes('user=')&&!url.includes('token'))
    assert.deepEqual(invite(url),{level:l,rival:l.min})
    assert.equal(invite(url+'w').rival,0)
    assert.equal(invite(sharedURL(host,l,'!')).rival,0)
  }
  for(const k of ['null','undefined','NaN','d42','-1','99','042','__proto__','1e0','0.1','d123456789'])assert.equal(fromKey(k),null)
  assert.equal(invite(host),null)
})
test('undo and tips still work after an unplanned move',()=>{
  for(const l of journey){
    const g=puzzle(l)
    let b=l.start
    for(let k=0;k<9;k++){
      const opts=b.flatMap((_,i)=>g.options(b,i).map(d=>[i,d]))
      const [i,d]=opts[(k*7+l.id)%opts.length]
      const moved=g.move(b,i,d)
      assert.deepEqual(g.move(moved,i,-d),b)
      if(g.slot(moved)>=0)break
      assert.ok(g.plan(moved))
      b=moved
    }
  }
})
test('calendar and earned stars',()=>{
  assert.equal(cycle,280)
  assert.deepEqual(today(21005).start,today(21005+cycle).start)
  assert.notDeepEqual(today(21005).start,today(21006).start)
  assert.equal(dayCode(new Date(2026,11,21,23,59)),dayCode(new Date(2026,11,21,0,1)))
  assert.equal(dayCode(new Date(2027,0,1))-dayCode(new Date(2026,11,31)),1)
  assert.deepEqual([3,4,5,6,300].map(x=>starsFor(x,3)),[3,2,2,1,1])
})
