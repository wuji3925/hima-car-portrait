(function(){
'use strict';
var $=function(id){return document.getElementById(id);};
var STAGES=[['queued','已接收'],['checking','检查照片'],['cutting','定位与裁剪头部'],
  ['cartoonizing','生成卡通头部'],['fitting','领口与色调对齐'],['composing','合成人车海报'],
  ['qa','车型一致性校验'],['done','完成']];
var state={cfg:null,photoId:null,face:null,box:null,sample:false,mode:'npr',
  lastTask:null,lastParams:null,posterUrl:null,busy:false};

function view(name){document.querySelectorAll('.view').forEach(function(v){v.hidden=v.dataset.view!==name;});window.scrollTo(0,0);}
function post(url,data){return fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'请求失败');return j;});});}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function fail(e){alert(e && e.message ? e.message : '出了点问题，请重试。');}

function currentModel(){return state.cfg.models.filter(function(m){return m.id===$('model').value;})[0]||null;}
function currentRModel(){return state.cfg.models.filter(function(m){return m.id===$('rModel').value;})[0]||null;}

function fillModels(sel,value){
  sel.innerHTML=state.cfg.models.map(function(m){
    return '<option value="'+esc(m.id)+'"'+(m.ready?'':' disabled')+(m.id===value?' selected':'')+'>'+esc(m.name)+(m.ready?'':'（待补站位）')+'</option>';
  }).join('');
}
function fillColors(sel,model,value){
  if(!model){sel.innerHTML='';return;}
  sel.innerHTML=model.colors.map(function(c){
    return '<option value="'+esc(c.name)+'"'+(c.accepted?'':' disabled')+(c.name===value?' selected':'')+'>'+esc(c.name)+(c.accepted?'':' · 待审')+'</option>';
  }).join('');
}
function fillLooks(sel,model,value){
  var allowed=model?model.fitted_looks:[];
  var items=state.cfg.looks.filter(function(l){return !model||allowed.indexOf(l.id)>=0;});
  sel.innerHTML=items.map(function(l){
    return '<option value="'+esc(l.id)+'"'+(l.id===value?' selected':'')+'>'+esc(l.name)+'</option>';
  }).join('');
}
function fillBackgrounds(sel,value){
  sel.innerHTML=state.cfg.backgrounds.map(function(b){
    return '<option value="'+esc(b.name)+'"'+(b.name===value?' selected':'')+'>'+esc(b.name)+' · '+esc(b.kind)+'</option>';
  }).join('');
}
function syncAll(){
  var m=currentModel();
  fillColors($('color'),m);
  fillLooks($('look'),m);
  var ready=state.cfg.models.filter(function(x){return x.ready;}).length;
  $('gateHint').textContent='当前 '+ready+' / '+state.cfg.models.length+' 款车可直接生成（需同时具备已验收车色与站位参数）；'
    +'待审车色默认不放行，其余车型需先补数据。';
}

function computeBox(){
  if(!state.face){return null;}
  var f=state.face,s=parseInt($('cropScale').value,10)/100,
      dx=parseInt($('cropX').value,10)/100,dy=parseInt($('cropY').value,10)/100;
  var w=Math.min(.95,Math.max(.08,f[2]*s)),h=Math.min(.95,Math.max(.08,f[3]*s));
  var x=Math.min(1-w,Math.max(0,f[0]+dx-(w-f[2])/2));
  var y=Math.min(1-h,Math.max(0,f[1]+dy-(h-f[3])/2));
  state.box=[x,y,w,h];
  var box=$('faceBox');
  box.style.left=(x*100)+'%';box.style.top=(y*100)+'%';
  box.style.width=(w*100)+'%';box.style.height=(h*100)+'%';
  return state.box;
}
function resetCrop(){['cropScale'].forEach(function(id){$(id).value=100;});$('cropX').value=0;$('cropY').value=0;computeBox();}

function startSample(){
  state.sample=true;state.photoId=null;state.face=null;state.box=null;
  $('photoModeHint').textContent='示例人物（跳过卡通化）';
  $('photoPreview').removeAttribute('src');$('faceBox').style.display='none';
  $('cropControls').hidden=true;$('changePhoto').hidden=true;
  syncAll();view('configure');
}
function backToIntro(){
  state.busy=false;state.lastTask=null;state.posterUrl=null;
  view('intro');
}

function submit(extra){
  if(state.busy)return;
  state.busy=true;
  var params={
    photo_id:state.photoId,model:$('model').value,color:$('color').value,
    look:$('look').value,background:$('background').value,
    cartoon_mode:state.mode,sample:state.sample,box:state.box
  };
  if(extra&&extra.reuse){
    params.model=$('rModel').value;params.color=$('rColor').value;
    params.background=$('rBackground').value;params.reuse_head_from=state.lastTask;
    params.photo_id=null;
  }
  if(extra&&extra.forceSample){params.sample=true;params.photo_id=null;}
  state.lastParams=params;
  view('processing');
  renderStage('queued');
  post('/api/tasks',params).then(function(j){poll(j.task_id);}).catch(function(e){state.busy=false;fail(e);view('configure');});
}
function renderStage(stage){
  $('stageText').textContent=(STAGES.filter(function(s){return s[0]===stage;})[0]||['','处理中'])[1];
  var idx=STAGES.map(function(s){return s[0];}).indexOf(stage);
  $('stageList').innerHTML=STAGES.map(function(s,i){
    var cls=i<idx?'done':(i===idx?'now':'');
    return '<div class="'+cls+'">'+(i<idx?'✓ ':i===idx?'● ':'○ ')+esc(s[1])+'</div>';
  }).join('');
}
function poll(tid){
  fetch('/api/tasks/'+tid).then(function(r){return r.json();}).then(function(j){
    if(!j||!j.stage){return setTimeout(function(){poll(tid);},500);}
    renderStage(j.stage);
    if(j.stage==='failed'){
      state.busy=false;fail(new Error(j.reason||'生成失败'));view('configure');return;
    }
    if(j.stage==='done'){
      state.busy=false;state.lastTask=tid;showResult(j);return;
    }
    setTimeout(function(){poll(tid);},420);
  }).catch(function(){setTimeout(function(){poll(tid);},800);});
}
function showResult(j){
  state.posterUrl=j.result_url;
  $('poster').src=j.result_url+'?t='+Date.now();
  var m=j.qa||{};
  var ok=j.verdict==='PASS';
  $('qaBox').className='qa'+(ok?'':' bad');
  $('qaBox').innerHTML=(ok?'<b>✓ 车型一致性校验通过</b>':'<b>✗ 未通过校验</b>')+
    '<br>车锁定区 '+(m.locked_pixels||0).toLocaleString()+' 像素 · 差异 '+(m.mismatched_pixels||0)+
    ' 像素 · 人物遮挡 '+((m.overlay_ratio||0)*100).toFixed(1)+'%';
  var d=j.diagnostics||{},v=j.metadata||{};
  var rows=[
    ['卡通化方式',d.used_mode==='ai'?'AI 生图（多参考图编辑）':(d.mode==='sample'?'示例人物，未处理照片':d.mode==='reuse'?'复用上一张头部':'本地传统 NPR 卡通化')],
    ['抠图与拼接',d.segmentation||'示例头部，跳过'],
    ['头部验收',d.final_validation?JSON.stringify(d.final_validation.ok):'—'],
    ['生成通道',d.provider||'本地 NPR'],
    ['提示词指纹',d.prompt_hash||'—'],
    ['穿搭规格',d.spec_version?('v'+d.spec_version+(d.spec_reviewed?'':' · 待美术确认')):'—'],
    ['是否降级',d.degraded?'是，已用本地兜底':'否'],
    ['AI 降级原因',d.fallback_reason||'无'],
    ['车型母版',String(v.AIGC_VehicleSHA256||'').slice(0,16)+'…'],
    ['内容编号',String(v.AIGC_ContentID||'').slice(0,16)+'…'],
    ['效果边界',d.used_mode==='npr'&&d.mode!=='sample'
      ?'本地卡通化为保真兜底，五官不改动，但画风与 3D 身体模板不完全统一；上线主通道建议启用 AI 生图'
      :(d.mode==='sample'?'示例人物，未验证任意真实照片':'—')]
  ];
  $('diagnostics').innerHTML=rows.map(function(r){
    return '<div class="row"><span class="k">'+esc(r[0])+'</span><span class="v">'+esc(r[1])+'</span></div>';
  }).join('');
  var model=currentModel();
  fillModels($('rModel'),$('model').value);
  fillColors($('rColor'),model,$('color').value);
  fillBackgrounds($('rBackground'),$('background').value);
  view('result');
}

function init(){
  fetch('/api/config').then(function(r){return r.json();}).then(function(cfg){
    state.cfg=cfg;
    var first=cfg.models.filter(function(m){return m.ready;})[0];
    fillModels($('model'),first?first.id:null);
    fillBackgrounds($('background'),'茶卡盐湖');
    syncAll();
    if(!cfg.ai_available){
      $('modeHint').textContent='本地方式无需联网；AI 生图当前未配置百炼凭证，选择后会自动降级到本地卡通化并在结果中说明。';
    }
  }).catch(fail);

  $('consent').addEventListener('change',function(){
    var on=this.checked;$('pickPhoto').disabled=!on;$('useSample').disabled=!on;
  });
  $('pickPhoto').addEventListener('click',function(){$('file').click();});
  $('useSample').addEventListener('click',startSample);
  $('file').addEventListener('change',function(){
    var f=this.files[0];if(!f)return;
    if(f.size>16*1024*1024){fail(new Error('请选择小于 16 MB 的照片。'));return;}
    var reader=new FileReader();
    reader.onload=function(){
      $('stageText').textContent='正在读取照片';view('processing');renderStage('checking');
      post('/api/inspect',{photo:reader.result}).then(function(j){
        state.sample=false;state.photoId=j.photo_id;state.face=j.face_box;
        $('photoPreview').src=j.preview;$('faceBox').style.display='block';
        $('cropControls').hidden=false;$('changePhoto').hidden=false;
        $('photoModeHint').textContent='可拖动下方滑杆调整取景';
        resetCrop();syncAll();view('configure');
      }).catch(function(e){fail(e);view('intro');});
    };
    reader.readAsDataURL(f);
    this.value='';
  });
  ['cropScale','cropX','cropY'].forEach(function(id){$(id).addEventListener('input',computeBox);});
  $('changePhoto').addEventListener('click',function(){$('file').click();});
  $('model').addEventListener('change',function(){fillColors($('color'),currentModel());fillLooks($('look'),currentModel());});
  $('rModel').addEventListener('change',function(){fillColors($('rColor'),currentRModel());});
  $('modeSeg').addEventListener('click',function(e){
    var b=e.target.closest('button[data-mode]');if(!b)return;
    state.mode=b.dataset.mode;
    this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});
    $('modeHint').textContent=state.mode==='ai'
      ?'AI 按当前穿搭的专属提示词规格生成一张孤立透明头部；双参考图＋三段式约束＋统一验收，失败自动降级。定位、拼接、合成与车型校验仍走确定性管线。'
      :'本地方式用保边平滑＋色阶量化＋描线，几何严格对应原图，不改动五官；无需联网、结果可复现。';
  });
  $('generate').addEventListener('click',function(){
    if(!state.sample&&!state.photoId){fail(new Error('请先上传照片。'));return;}
    submit();
  });
  $('recompose').addEventListener('click',function(){submit({reuse:true,forceSample:state.sample});});
  $('backIntro').addEventListener('click',backToIntro);
  $('restart').addEventListener('click',backToIntro);
  $('save').addEventListener('click',function(){
    if(!state.posterUrl)return;
    fetch(state.posterUrl).then(function(r){return r.blob();}).then(function(b){
      var url=URL.createObjectURL(b),a=document.createElement('a');
      a.href=url;a.download='我的专属爱车合照.png';document.body.appendChild(a);a.click();
      a.remove();setTimeout(function(){URL.revokeObjectURL(url);},2000);
    }).catch(fail);
  });
}
init();
}());
