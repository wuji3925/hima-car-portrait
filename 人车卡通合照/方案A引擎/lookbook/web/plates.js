// 本地包允许从 file:// 打开。浏览器只装载当前海报所需的无损图层。
(() => {
  'use strict'
  const catalog = window.EDITION
  if (!catalog) return
  const [W, H] = catalog.size
  const waiting = new Map()
  const cache = new Map()
  const encoder = new TextEncoder()
  const wrap = (id, data) => {
    const [w, h] = catalog.layers[id]
    if (data.length !== w * h * 4) throw Error('图层长度不符')
    return {w, h, data}
  }
  async function unpack(id, base64) {
    const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0))
    if (!window.crypto?.subtle || !('DecompressionStream' in window)) {
      throw Error('请用新版 Safari、Chrome 或 Edge 在本机打开')
    }
    const sha = await crypto.subtle.digest('SHA-256', bytes)
    const check = Array.from(new Uint8Array(sha), c => c.toString(16).padStart(2,'0')).join('')
    if (check !== id) throw Error('图层已损坏，请重新解压')
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'))
    return wrap(id, new Uint8Array(await new Response(stream).arrayBuffer()))
  }
  window.acceptPlate = (id, bytes) => {
    const entry = waiting.get(id)
    if (!entry) return
    entry.called = true
    unpack(id, bytes).then(entry.resolve, entry.reject)
  }
  function load(id) {
    if (cache.has(id)) {
      const tile = cache.get(id)
      cache.delete(id)
      cache.set(id, tile)
      return tile
    }
    if (waiting.has(id)) return waiting.get(id).task
    const entry = {}
    entry.task = new Promise((resolve, reject) => {
      Object.assign(entry, {resolve, reject})
      const script = document.createElement('script')
      script.src = 'layers/' + id + '.js'
      script.onerror = () => reject(Error('素材缺失，请保留完整的旅行放映室文件夹'))
      script.onload = () => {
        if (!entry.called) reject(Error('图层编号不符'))
      }
      entry.script = script
      waiting.set(id, entry)
      document.head.appendChild(script)
    }).then(tile => {
      // 双景纸张只在当前弹窗使用，切换时不在缓存中累积大画布。
      if (tile.w > W) return tile
      if (cache.size >= 18) cache.delete(cache.keys().next().value)
      cache.set(id, tile)
      return tile
    }).finally(() => {
      waiting.delete(id)
      entry.script.remove()
    })
    return entry.task
  }
  // 只允许在整数坐标叠加，车辆 RGBA 从 Python 同一母版采样。背景恒不透明。
  function over(frame, {w,h,data}, x,y, width=W, height=H) {
    if (x < 0 || y < 0 || x+w > width || y+h > height) throw Error('图层超出画幅')
    let src = 0
    for (let row = 0; row < h; row++) {
      let dst = ((row+y)*width+x)*4
      for (let col=0; col<w; col++, src+=4, dst+=4) {
        const a = data[src+3], b = 255-a
        if (!a) continue
        for (let k=0; k<3; k++) {
          frame[dst+k] = ((data[src+k]*a + frame[dst+k]*b + 127) / 255) | 0
        }
      }
    }
  }
  async function paint({scene,model,color,look,signed}) {
    const car = catalog.cars[model], s = catalog.scenes[scene]
    const variant = car.variants[color], p = car.poses[look]
    if (look !== null && !p) throw Error('缺少此车型的姿势')
    const signs = signed ? [catalog.shade, s.titleArt, variant.caption] : [catalog.badge]
    const plan = p ? [s.bg, car.shadow, p.feet, variant.plate, ...signs, p.subject]
                   : [s.bg, car.shadow, variant.plate, ...signs]
    const tiles = await Promise.all(plan.map(([id]) => load(id)))
    const bytes = new Uint8ClampedArray(tiles[0].data)
    for (let i=1; i<plan.length; i++) over(bytes, tiles[i], plan[i][1], plan[i][2])
    return new ImageData(bytes,W,H)
  }

  function pairFrames({pair,model,color,solo}) {
    return catalog.pairs[pair].scenes.map(scene => ({
      scene, model, color, signed:false, look:solo ? null : catalog.scenes[scene].hero.look
    }))
  }
  async function paintPair(state) {
    const {pair,model,color} = state
    const [paperId] = catalog.pairs[pair].paper
    const [nameId,x,y] = catalog.cars[model].variants[color].printName
    const [paper,label,...frames] = await Promise.all([load(paperId), load(nameId), ...pairFrames(state).map(paint)])
    const bytes = new Uint8ClampedArray(paper.data)
    over(bytes,label,x,y,paper.w,paper.h)
    for (const [i,frame] of frames.entries()) {
      const [left,top] = catalog.frames[i]
      if (left < 0 || top < 0 || left+W > paper.w || top+H > paper.h) throw Error('画面超出双景纸张')
      for (let r=0; r<H; r++) {
        bytes.set(frame.data.subarray(r*W*4,(r+1)*W*4), ((r+top)*paper.w+left)*4)
      }
    }
    return new ImageData(bytes,paper.w,paper.h)
  }

  // 为下载的 PNG 写入与方案 A 同名的无压缩 UTF-8 iTXt 标识。
  function uint(n) {
    const bytes = new Uint8Array(4)
    new DataView(bytes.buffer).setUint32(0,n)
    return bytes
  }
  function iTXt(key,value) {
    const data = encoder.encode("iTXt" + key + "\0\0\0\0\0" + value)
    let crc = 0xffffffff
    for (const byte of data) {
      crc ^= byte
      for (let i=0; i<8; ++i) crc = (crc>>>1) ^ ((crc&1) ? 0xedb88320 : 0)
    }
    return [uint(data.length-4), data, uint(crc ^ 0xffffffff)]
  }
  function combination({scene,model,color,look,signed}) {
    const car = catalog.cars[model], variant = car.variants[color]
    return {model_id:model, model:car.name, color, look, background:scene, signed,
      blocking: car.poses[look]?.blocking || null, vehicle_sha256:variant.sha, variant_status:variant.status,
      person_source:look ? '虚构人物样张' : null, preview_only:true, canvas:catalog.size, template_version:catalog.version}
  }
  async function poster(canvas, state) {
    const {model,color} = state
    const combo = state.pair === undefined ? combination(state) : {
      pair:pairFrames(state).map(combination), look:state.solo ? null : 'diptych',
      model_id:model,model:catalog.cars[model].name,color,canvas:[canvas.width,canvas.height],preview_only:true
    }
    const metadata = {...catalog.label, AIGC_Combination:JSON.stringify(combo),
      AIGC_ContentID:crypto.randomUUID().replaceAll('-',''), AIGC_GeneratedAt:new Date().toISOString()}
    if (!combo.look) metadata.AIGC_Pipeline = '插画空景与本地车辆图层合成'
    const png = await new Promise(resolve => canvas.toBlob(resolve,'image/png'))
    if (!png) throw Error('请重试保存')
    const tags = Object.entries(metadata).flatMap(([k,v]) => iTXt(k,v))
    return new Blob([png.slice(0,33), ...tags, png.slice(33)], {type:'image/png'})
  }
  window.plates = {paint, paintPair, poster}
})()
