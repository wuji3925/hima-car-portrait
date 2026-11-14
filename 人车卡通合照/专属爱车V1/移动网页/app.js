(function(){
'use strict';
var data=window.Garage, $=function(id){return document.getElementById(id);};
var pinned=false,head=null,photo=null,known=null,selected=null,busy=false,serial=0,photoURL='',cache={};
var styleNames={varsity:'街头棒球夹克',workwear:'靛蓝工装'},sceneNames={court:'暖阳球场',coast:'海岸平台'};
function screen(id){document.body.setAttribute('data-view',id);$('restart').hidden=id==='home';['home','pick','result'].forEach(function(s){$(s).hidden=s!==id;});}
function status(s){var picking=document.body.getAttribute('data-view')==='pick';$('statusPick').textContent=picking?s:'';$('status').textContent=picking?'':s;}
function lock(flag){busy=flag;['restart','example','again','change','save','back','file','model','color'].forEach(function(id){$(id).disabled=flag;});$('make').disabled=flag||!photo||(!known&&!window.createPersonalHead);}
function image(src){return new Promise(function(ok,no){var im=new Image();im.onload=function(){ok(im);};im.onerror=function(){no(new Error('图片加载失败，请重试。'));};im.src=src;});}
function asset(key){if(!cache[key])cache[key]=image('./assets/'+key+'.webp').catch(function(e){delete cache[key];throw e;});return cache[key];}
function pick(list){return list[Math.floor(Math.random()*list.length)];}
function recipe(last){
 var v=pick(data.vehicles),options=[];
 data.styles.forEach(function(s){data.scenes.forEach(function(b){if(!last||last.style!==s||last.scene!==b)options.push([s,b]);});});
 var pair=pick(options);return {v:pinned&&last?last.v:v,color:pinned&&last?last.color:pick(Object.keys(v.colors)),style:pair[0],scene:pair[1]};
}
function draw(ctx,img,rect){ctx.drawImage(img,rect[0],rect[1],rect[2],rect[3]);}
function shoe(ctx,x,y,rx){ctx.save();ctx.translate(x,y);ctx.scale(rx,9);var grad=ctx.createRadialGradient(0,0,0,0,0,1);grad.addColorStop(0,'rgba(45,28,19,.55)');grad.addColorStop(1,'rgba(45,28,19,0)');ctx.fillStyle=grad;ctx.fillRect(-1,-1,2,2);ctx.restore();}
async function render(r){
 var canvas=$('poster'),ctx=canvas.getContext('2d'),car=r.v.id+'-'+r.color;
 var all=await Promise.all([asset(r.scene),asset(car),typeof head==='string'?asset(head):Promise.resolve(head),asset(r.style)]);
 ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,1254,1254);
 draw(ctx,all[0],data.layers[r.scene]);draw(ctx,all[1],data.layers[car]);
 var p=r.v.person;ctx.save();ctx.translate(p[1],p[2]);ctx.scale(p[0],p[0]);
 if(r.style==='varsity')shoe(ctx,926,1054,102);else shoe(ctx,901,1052,93);
 ctx.save();if(r.style==='workwear')ctx.translate(6,12);draw(ctx,all[2],typeof head==='string'?data.layers[head]:[0,0,1254,1254]);ctx.restore();draw(ctx,all[3],data.layers[r.style]);ctx.restore();
 selected=r;canvas.hidden=false;$('cover').hidden=true;$('carname').textContent=r.v.name;
 $('combination').textContent=[r.v.colors[r.color],styleNames[r.style],sceneNames[r.scene]].join(' · ');
 $('model').value=r.v.id;fillColors(r.v,r.color);screen('result');status('');
}
function fillColors(v,value){$('color').textContent='';Object.keys(v.colors).forEach(function(k){$('color').add(new Option(v.colors[k],k));});$('color').value=value;}
function bytes(file){return new Promise(function(ok,no){var reader=new FileReader();reader.onload=function(){ok(reader.result);};reader.onerror=no;reader.readAsArrayBuffer(file);});}
async function fingerprint(file){var buffer=await bytes(file);if(!window.crypto||!crypto.subtle)return window.sha256(buffer);var h=await crypto.subtle.digest('SHA-256',buffer);return Array.from(new Uint8Array(h),function(b){return ('0'+b.toString(16)).slice(-2);}).join('');}
function resetPick(){
 serial++;pinned=false;$('unpin').hidden=true;$('file').parentNode.classList.remove('hasPhoto');$('pickLabel').textContent='从相册选照片';photo=null;known=null;head=null;selected=null;$('file').value='';$('thumbnail').hidden=true;$('thumb').removeAttribute('src');
 if(photoURL){URL.revokeObjectURL(photoURL);photoURL='';}
 $('settings').hidden=true;$('poster').hidden=true;$('cover').hidden=false;screen('pick');lock(false);status(window.createPersonalHead?'':'当前可用示例人物或两张已制测试照体验，新照片生图服务待开通。');
}
async function attempt(fn){if(busy)return;lock(true);try{await fn();}catch(e){status(e.message||'处理失败，请重试。');}finally{lock(false);}}
$('restart').addEventListener('click',function(){resetPick();screen('home');status('');});
$('start').addEventListener('click',resetPick);$('back').addEventListener('click',resetPick);
$('file').addEventListener('change',async function(){
 var file=this.files[0];if(!file)return;
 var seq=++serial;$('file').parentNode.classList.remove('hasPhoto');$('pickLabel').textContent='从相册选照片';known=null;photo=null;$('make').disabled=true;$('thumbnail').hidden=true;
 if(photoURL){URL.revokeObjectURL(photoURL);photoURL='';}
 if(file.size>16000000){status('请选取小于 16 MB 的单人照片。');return;}
 try{photoURL=URL.createObjectURL(file);await image(photoURL);var k=await fingerprint(file);if(seq!==serial)return;
 photo=file;known=data.photos[k]||null;$('file').parentNode.classList.add('hasPhoto');$('pickLabel').textContent='重新选择';$('thumb').src=photoURL;$('thumbnail').hidden=false;
 status(known?'此测试照已有专属卡通头部，本次直接复用。':window.createPersonalHead?'点击生成后将把照片交给配置的生图服务。':window.localLab?'本地百炼账号未配置，可先使用示例或已制照片。':'这张照片还未生成过。新照片生图服务待开通，可先用示例人物体验。');
 lock(false);}catch(e){if(seq===serial)status('无法读取这张图片，请选择 JPEG 或 PNG。');}
});
$('make').addEventListener('click',function(){attempt(async function(){var seq=++serial;status('正在准备你的专属合照…');head=known||await window.createPersonalHead(photo);if(seq===serial)await render(recipe(null));});});
$('example').addEventListener('click',function(){attempt(async function(){++serial;head='original-head';await render(recipe(null));status('当前使用示例人物。');});});
$('again').addEventListener('click',function(){attempt(function(){return render(recipe(selected));});});
data.vehicles.forEach(function(v){$('model').add(new Option(v.name,v.id));});
$('change').addEventListener('click',function(){$('settings').hidden=!$('settings').hidden;});
$('unpin').addEventListener('click',function(){pinned=false;$('unpin').hidden=true;status('下次换搭配时将重新抽取车型和车色。');});
$('model').addEventListener('change',function(){pinned=true;$('unpin').hidden=false;var v=data.vehicles.filter(function(it){return it.id===$('model').value;})[0];attempt(function(){return render(Object.assign({},selected,{v:v,color:Object.keys(v.colors)[0]}));});});
$('color').addEventListener('change',function(){pinned=true;$('unpin').hidden=false;attempt(function(){return render(Object.assign({},selected,{color:$('color').value}));});});
function closeSheet(){$('saveSheet').hidden=true;$('saveImage').removeAttribute('src');$('download').removeAttribute('href');$('save').focus();}
$('closeSheet').addEventListener('click',closeSheet);
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!$('saveSheet').hidden)closeSheet();});
$('save').addEventListener('click',function(){attempt(async function(){
 if(location.protocol==='file:'){status('请从本机网页服务打开以保存高清图片。');return;}
 var url=$('poster').toDataURL('image/png');
 $('saveImage').src=url;$('download').href=url;$('download').download=selected.v.name+'_'+selected.v.colors[selected.color]+'.png';
 $('saveSheet').hidden=false;$('closeSheet').focus();
});});
}());
