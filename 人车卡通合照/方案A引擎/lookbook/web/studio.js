(() => {
  'use strict'
  const $ = sel => document.querySelector(sel)
  const each = (sel, fn) => document.querySelectorAll(sel).forEach(fn)
  const notify = text => { $('#notice').hidden = !text; $('#notice').textContent = text }
  if (!window.EDITION || !window.plates) {
    $('#loading').hidden = true
    notify('文件不完整。请先解压整份旅行放映室，再打开 index.html。')
    return
  }
  const {cars, scenes, looks} = window.EDITION
  const canvas = $('#photo')
  const panel = $('#choices')
  const options = $('#selector')
  const ctx = canvas.getContext('2d', {alpha:false})
  const picks = Object.keys(scenes).filter(k => scenes[k].hero)
  const choice = list => list[Math.floor(Math.random()*list.length)]
  const current = {scene:picks[0], ...scenes[picks[0]].hero, signed:true}
  let tab = 'picks', group = 'new', gender = 'all', generation = 0
  let shown = null, previewUrl = null, solo = false
  const press = (el, value) => el.setAttribute('aria-pressed', String(value))
  function element(type, parent, text) {
    const el = document.createElement(type)
    if (text) el.textContent = text
    parent.appendChild(el)
    return el
  }
  function filters(items, active, setter) {
    for (const [key,label] of items) {
      const btn = element('button', options, label)
      press(btn, key === active)
      btn.onclick = () => { setter(key); list() }
    }
  }
  function card(key, src, title, sub, handler) {
    const button = element('button', panel)
    button.className = 'card'
    button.dataset.key = key
    const art = element('span',button)
    art.className = 'art'
    const im = element('img',art)
    im.alt = ''
    im.src = 'thumbs/' + src
    im.decoding = 'async'
    const label = element('span',button)
    label.className = 'legend'
    element('strong',label,title)
    element('small',label,sub)
    button.onclick = handler
  }
  function selection() {
    press($('#solo'), solo)
    $('#solo').textContent = solo ? '显示人物' : '只看车景'
    each('[data-tab]', button => press(button, button.dataset.tab === tab))
    each('[data-mode]', button => press(button, (button.dataset.mode === 'yes') === current.signed))
    each('.card', button => {
      const key = button.dataset.key
      let selected
      if (tab === 'picks') selected = key === current.scene &&
        Object.entries(scenes[key].hero).every(([k,v]) => current[k] === v)
      else selected = current[tab === 'car' ? 'color' : tab] === key
      press(button, selected)
    })
  }
  function list() {
    options.replaceChildren()
    panel.replaceChildren()
    panel.className = 'choices ' + tab
    const {model} = current
    if (tab === 'picks') {
      element('b', options, '十二站旅行明信片')
      element('span', options, '选一张，换整套')
      for (const id of picks) {
        const s = scenes[id]
        card(id, id+'-card.jpg', s.title, s.place, () => update({scene:id,...s.hero}))
      }
    } else if (tab === 'scene') {
      element('b', options, '单独换景')
      filters([['new','新刊 12'],['archive','经典 10']], group, key => {group=key})
      for (const [id,s] of Object.entries(scenes)) {
        if ((group === 'new') === Boolean(s.hero))
          card(id, id+'.jpg', s.place, s.title, () => update({scene:id}))
      }
    } else if (tab === 'look') {
      element('b', options, '穿搭与动作')
      filters([['all','全部'],['F','女装'],['M','男装']],gender,key=>{gender=key})
      for (const [id,o] of Object.entries(looks)) {
        if (gender === 'all' || id.startsWith(gender))
          card(id, id+'.png', o.name, o.action, () => update({look:id}))
      }
    } else {
      const select = element('select', options)
      select.setAttribute('aria-label','选择车型')
      for (const [id,vehicle] of Object.entries(cars)) {
        const op = element('option',select,vehicle.name)
        op.value = id
      }
      select.value = model
      select.onchange = () => {
        const id = select.value, variants = cars[id].variants
        const color = Object.hasOwn(variants,current.color) ? current.color :
          (Object.keys(variants).find(k=>variants[k].accepted) || Object.keys(variants)[0])
        update({model:id,color})
        list()
      }
      for (const [name,variant] of Object.entries(cars[model].variants)) {
        card(name,variant.thumb,name,variant.accepted ? '已审色' : '试装色',() => update({color:name}))
      }
    }
    selection()
    const active = $('.choices [aria-pressed="true"]')
    panel.scrollTop = (active && panel.scrollHeight > panel.clientHeight) ?
      Math.max(0,active.getBoundingClientRect().top-panel.getBoundingClientRect().top+panel.scrollTop-5) : 0
  }
  function update(delta) {
    if (delta.look) solo = false
    Object.assign(current,delta)
    selection()
    display()
  }
  async function display() {
    const ticket = ++generation
    const state = {...current, look:solo ? null : current.look}
    const {scene,look,model,color} = state
    $('#pairOpen').disabled = true
    $('#save').disabled = true
    $('#enlarge').disabled = true
    notify('')
    const timer = setTimeout(() => {if (generation === ticket) $('#loading').hidden = false},230)
    try {
      const frame = await window.plates.paint(state)
      if (generation !== ticket) return
      ctx.putImageData(frame,0,0)
      shown = state
      $('#fallback').hidden = true
      $('#pairOpen').disabled = false
      $('#save').disabled = false
      $('#enlarge').disabled = false
      $('#location').textContent = scenes[scene].place + ' · ' + scenes[scene].title
      $('#wardrobe').textContent = look ? looks[look].name + ' · ' + looks[look].action : '只看车景'
      $('#car').textContent = cars[model].name + ' · ' + color
      canvas.setAttribute('aria-label', [$('#location'),$('#wardrobe'),$('#car')].map(el=>el.textContent).join('，'))
    } catch (e) {
      if (ticket === generation) notify('暂时无法合成。'+e.message)
    } finally {
      clearTimeout(timer)
      if (ticket === generation) $('#loading').hidden = true
    }
  }
  each('[data-tab]',button => {
    button.onclick = () => {
      tab = button.dataset.tab
      if (tab === 'scene') group = scenes[current.scene].hero ? 'new' : 'archive'
      if (tab === 'look' && gender !== 'all') gender = current.look.charAt(0)
      list()
      if (matchMedia('(max-width:915px)').matches) {
        window.scrollTo(0, Math.min(window.scrollY, $('main').offsetTop))
      }
    }
  })
  each('[data-mode]',button => {
    button.onclick = () => update({signed:button.dataset.mode === 'yes'})
  })
  $('#solo').onclick = () => {solo = !solo; update({})}
  $('#shuffle').onclick = () => {
    const allowed = id => id !== current.look && (gender === 'all' || id.startsWith(gender))
    const optionsFor = id => [scenes[id].hero.look,...scenes[id].also].filter(allowed)
    const s = choice(picks.filter(k => k !== current.scene && optionsFor(k).length))
    update(solo ? {scene:s} : {scene:s, look:choice(optionsFor(s))})
    if (tab === 'scene') group = 'new'
    list()
  }
  async function download(source, state, filename) {
    const png = await window.plates.poster(source, state)
    const link = document.createElement('a')
    link.download = filename + '.png'
    link.href = URL.createObjectURL(png)
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(()=>URL.revokeObjectURL(link.href),60000)
  }
  $('#save').onclick = async () => {
    const snapshot = shown
    if (!snapshot) return
    const {scene,look,model,color,signed} = snapshot
    try {
      await download(canvas,snapshot,[scenes[scene].title,cars[model].name,color,
        look || '车景',signed ? '题签':'纯画面'].join('_'))
    } catch (e) {notify(e.message)}
  }
  const pairs = window.EDITION.pairs
  const pairCanvas = $('#pairCanvas')
  const pairNotice = $('#pairNotice')
  const pairDialog = $('#pairDialog')
  let pairShown = null, pairVersion = 0
  async function showPair(pair) {
    const ticket = ++pairVersion
    const state = {pair, model:shown.model, color:shown.color, solo:shown.look === null}
    pairShown = null
    $('#savePair').disabled = true
    each('#pairChoices button', button => press(button,Number(button.dataset.pair) === pair))
    pairNotice.textContent = '正在排版…'
    pairNotice.hidden = false
    try {
      const page = await window.plates.paintPair(state)
      if (ticket !== pairVersion || !pairDialog.open) return
      if (page.width !== pairCanvas.width || page.height !== pairCanvas.height) throw Error('双景尺寸不符')
      pairCanvas.getContext('2d',{alpha:false}).putImageData(page,0,0)
      pairCanvas.setAttribute('aria-label', pairs[pair].title + '，' + $('#pairCar').textContent)
      pairNotice.hidden = true
      pairShown = state
      $('#savePair').disabled = false
    } catch(e) {
      if (ticket === pairVersion) pairNotice.textContent = '暂时无法排版。'+e.message
    }
  }
  pairs.forEach(({title,scenes:ids},id) => {
    const button = element('button',$('#pairChoices'),title)
    element('small',button,ids.map(key=>scenes[key].place).join(' · '))
    button.dataset.pair = id
    button.onclick = () => showPair(id)
  })
  $('#pairOpen').onclick = () => {
    if (!shown) return
    const {scene,model,color,look} = shown
    $('#pairCar').textContent = cars[model].name+' · '+color+(look ? '' : ' · 只看车景')
    pairDialog.showModal()
    showPair(Math.max(0,pairs.findIndex(pair=>pair.scenes.includes(scene))))
  }
  pairDialog.onclose = () => {pairVersion++; pairShown = null}
  $('#savePair').onclick = async () => {
    if (!pairShown) return
    const {pair,model,color,solo:isSolo} = pairShown
    try {
      await download(pairCanvas,pairShown,[pairs[pair].title,cars[model].name,color,isSolo?'车景':'双景'].join('_'))
    } catch(e) {
      pairNotice.textContent = e.message
      pairNotice.hidden = false
    }
  }
  $('#info').onclick = () => $('#about').showModal()
  $('#enlarge').onclick = async () => {
    if (!shown) return
    const snapshot = shown
    try {
      const png = await window.plates.poster(canvas, snapshot)
      if (shown !== snapshot || $('#zoom').open) return
      previewUrl = URL.createObjectURL(png)
      $('#large').src = previewUrl
      $('#zoom').showModal()
    } catch (e) {notify(e.message)}
  }
  $('#zoom').onclose = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    previewUrl = null
    $('#large').removeAttribute('src')
  }
  each('[data-close]',button=>{button.onclick=()=>document.getElementById(button.dataset.close).close()})
  each('dialog',d=>d.addEventListener('click',e=>{
    if (e.target === d) {
      const b=d.getBoundingClientRect()
      if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) d.close()
    }
  }))
  list()
  display()
})()
