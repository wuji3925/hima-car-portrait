'use strict';
const $ = id => document.getElementById(id);
const models = {
  g9: {label:'享界 G9', filename:'享界G9', colors:[
    ['green','墨岭绿','#233d33'],['gold','旷野金','#baa889'],['red','寰宇红','#73324a'],
    ['grey','极地灰','#686972'],['black','曜石黑','#242727']]},
  s800: {label:'尊界 S800 典藏大观',filename:'尊界S800典藏大观',colors:[['gold','旭日曜金','linear-gradient(130deg,#eee9db 49%,#795e49 51%)']]}
};
const faces = {'new-head':'新照片人物','original-head':'原型人物'};
let model='g9',color='green',face='new-head',custom='',pending=null,requestID=0;
const localFile=location.protocol==='file:';
if(localFile)$('save').textContent='打开 PNG 原图';
const api = location.protocol==='http:' && ['127.0.0.1','localhost'].includes(location.hostname);
function buttons(container, items, selected, activate, swatches=false){
  const root=$(container);root.replaceChildren();
  for(const [id,name,tone] of items){
    const b=document.createElement('button');b.type='button';b.setAttribute('aria-pressed',String(id===selected));
    b.setAttribute('aria-label',name);b.title=name;
    if(swatches){b.className='swatch';const dot=document.createElement('i');dot.style.setProperty('--tone',tone);b.append(dot);}
    else b.textContent=name;
    b.onclick=()=>activate(id);root.append(b);
  }
}
function render(){
  const car=models[model],key=model+'-'+color;
  const [scale,dx,dy]=layout[key].person;
  $('figure').style.transform='translate('+100*dx/1254+'%,'+100*dy/1254+'%) scale('+scale+')';
  $('scene').src='assets/'+key+'-scene.jpg';
  $('head').src=face==='custom'?custom:'assets/'+face+'.png';
  $('colorName').textContent=car.colors.find(c=>c[0]===color)[1];
  buttons('models',Object.entries(models).map(([key,m])=>[key,m.label]),model,id=>{
    if(model!==id){model=id;color=models[id].colors[0][0];render();}
  });
  buttons('colors',car.colors,color,id=>{color=id;render();},true);
  buttons('people',Object.entries(faces).concat(custom?[['custom','本次生成']]:[]),face,id=>{
    requestID++;pending=null;$('generate').hidden=true;$('upload').value='';face=id;
    $('status').textContent='';render();
  });
}
$('upload').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  const ticket=++requestID;pending=null;$('generate').hidden=true;
  $('status').textContent='正在读取照片…';
  try{
    const bytes=await file.arrayBuffer();
    const digest=await crypto.subtle.digest('SHA-256',bytes);
    if(ticket!==requestID)return;
    const hash=Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
    if(preparedPhotos[hash]){
      face=preparedPhotos[hash];render();$('status').textContent='已复用这张原照片先前生成的卡通头部。';return;
    }
    if(!api){$('status').textContent='新照片需要从「启动本地预览.command」打开并配置生图服务。';return;}
    const info=await fetch('/api/status').then(r=>r.json());
    if(ticket!==requestID)return;
    if(!info.configured){$('status').textContent='本地预览尚未配置生图服务。当前可选用两位已完成人物。';return;}
    pending=file;$('generate').disabled=false;$('generate').hidden=false;
    $('status').textContent='点击生成后，这张照片将交给已配置的百炼生图服务。';
  }catch(err){if(ticket===requestID)$('status').textContent='这张照片读取失败，请换一张 JPEG 或 PNG。';}
};
$('generate').onclick=async()=>{
  if(!pending)return;
  const ticket=++requestID, file=pending;$('generate').disabled=true;
  $('status').textContent='正在生成卡通头部…';
  try{
    const r=await fetch('/api/head',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file});
    if(!r.ok)throw new Error((await r.json()).error);
    const blob=await r.blob();if(ticket!==requestID)return;
    if(custom)URL.revokeObjectURL(custom);custom=URL.createObjectURL(blob);face='custom';pending=null;
    $('generate').hidden=true;render();$('status').textContent='头部已替换，换车和换色可直接复用。';
  }catch(err){if(ticket===requestID)$('status').textContent=err.message||'生成失败，请重试。';}
  finally{if(ticket===requestID)$('generate').disabled=false;}
};
$('save').onclick=async()=>{
  const name=models[model].filename+'_'+$('colorName').textContent+'_'+(face==='new-head'?'新照片':face==='custom'?'本次人物':'原型人物')+'.png';
  const a=document.createElement('a');a.download=name;
  if(face!=='custom'){a.href='成片/'+name;if(localFile){a.removeAttribute('download');a.target='_blank';a.rel='noopener';}document.body.append(a);a.click();a.remove();return;}
  try{
    const imgs=[$('scene'),$('head'),document.querySelector('#figure img:last-child')];
    const [scale,x,y]=layout[model+'-'+color].person;
    const srcs=imgs.map(i=>i.src);const layers=await Promise.all(srcs.map(src=>new Promise((resolve,reject)=>{
      const img=new Image();img.onload=()=>resolve(img);img.onerror=reject;img.src=src;
    })));
    const canvas=document.createElement('canvas');canvas.width=canvas.height=1254;
    const ctx=canvas.getContext('2d');ctx.drawImage(layers[0],0,0);ctx.translate(x,y);ctx.scale(scale,scale);
    ctx.drawImage(layers[1],0,0);ctx.drawImage(layers[2],0,0);
    a.href=canvas.toDataURL('image/png');a.click();
  }catch(err){$('status').textContent='保存失败，请重新选择车型再试一次。';}
};
render();
