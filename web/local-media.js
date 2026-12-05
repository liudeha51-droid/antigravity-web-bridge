'use strict';
(() => {
  const saved = JSON.parse(localStorage.getItem('qwen-settings') || '{}');
  const defaults = {model:'qwen-image-2.1', size:'portrait', duration:3, quality:'preview', loras:'', hires:1.5, upscale:false, speed:'fast'};
  let options = {...defaults, ...(saved.media_options || {})};
  let generation = ['auto','image','video'].includes(saved.generation_mode) ? saved.generation_mode : 'auto';
  const selector = document.getElementById('generationMode');
  selector.value = generation;
  const update = () => {
    document.getElementById('prompt').placeholder = generation === 'image' ? '描述出图/修图需求（可上传原图做重绘），默认由本地 Qwen-Image-2.1 处理…' : generation === 'video' ? '描述主体、动作和场景，发送后由本地 Wan 生成视频…' : '发送消息，或直接说“给这幅图换件连衣裙 / 减少衣物 / 生成图片”…';
    document.getElementById('sendButton').title = generation === 'auto' ? '发送' : generation === 'image' ? '本地修图/重绘' : '本地生成视频';
  };
  selector.onchange = () => {generation=selector.value; update(); saveSettings();};
  const dialog = document.getElementById('localModelsDialog');
  const fmt = bytes => (Number(bytes || 0) / 1024**3).toFixed(2) + ' GB';
  const statuses = {ready:'就绪', missing:'待下载', unverified:'待校验', verifying:'校验中', downloading:'下载中', retrying:'重试中', corrupt:'文件损坏', error:'下载失败'};
  let timer = null;
  async function refresh() {
    try {
      const data = await api('/api/models');
      const container = document.getElementById('modelStatusList');
      container.replaceChildren();
      for (const model of data.models) {
        const row = document.createElement('section'); row.className='model-status-card';
        const title = document.createElement('strong'); title.textContent=model.title + ' · ' + (model.ready ? '就绪' : '尚未就绪'); row.append(title);
        for (const file of model.files) {
          const line=document.createElement('p');
          line.textContent=file.path.split('/').at(-1) + ' · ' + (statuses[file.status] || file.status) + (file.bytes ? ' · '+fmt(file.bytes)+(file.total?' / '+fmt(file.total):'') : '');
          row.append(line);
          if (file.error) {const error=document.createElement('small'); error.className='model-error'; error.textContent=file.error;row.append(error);}
          if (file.total && ['downloading','retrying'].includes(file.status)) {const progress=document.createElement('progress');progress.max=file.total;progress.value=file.bytes || 0;row.append(progress);}
        }
        container.append(row);
      }
    } catch (error) {document.getElementById('modelStatusList').textContent=error.message;}
  }
  document.getElementById('localModelsButton').onclick = () => {
    for (const [key,id] of Object.entries({model:'imageModel',size:'imageSize',duration:'videoDuration',quality:'videoQuality',loras:'imageLoras',hires:'imageHires',upscale:'imageUpscale',speed:'imageSpeed'})) document.getElementById(id).value=String(options[key]);
    dialog.showModal(); refresh(); clearInterval(timer);timer=setInterval(refresh,2000);
  };
  dialog.addEventListener('close',()=>{clearInterval(timer);timer=null;});
  document.getElementById('saveLocalModels').onclick = () => {
    options={model:document.getElementById('imageModel').value, size:document.getElementById('imageSize').value,
      duration:Number(document.getElementById('videoDuration').value),quality:document.getElementById('videoQuality').value,
      loras:document.getElementById('imageLoras').value.trim(), hires:Number(document.getElementById('imageHires').value)||1.5,
      upscale:document.getElementById('imageUpscale').value==='true', speed:document.getElementById('imageSpeed').value};
    saveSettings(); dialog.close(); toast('本地生成参数已保存。');
  };
  document.getElementById('closeLocalModels').onclick = () => dialog.close();
  document.getElementById('downloadLocalModels').onclick = async () => {
    try {const result=await api('/api/models/download',{});toast(result.started?'已开始下载 / 校验本地模型。':'模型下载正在进行。');await refresh();}catch(error){toast(error.message);}
  };
  window.deepSeaMedia = {snapshot:()=>({generation_mode:generation,media_options:{...options}})};
  update();
})();

function renderLocalMedia(node, item) {
  if (!item || !['image','video'].includes(item.kind) || typeof item.url !== 'string' || !item.url.startsWith('/media/') || item.url.includes('..')) return;
  if ([...node.querySelectorAll('[data-media-url]')].some(row=>row.dataset.mediaUrl===item.url)) return;
  const card=document.createElement('figure');card.className='generated-media';card.dataset.mediaUrl=item.url;
  const preview=document.createElement(item.kind==='video'?'video':'img');
  preview.src=item.url;
  if(item.kind==='video'){preview.controls=true;preview.preload='metadata';preview.playsInline=true;}
  else{preview.alt='本地生成的图片';preview.onclick=()=>showImage(item.url);}
  const caption=document.createElement('figcaption');
  const label=document.createElement('span');label.textContent=(item.kind==='video'?'本地视频':'本地图片')+' · '+item.width+' × '+item.height+' · '+item.model;
  const download=document.createElement('a');download.href=item.url;download.download=item.filename;download.textContent='保存'+(item.kind==='video'?'视频':'图片');
  caption.append(label,download);card.append(preview,caption);node._tools.append(card);
}
