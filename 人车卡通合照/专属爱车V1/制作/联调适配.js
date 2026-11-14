window.localLab=true;
window.createPersonalHead=async function(file){
 var response=await fetch('/api/head',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file});
 if(!response.ok){var failure=await response.json();throw new Error(failure.error||'头部生成失败');}
 var url=URL.createObjectURL(await response.blob());
 try{return await new Promise(function(ok,no){var im=new Image();im.onload=function(){ok(im);};im.onerror=function(){no(new Error('无法读取生成的头部。'));};im.src=url;});}
 finally{URL.revokeObjectURL(url);}
};
