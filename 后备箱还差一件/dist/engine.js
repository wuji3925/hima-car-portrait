// Board positions are top-left corners in row-major order.
export const W = 5, H = 4, directions = [-5, 1, 5, -1]
export const way = ['上', '右', '下', '左']
export const pieces = [
  ['case',2,2,'蓝色行李箱'], ['cooler',2,2,'白色冰箱'],
  ['sleep',2,1,'绿睡袋'], ['pack',1,2,'橙色背包'],
  ['tote',2,1,'黄色提包'], ['violet',1,2,'紫色行李箱'],
  ['camera',1,1,'相机'], ['pink',2,1,'粉睡袋'],
  ['sage',1,2,'青色背包'], ['picnic',1,1,'野餐篮'],
  ['scoot',3,1,'滑板车'], ['tripod',1,3,'三脚架'], ['orange',2,2,'橘子'],
  ['surf',3,1,'冲浪板'], ['guitar',1,3,'吉他'], ['cake',2,2,'蛋糕'],
  ['gift',2,2,'礼物'], ['kite',2,2,'风筝'], ['ski',1,3,'雪板'], ['rod',3,1,'钓竿']
]

function mask(pos, w, h) {
  if (pos < 0 || pos % W + w > W || (pos / W | 0) + h > H) return 0
  let bits = 0
  for (let y = 0; y < h; ++y) bits |= ((1 << w) - 1) << (pos + W * y)
  return bits
}
const masks = pieces.map(([,w,h]) => Array.from({length:W*H}, (_,p) => mask(p,w,h)))
const cells = pieces.map(([,w,h]) => Array.from({length:w*h}, (_,i) => i%w + W*(i/w | 0)))
const group = pieces.map(([,w,h]) => w * 4 + h)
export const encode = (i, d) => (4*i + directions.indexOf(d)).toString(36)
export function decode(code) {
  const n = parseInt(code,36)
  return [n >> 2, directions[n % 4]]
}

export function puzzle(level) {
  const {bags, goal, start} = level
  const tiles = bags.map(id => masks[id])
  const gaps = masks[goal]
  const groups = Array.from(new Set(bags.map(id => group[id])), shape =>
    bags.map((id,i) => group[id] === shape ? i : -1).filter(i => i >= 0))
  const occupied = b => b.reduce((v,p,i) => v | tiles[i][p], 0)
  const slot = b => {
    const occ = occupied(b)
    return gaps.findIndex(m => m && !(m & occ))
  }
  function valid(b) {
    if (!Array.isArray(b) || b.length !== bags.length) return false
    let occ = 0
    for (let i = 0; i < b.length; i++) {
      const m = tiles[i][b[i]]
      if (!Number.isInteger(b[i]) || !m || m & occ) return false
      occ |= m
    }
    return true
  }
  // Count consecutive legal squares. A long gesture may never skip over a bag.
  function room(b, i, d, occ = occupied(b)) {
    if (!tiles[i] || !directions.includes(d)) return 0
    const other = occ ^ tiles[i][b[i]]
    let count = 0
    for (let p = b[i], q = p+d; tiles[i][q] && Math.abs(q%W - p%W) <= 1 && !(tiles[i][q] & other); p = q, q += d) count++
    return count
  }
  const options = (b,i) => directions.filter(d => room(b,i,d))
  const move = (b,i,d) => b.map((x,j) => x + (i===j ? d : 0))
  function entering(b,i,d) {
    const p = b[i] + d
    return cells[bags[i]].map(o => p+o).filter(q => !(tiles[i][b[i]] & (1<<q)))
  }
  function replay(history) {
    if (typeof history !== 'string' || !/^[0-9a-z]*$/.test(history)) return null
    let b = start.slice()
    for (const code of history) {
      const [i,d] = decode(code)
      if (slot(b) >= 0 || !room(b,i,d)) return null
      b[i] += d
    }
    return b
  }
  // Merge interchangeable bags for search only. Queue nodes retain the real
  // identities, so the next move always names a visible item on the board.
  function key(b) {
    let value = 0
    for (const ids of groups) {
      if (ids.length === 1) value = value * 32 + b[ids[0]]
      else {
        const a = ids.map(i => b[i]).sort((u,v) => u-v)
        for (const p of a) value = value * 32 + p
      }
    }
    return value
  }
  function plan(board, limit=Infinity, maxDepth=Infinity) {
    if (!valid(board)) return null
    if (slot(board) >= 0) return ''
    const queue = [[board, '']], seen = new Set([key(board)])
    for (let k = 0; k < queue.length && k < limit; ++k) {
      const [b, moves] = queue[k]
      if (moves.length >= maxDepth) break
      const occ = occupied(b)
      for (let i=0; i<b.length; ++i) {
        for (const d of directions) {
          if (!room(b,i,d,occ)) continue
          const next = move(b,i,d), id = key(next)
          if (seen.has(id)) continue
          const path = moves + encode(i,d)
          if (slot(next) >= 0) return path
          seen.add(id)
          queue.push([next,path])
        }
      }
    }
    return null
  }
  return {occupied,slot,valid,room,options,move,entering,replay,plan,key}
}

export const starsFor = (steps, min) => steps <= min ? 3 : steps <= min + Math.max(2, Math.ceil(min/2)) ? 2 : 1
