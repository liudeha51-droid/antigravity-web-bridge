'use strict';
const $=id=>document.getElementById(id);
let token='',currentChat=null,chats=[],busy=false,jobId=null,images=[],workspace='',activeMessage=null,autoScroll=true;
const flags={thinking:false,web:false,computer:false};
const savedSettings=JSON.parse(localStorage.getItem('qwen-settings')||'{}');
let replyStyle=['quick','detailed','thinking'].includes(savedSettings.replyStyle)?savedSettings.replyStyle:'detailed';
if(savedSettings.replyStyle)Object.assign(flags,savedSettings.flags||{});
flags.thinking=replyStyle==='thinking';let dark=!!savedSettings.dark;
let assetMap={},archivedView=false,menu=null;
function toast(message){$('toast').textContent=message;$('toast').classList.remove('hidden');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').classList.add('hidden'),4500)}
async function api(path,data){const r=await fetch(path,{method:data?'POST':'GET',headers:data?{'Content-Type':'application/json','X-Qwen-Token':token}:{},body:data?JSON.stringify(data):undefined});const value=await r.json();if(!r.ok)throw Error(value.error||r.statusText);return value}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]))}
function safeLink(url){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)?u.href:null}catch{return null}}
function inline(s){let text=escapeHtml(s);text=text.replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');return text.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,(all,label,url)=>{const safe=safeLink(url.replace(/&amp;/g,'&'));return safe?`<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${label}</a>`:all})}
function markdown(s){let fenced=false,code=[],html=[],list=false;const endList=()=>{if(list){html.push('</ul>');list=false}};for(const line of String(s).split('\n')){if(line.startsWith('```')){endList();if(fenced){html.push('<pre><code>'+escapeHtml(code.join('\n'))+'</code></pre>');code=[]}fenced=!fenced;continue}if(fenced){code.push(line);continue}if(/^\s*[-*]\s+/.test(line)){if(!list){html.push('<ul>');list=true}html.push('<li>'+inline(line.replace(/^\s*[-*]\s+/,''))+'</li>');continue}endList();const h=line.match(/^(#{1,3})\s+(.*)/);if(h){html.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`);continue}if(line.startsWith('> ')){html.push('<blockquote>'+inline(line.slice(2))+'</blockquote>');continue}if(line.trim())html.push('<p>'+inline(line)+'</p>')}endList();if(fenced)html.push('<pre><code>'+escapeHtml(code.join('\n'))+'</code></pre>');return html.join('')}
function scrollDown(force=false){if(autoScroll||force)$('messages').scrollTop=$('messages').scrollHeight}
$('messages').addEventListener('scroll',()=>{autoScroll=$('messages').scrollHeight-$('messages').scrollTop-$('messages').clientHeight<90});
function asset(name){return '/skin/assets/runtime/'+assetMap[name]}
function applySkin(){const style=document.documentElement.style;for(const [prop,name] of Object.entries({'--palace':dark?'MAID_ATELIER_PALACE_DARK':'MAID_ATELIER_PALACE_LIGHT','--corner':'MAID_ATELIER_SIDEBAR_CORNER','--bow':'MAID_ATELIER_BOW_CLEAN','--composer':'MAID_ATELIER_COMPOSER_FRAME_SHELL','--new-session':'MAID_ATELIER_NEW_SESSION','--swag':'MAID_ATELIER_SIDEBAR_SWAG','--top-trim':'MAID_ATELIER_TOP_TRIM_TILE','--ribbon':'MAID_ATELIER_WORKSPACE_RIBBON','--lace':'MAID_ATELIER_COMPOSER_LACE_TILE','--ribbon-left-cap':'MAID_ATELIER_COMPOSER_RIBBON_LEFT_CAP','--ribbon-left-fill':'MAID_ATELIER_COMPOSER_RIBBON_LEFT_FILL','--ribbon-right-cap':'MAID_ATELIER_COMPOSER_RIBBON_RIGHT_CAP','--ribbon-right-fill':'MAID_ATELIER_COMPOSER_RIBBON_RIGHT_FILL'})){if(assetMap[name])style.setProperty(prop,`url("${asset(name)}")`)}for(const [id,name] of Object.entries({brandIcon:'DELIGHTED_192',sideChibi:'MAID_ATELIER_CHIBI',maidLeft:'MAID_ATELIER_MAID_LEFT',maidRight:'MAID_ATELIER_MAID_RIGHT',composerBow:'MAID_ATELIER_BOW_CLEAN'}))$(id).src=asset(name);document.body.classList.toggle('dark',dark);$('themeButton').textContent=dark?'☼':'☾'}
function saveSettings(){localStorage.setItem('qwen-settings',JSON.stringify({flags,replyStyle,dark,workspace,maxTokens:$('maxTokens').value,...(window.deepSeaPermissions?.snapshot()||{}),...(window.deepSeaMedia?.snapshot()||{})}))}
function updateButtons(){for(const key of Object.keys(flags)){const el=$(key+'Button');el.classList.toggle('active',flags[key]);el.setAttribute('aria-pressed',String(flags[key]))}updateAnswerModeUI()}
for(const key of Object.keys(flags))$(key+'Button').onclick=()=>{flags[key]=!flags[key];if(key==='thinking')replyStyle=flags.thinking?'thinking':'detailed';updateButtons();saveSettings()};
const answerModePresets={quick:{label:'快速直答',symbol:'⚡',tokens:2048},detailed:{label:'详细直答',symbol:'≋',tokens:4096},thinking:{label:'深度思考',symbol:'✦',tokens:4096}};
function updateAnswerModeUI(){const preset=answerModePresets[replyStyle];if(!preset)return;$('answerModeButton').textContent=preset.symbol+' '+preset.label+' ▾';$('answerModeCurrent').textContent='当前：'+preset.label+' · 深度思考'+(flags.thinking?'开启':'关闭');document.querySelectorAll('[data-answer-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.answerMode===replyStyle)))}
function selectAnswerMode(mode){const preset=answerModePresets[mode];if(!preset)return;replyStyle=mode;Object.assign(flags,{thinking:mode==='thinking',web:false,computer:false});$('maxTokens').value=String(preset.tokens);updateButtons();saveSettings();$('answerModeDialog').close();toast('已切换为'+preset.label+(busy?'，下一条消息生效。':'。'))}
$('answerModeButton').onclick=()=>{updateAnswerModeUI();$('answerModeDialog').showModal()};$('closeAnswerModes').onclick=()=>$('answerModeDialog').close();
document.querySelectorAll('[data-answer-mode]').forEach(button=>button.onclick=()=>selectAnswerMode(button.dataset.answerMode));
updateButtons();
$('maxTokens').value=savedSettings.replyStyle&&['1024','2048','4096'].includes(String(savedSettings.maxTokens))?String(savedSettings.maxTokens):String(answerModePresets[replyStyle].tokens);
$('themeButton').onclick=()=>{dark=!dark;applySkin();saveSettings()};
function relativeTime(value){const seconds=(Date.now()/1000-value);return seconds<60?'刚刚':seconds<3600?Math.floor(seconds/60)+'分钟前':seconds<86400?Math.floor(seconds/3600)+'小时前':Math.floor(seconds/86400)+'天前'}
function closeMenu(){if(menu){menu.remove();menu=null}}
document.addEventListener('click',closeMenu);document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()});
function chatMenu(chat,anchor,event){
  event.stopPropagation();closeMenu();menu=document.createElement('div');menu.className='chat-menu';menu.setAttribute('role','menu');
  for(const [label,action] of [['重命名',()=>rename(chat.id)],[chat.archived?'取消归档':'归档',()=>archive(chat.id,!chat.archived)],['删除',()=>deleteChat(chat.id)]]){
    const b=document.createElement('button');b.textContent=label;b.setAttribute('role','menuitem');if(label==='删除')b.className='danger';b.onclick=e=>{e.stopPropagation();closeMenu();Promise.resolve(action()).catch(e=>toast(e.message))};menu.append(b);
  }
  document.body.append(menu);const rect=anchor.getBoundingClientRect();menu.style.left=Math.max(10,rect.right-140)+'px';menu.style.top=Math.min(rect.bottom+4,innerHeight-132)+'px';menu.querySelector('button').focus();
}
function renderChats(){
  const filter=$('chatFilter').value.trim().toLowerCase();$('chatList').replaceChildren();$('listHeading').textContent=archivedView?'归档会话':'会话记录';$('archiveChats').textContent=archivedView?'‹ 返回会话记录':'▤ 归档会话';
  for(const chat of chats.filter(c=>c.title.toLowerCase().includes(filter))){
    const item=document.createElement('div');item.className='chat-item'+(chat.id===currentChat?' selected':'');item.innerHTML='<span class="session-dot">◇</span><span class="session-name"></span><small></small><button class="chat-more" title="会话操作" aria-label="会话操作">⋯</button>';
    item.querySelector('.session-name').textContent=chat.title;item.querySelector('small').textContent=relativeTime(chat.updated);item.onclick=()=>openChat(chat.id);item.ondblclick=()=>rename(chat.id);item.querySelector('button').onclick=e=>chatMenu(chat,item.querySelector('button'),e);item.oncontextmenu=e=>{e.preventDefault();chatMenu(chat,item.querySelector('button'),e)};$('chatList').append(item);
  }
  if(!chats.length){const empty=document.createElement('div');empty.className='empty-list';empty.textContent=archivedView?'还没有归档的会话':'还没有会话';$('chatList').append(empty)}
}
async function refreshChats(){chats=(await api('/api/chats'+(archivedView?'?archived=1':''))).chats;renderChats()}
async function archive(id=currentChat,archived=true){
  if(busy)return toast('请先停止当前任务。');if(!id)return;
  await api('/api/archive',{id,archived});await refreshChats();
  if(id===currentChat){if(chats.length)await openChat(chats[0].id);else{currentChat=null;localStorage.removeItem('qwen-active-chat');$('messages').replaceChildren();$('chatTitle').textContent=archivedView?'归档会话':'新会话';welcome()}}
  toast(archived?'已归档，可在归档会话中恢复。':'已恢复到会话记录。');
}
async function deleteChat(id=currentChat){
  if(busy)return toast('请先停止当前任务。');if(!id)return;
  const title=chats.find(c=>c.id===id)?.title||'此会话';if(!confirm('删除“'+title+'”及其本地消息记录？此操作无法撤销。'))return;
  await api('/api/delete',{id});await refreshChats();if(id===currentChat){if(chats.length)await openChat(chats[0].id);else{currentChat=null;if(!archivedView)await newChat();else{$('messages').replaceChildren();welcome();$('chatTitle').textContent='归档会话'}}}
}
$('archiveChats').onclick=async()=>{if(busy)return toast('请先停止当前任务。');try{closeMenu();archivedView=!archivedView;await refreshChats();if(chats.length)await openChat(chats[0].id);else{currentChat=null;$('messages').replaceChildren();welcome();$('chatTitle').textContent=archivedView?'归档会话':'新会话'}}catch(e){toast(e.message)}};
$('archiveChat').onclick=()=>archive(currentChat,!archivedView).catch(e=>toast(e.message));
function welcome(){if(!currentChat){activeRole=null;updateRoleBar()}const el=document.createElement('div');el.className='welcome';el.innerHTML=`<img class="emblem" src="${asset('DELIGHTED_192')}" alt=""><h1>你好，今天想一起做些什么？</h1><p>千问已在你的电脑上待命。<br>可以深度思考、看图、查资料，也可以帮你处理电脑上的工作。</p><div class="suggestions"><button data-prompt="请联网搜索今天的科技新闻，附上来源链接。"><strong>◎ 查一查最新消息</strong>联网检索，给出可访问的来源</button><button data-action="attach"><strong>▧ 一起看看这张图</strong>上传图片，识别内容并分析</button><button data-prompt="请用电脑工具列出当前工作目录内的文件，并告诉我有哪些内容。"><strong>▣ 看看工作目录</strong>真实读取本机文件和工具结果</button><button data-prompt="请认真分析：怎样把一个大任务拆成可执行的步骤？"><strong>✦ 深度思考一下</strong>展开思考过程，再给出回答</button></div>`;el.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{$('prompt').value=b.dataset.prompt;$('prompt').focus()});el.querySelector('[data-action]').onclick=()=>$('fileInput').click();$('messages').append(el)}
function messageNode(role,body){const node=document.createElement('div');node.className='message '+role;const name=document.createElement('div');name.className='role';if(role==='assistant'){const im=document.createElement('img');im.src=asset('DELIGHTED_32');name.append(im)}name.append(document.createTextNode(role==='user'?'你':(body.role_name||activeRole?.name||'千问 · Unleashed')));const bubble=document.createElement('div');bubble.className='bubble';node.append(name,bubble);if(body.images?.length){const row=document.createElement('div');row.className='images';for(const src of body.images){const im=document.createElement('img');im.src=src;im.alt='上传的图片';im.onclick=()=>showImage(src);row.append(im)}bubble.append(row)}let thought=null;if(role==='assistant'){thought=document.createElement('details');thought.className='thinking'+(body.reasoning?'':' hidden');thought.innerHTML='<summary><span>✦ 深度思考</span><span class="thinking-dots" aria-hidden="true"></span></summary><div class="thought-content"></div>';thought.querySelector('.thought-content').textContent=body.reasoning||'';bubble.append(thought)}const tools=document.createElement('div');tools.className='tools-stack';bubble.append(tools);const content=document.createElement('div');content.className='answer';content.innerHTML=markdown(body.text||'');bubble.append(content);const actions=document.createElement('div');actions.className='message-actions';if(role==='assistant'){const copy=document.createElement('button');copy.textContent='复制';copy.onclick=async()=>{try{await navigator.clipboard.writeText(node._text||body.text||'');toast('已复制')}catch{toast('复制失败，请直接选中文本复制。')}};actions.append(copy);}node.append(actions);node.dataset.messageId=body.id||'';node._text=body.text||'';node._reasoning=body.reasoning||'';node._content=content;node._thought=thought;node._tools=tools;node._actions=actions;for(const tool of body.tools||[]){toolCard(node,tool);if(tool.name?.startsWith('generate_')&&tool.result?.url)renderLocalMedia(node,tool.result);if(tool.name==='web_search'&&tool.result?.sources)eventReceived(node,{sources:tool.result.sources})}if(body.error)eventReceived(node,{error:body.error});if(body.cancelled){const label=document.createElement('p');label.className='cancelled-note';label.textContent='回答已停止';content.append(label)}$('messages').append(node);if(role==='assistant')renderReplyChoices(node,body.choices,body.visible_choices,body.choices_error);return node}
function showImage(src){const dialog=document.createElement('dialog');dialog.style.width='min(1000px,94vw)';dialog.style.padding='12px';const img=document.createElement('img');img.src=src;img.style.cssText='max-width:100%;max-height:80vh;display:block;margin:auto';dialog.append(img);const b=document.createElement('button');b.textContent='关闭';b.style.marginTop='10px';b.onclick=()=>{dialog.close();dialog.remove()};dialog.append(b);document.body.append(dialog);dialog.showModal()}
function toolCard(node,tool){const box=document.createElement('details');box.className='tool-card';const summary=document.createElement('summary');summary.textContent='◈ '+tool.name+' · '+(tool.ok===undefined?'执行中':tool.ok?'已完成':'未完成');box.classList.toggle('failed',tool.ok===false);const pre=document.createElement('pre');pre.textContent=JSON.stringify(tool.result??tool.args,null,2);box.append(summary,pre);node._tools.append(box);node._lastTool=box;return box}
async function openChat(id){if(busy)return toast('请先停止当前任务，再切换会话。');currentChat=id;localStorage.setItem('qwen-active-chat',id);$('sidebar').classList.remove('open');images=[];renderAttachments();$('messages').replaceChildren();$('chatTitle').textContent=chats.find(c=>c.id===id)?.title||'新会话';$('archiveChat').title=archivedView?'取消归档当前会话':'归档当前会话';renderChats();const data=await api('/api/messages/'+id);activeRole=data.role_card||null;applyGameChat(data.game_context);updateRoleBar();const list=data.messages;if(!list.length)welcome();else for(const item of list)messageNode(item.role,item);updateMessageActions();autoScroll=true;scrollDown(true)}
async function newChat(){if(busy)return toast('请先停止当前任务。');archivedView=false;const chat=await api('/api/new',{});await refreshChats();await openChat(chat.id);$('prompt').focus()}
async function rename(id=currentChat){if(!id)return;const old=chats.find(c=>c.id===id)?.title||'';const name=prompt('会话名称',old);if(name?.trim()){await api('/api/rename',{id,title:name});await refreshChats();if(id===currentChat)$('chatTitle').textContent=name}}
$('newChat').onclick=()=>newChat().catch(e=>toast(e.message));$('renameChat').onclick=()=>rename().catch(e=>toast(e.message));$('deleteChat').onclick=()=>deleteChat().catch(e=>toast(e.message));
$('searchChats').onclick=()=>{$('chatFilter').classList.toggle('hidden');$('chatFilter').focus()};$('chatFilter').oninput=renderChats;$('menuButton').onclick=()=>$('sidebar').classList.toggle('open');
function renderAttachments(){$('attachments').replaceChildren();images.forEach((src,i)=>{const wrap=document.createElement('div');wrap.className='attachment';const img=document.createElement('img');img.src=src;const b=document.createElement('button');b.textContent='×';b.onclick=()=>{images.splice(i,1);renderAttachments()};wrap.append(img,b);$('attachments').append(wrap)})}
async function loadImage(file){if(!file.type.startsWith('image/'))throw Error('请选择图片文件。');if(file.size>20*1024*1024)throw Error('原始图片不能超过 20 MB。');const uri=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file)});const img=await new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error('图片格式无法读取。'));im.src=uri});const scale=Math.min(1,1280/Math.max(img.width,img.height));const canvas=document.createElement('canvas');canvas.width=Math.round(img.width*scale);canvas.height=Math.round(img.height*scale);const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/jpeg',.9)}
async function addImages(files){for(const file of Array.from(files)){if(images.length>=3){toast('一次最多添加三张图片。');break}try{images.push(await loadImage(file))}catch(e){toast(e.message)}}renderAttachments()}
$('attachButton').onclick=()=>$('fileInput').click();$('fileInput').onchange=async e=>{await addImages(e.target.files);e.target.value=''};$('prompt').addEventListener('paste',e=>{const items=Array.from(e.clipboardData.items).filter(i=>i.type.startsWith('image/'));if(items.length){e.preventDefault();addImages(items.map(i=>i.getAsFile()))}});document.addEventListener('dragover',e=>e.preventDefault());document.addEventListener('drop',e=>{e.preventDefault();if(e.dataTransfer.files.length)addImages(e.dataTransfer.files)});
function approval(node,event){const card=document.createElement('div');card.className='approval';const strong=document.createElement('strong');strong.textContent='确认电脑操作 · '+event.name;const pre=document.createElement('pre');pre.textContent=JSON.stringify(event.args,null,2);const actions=document.createElement('div');actions.className='approval-actions';for(const [label,approved] of [['允许这次操作',true],['拒绝',false]]){const button=document.createElement('button');button.textContent=label;if(approved)button.className='allow';button.onclick=async()=>{try{await api('/api/approve',{job:event.job,id:event.id,approved});actions.replaceChildren();const text=document.createElement('span');text.textContent=approved?'已允许，正在执行…':'已拒绝';actions.append(text)}catch(e){toast(e.message)}};actions.append(button)}card.append(strong,pre,actions);node._tools.append(card);scrollDown()}
function eventReceived(node,e){if(e.media)renderLocalMedia(node,e.media);if(e.choices||e.choices_error)renderReplyChoices(node,e.choices,e.visible_choices,e.choices_error);if(e.job)jobId=e.job;if(e.status)$('runStatus').textContent=e.status;if(e.phase&&node._thought){node._thought.classList.toggle('running',e.phase==='thinking');if(e.phase==='thinking'){node._thought.classList.remove('hidden');node._thought.querySelector('summary').setAttribute('aria-label','深度思考，正在思考')}else node._thought.querySelector('summary').setAttribute('aria-label','深度思考过程')}if((e.done||e.error||e.cancelled)&&node._thought){node._thought.classList.remove('running');if(!node._reasoning)node._thought.classList.add('hidden')}if(e.text){node._text+=e.text;node._content.innerHTML=markdown(node._text)}if(e.reasoning){node._reasoning+=e.reasoning;node._thought.classList.remove('hidden');node._thought.querySelector('.thought-content').textContent=node._reasoning}if(e.tool)toolCard(node,e.tool);if(e.tool_result&&node._lastTool){node._lastTool.classList.toggle('failed',!e.tool_result.ok);node._lastTool.querySelector('summary').textContent='◈ '+e.tool_result.name+' · '+(e.tool_result.ok?'已完成':'未完成');node._lastTool.querySelector('pre').textContent=JSON.stringify(e.tool_result.result,null,2)}if(e.approval){$('runStatus').textContent='等待你确认电脑操作';approval(node,e.approval)}if(e.sources){const row=document.createElement('div');row.className='sources';e.sources.forEach((s,i)=>{const safe=safeLink(s.url);if(!safe)return;const link=document.createElement('a');link.className='source-link';link.href=safe;link.target='_blank';link.rel='noopener noreferrer';link.title=s.url;link.textContent=(i+1)+'. '+s.title;row.append(link)});node._content.parentElement.append(row)}if(e.screenshot){const row=document.createElement('div');row.className='images';const im=document.createElement('img');im.src=e.screenshot;im.alt='电脑工具截图';im.onclick=()=>showImage(e.screenshot);row.append(im);node._tools.append(row)}if(e.timings){let span=node._actions.querySelector('span');if(!span){span=document.createElement('span');node._actions.append(span)}span.textContent=`${(e.timings.predicted_per_second||0).toFixed(1)} token/s`}if(e.error){toast(e.error);const error=document.createElement('p');error.style.color='#a34c50';error.textContent='未完成：'+e.error;node._content.append(error)}if(e.cancelled)$('runStatus').textContent='任务已停止';scrollDown()}
function updateMessageActions(){updateReplyChoiceAvailability();
  document.querySelectorAll('.turn-action').forEach(b=>b.remove());
  if(busy)return;
  const user=[...document.querySelectorAll('.message.user')].at(-1);
  const assistant=[...document.querySelectorAll('.message.assistant')].at(-1);
  if(user?.dataset.messageId){const b=document.createElement('button');b.className='turn-action';b.textContent='撤回';b.title='将上一条提问和图片撤回到输入框，移除这轮回答。已执行的工具操作不会回滚。';b.onclick=()=>withdraw(Number(user.dataset.messageId));user._actions.append(b)}
  if(user?.dataset.messageId&&assistant?.dataset.messageId){const b=document.createElement('button');b.className='turn-action';b.textContent='重新回答';b.title='使用原问题和图片，按当前功能开关重新生成回答';b.onclick=()=>send(Number(assistant.dataset.messageId));assistant._actions.append(b)}
}
async function withdraw(messageId){
  if(busy)return toast('请先停止当前任务。');
  try{const value=await api('/api/withdraw',{chat_id:currentChat,message_id:messageId});await refreshChats();await openChat(currentChat);$('prompt').value=value.message.text||'';images=[...(value.message.images||[])];renderAttachments();$('prompt').dispatchEvent(new Event('input'));$('prompt').focus();toast('已撤回到输入框，可以修改后重新发送。')}catch(e){toast(e.message)}
}
async function consumeResponse(node,response){
  let stream=null,cursor=0,completed=false;
  while(!completed){
    try{
      if(!response.ok){const data=await response.json();throw Error(data.error)}
      const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
      const process=line=>{if(!line.trim())return;const e=JSON.parse(line);if(e.seq&&e.seq<=cursor)return;if(e.stream)stream=e.stream;if(e.seq)cursor=e.seq;eventReceived(node,e);if(e.done)completed=true};
      while(true){const {value,done}=await reader.read();if(done){buffer+=decoder.decode();if(buffer.trim())process(buffer);break}buffer+=decoder.decode(value,{stream:true});let i;while((i=buffer.indexOf('\n'))>=0){process(buffer.slice(0,i));buffer=buffer.slice(i+1)}}
      if(completed||!stream)return;
    }catch(e){if(!stream)throw e;toast('连接中断，正在接续电脑上的任务…')}
    await new Promise(resolve=>setTimeout(resolve,2000));
    try{response=await fetch('/api/events/'+stream+'?after='+cursor)}catch{continue}
    if(response.status===404)throw Error('任务已结束，请刷新会话。');
  }
}
async function resumeJob(job){
  if(busy)return;await openChat(job.chat_id);busy=true;jobId=job.id;updateMessageActions();
  const node=messageNode('assistant',{text:''});activeMessage=node;
  $('sendButton').classList.add('hidden');$('stopButton').classList.remove('hidden');
  try{await consumeResponse(node,await fetch('/api/events/'+job.id))}catch(e){toast(e.message)}
  finally{busy=false;jobId=null;$('sendButton').classList.remove('hidden');$('stopButton').classList.add('hidden');await refreshChats();await openChat(currentChat)}
}
async function send(regenerateId=null){
  if(busy)return;
  const retry=typeof regenerateId==='number';
  const text=$('prompt').value.trim();
  if(!retry&&!text&&!images.length)return;
  if(!currentChat)await newChat();
  if(archivedView){await api('/api/archive',{id:currentChat,archived:false});archivedView=false;await refreshChats()}
  busy=true;jobId=null;autoScroll=true;updateMessageActions();
  $('sendButton').classList.add('hidden');$('stopButton').classList.remove('hidden');
  let sentImages=[];
  if(retry){[...document.querySelectorAll('.message.assistant')].at(-1)?.remove()}
  else{sentImages=[...images];images=[];renderAttachments();$('prompt').value='';$('prompt').style.height='';$('messages').querySelector('.welcome')?.remove();messageNode('user',{text,images:sentImages})}
  const node=messageNode('assistant',{text:''});activeMessage=node;scrollDown(true);
  try{
    const payload={chat_id:currentChat,...flags,reply_style:replyStyle,workspace,...(window.deepSeaPermissions?.snapshot()||{}),...(window.deepSeaMedia?.snapshot()||{}),max_tokens:Number($('maxTokens').value),game:gameAssistantEnabled,tft_set:gameSelectedSet,game_kind:$('gameMode').value};
    if(retry)payload.message_id=regenerateId;else Object.assign(payload,{text,images:sentImages});
    const r=await fetch(retry?'/api/regenerate':'/api/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Qwen-Token':token},body:JSON.stringify(payload)});
    if(!r.ok){const data=await r.json();throw Error(data.error)}
    await consumeResponse(node,r);
    const current=chats.find(c=>c.id===currentChat);
    if(!retry&&current?.title==='新会话'){const title=text.slice(0,22)||(sentImages.length?'图片会话':'新会话');await api('/api/rename',{id:currentChat,title});$('chatTitle').textContent=title}
  }catch(e){toast(e.message);eventReceived(node,{error:e.message})}
  finally{
    busy=false;jobId=null;$('sendButton').classList.remove('hidden');$('stopButton').classList.add('hidden');
    if($('runStatus').textContent!=='任务已停止')$('runStatus').textContent='本地聊天 · 本地图片与视频';
    try{await refreshChats();await openChat(currentChat)}catch(e){toast(e.message);updateMessageActions()}
    $('prompt').focus();
  }
}
$('sendButton').onclick=send;$('stopButton').onclick=async()=>{if(jobId){await api('/api/cancel',{job:jobId});$('runStatus').textContent='正在停止…'}};$('prompt').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send()}};$('prompt').oninput=()=>{$('prompt').style.height='auto';$('prompt').style.height=Math.min(170,$('prompt').scrollHeight)+'px'};
$('settingsButton').onclick=()=>{$('workspacePath').value=workspace;$('settingsDialog').showModal()};$('closeSettings').onclick=()=>{workspace=$('workspacePath').value.trim()||workspace;saveSettings();$('settingsDialog').close()};$('chooseFolder').onclick=async()=>{if(window.pywebview?.api){const folder=await window.pywebview.api.choose_folder();if(folder)$('workspacePath').value=folder}else toast('浏览器中可直接输入文件夹完整路径；EXE 支持原生文件夹选择。')};
async function status(){try{const value=await api('/api/status');token=value.token;if(typeof remoteMode==='function')remoteMode(!!value.remote);$('readyDot').classList.toggle('ready',value.ready);$('sideStatus').textContent=value.ready?'模型已就绪 · 16K 上下文':(value.model_state?.message||'模型正在加载…');if(!workspace)workspace=savedSettings.workspace||value.workspace;if(!value.computer)$('computerButton').title='电脑工具连接失败：'+value.computer_error;if(window.qwenReady&&!busy){if(value.active_jobs?.length){resumeJob(value.active_jobs[0]).catch(e=>toast(e.message))}else{const current=chats.find(c=>c.id===currentChat);await refreshChats();if(currentChat&&current?.updated!==chats.find(c=>c.id===currentChat)?.updated)await openChat(currentChat)}}return value}catch{$('sideStatus').textContent='本地服务连接中断';$('readyDot').classList.remove('ready')}}
async function boot(){assetMap=await api('/skin/assets-map.json');applySkin();updateButtons();await status();await refreshRoleCards();await refreshChats();const last=localStorage.getItem('qwen-active-chat');if(chats.some(c=>c.id===last))await openChat(last);else if(chats.length)await openChat(chats[0].id);else await newChat();setInterval(status,4000);window.qwenReady=true;const state=await api('/api/status');if(state.active_jobs?.length)resumeJob(state.active_jobs[0]).catch(e=>toast(e.message))}
boot().catch(e=>toast('启动失败：'+e.message));
