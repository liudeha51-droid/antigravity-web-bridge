'use strict';
let roleCards=[],activeRole=null,editingRoleId=null,roleDirty=false;
let shortcutMessage=null,shortcutsExpanded=false;
const roleFields=['name','age','gender','height','weight','tagline','personality','background','scenario','greeting','settings'];
function roleAge(age){return age?(/^[0-9]+$/.test(age)?age+'岁':age):''}
function updateRoleBar(){
  $('activeRoleBar').classList.toggle('hidden',!activeRole);
  $('activeRoleName').textContent=activeRole?activeRole.name+' · 角色扮演':'';
  $('activeRoleSummary').textContent=activeRole?[activeRole.tagline,roleAge(activeRole.age),activeRole.gender].filter(Boolean).join(' · '):'';
  $('prompt').placeholder=activeRole?'与'+activeRole.name+'对话，或选择下方的接话选项…':'发送消息，让千问帮你思考、看图或操作电脑…';
  if(!activeRole)hideReplyShortcuts();
}
async function refreshRoleCards(){roleCards=(await api('/api/roles')).cards;renderRoleCards();if(activeRole){activeRole=roleCards.find(c=>c.id===activeRole.id)||null;updateRoleBar()}}
function renderRoleCards(){
  const filter=$('roleFilter').value.trim().toLowerCase();$('roleGrid').replaceChildren();
  const filtered=roleCards.filter(c=>JSON.stringify(c).toLowerCase().includes(filter));
  for(const [i,card] of filtered.entries()){
    const tile=document.createElement('article');tile.className='character-card';tile.style.setProperty('--role-hue',String((i*57+212)%360));
    const edit=document.createElement('button');edit.className='character-card-main';edit.title='编辑 '+card.name;
    const initial=document.createElement('span');initial.className='character-monogram';initial.textContent=Array.from(card.name)[0];
    const name=document.createElement('strong');name.textContent=card.name;
    const tagline=document.createElement('span');tagline.className='character-tagline';tagline.textContent=card.tagline||'你的自定义角色';
    const traits=document.createElement('span');traits.className='character-traits';traits.textContent=[roleAge(card.age),card.gender,card.height,card.weight].filter(Boolean).join(' · ')||'点击补充人物资料';
    const excerpt=document.createElement('p');excerpt.textContent=card.personality||card.background||card.settings||'自由设定人物身份、性格与故事，开启属于你的对话。';
    edit.append(initial,name,tagline,traits,excerpt);edit.onclick=()=>editRole(card);tile.append(edit);
    const footer=document.createElement('div');footer.className='character-card-footer';
    const badge=document.createElement('small');badge.textContent=card.auto_choices?'✦ 自动接话 · '+card.visible_choices+' 条':'自由对话';
    const start=document.createElement('button');start.className='primary';start.textContent='开始扮演 →';start.onclick=()=>startRole(card).catch(e=>toast(e.message));footer.append(badge,start);tile.append(footer);$('roleGrid').append(tile);
  }
  const add=document.createElement('button');add.className='character-card character-add';add.innerHTML='<span>＋</span><strong>创造一个角色</strong><small>从名字开始，自由填写设定</small>';add.onclick=()=>editRole(null);$('roleGrid').append(add);
  if(filter&&!filtered.length){const note=document.createElement('p');note.textContent='没有匹配的角色，试试其他关键词。';$('roleGrid').prepend(note)}
}
async function openRoleLibrary(){if(busy)return toast('请先停止当前任务。');try{await refreshRoleCards();$('roleLibraryDialog').showModal()}catch(e){toast(e.message)}}
function addCustomRoleField(label='',value=''){
  if($('roleCustomFields').children.length>=20)return toast('自定义字段最多 20 项。');
  const row=document.createElement('div');row.className='role-custom-row';
  const key=document.createElement('input');key.placeholder='字段名称，如职业';key.setAttribute('aria-label','自定义字段名称');key.maxLength=80;key.value=label;
  const content=document.createElement('input');content.placeholder='字段内容';content.setAttribute('aria-label','自定义字段内容');content.maxLength=1000;content.value=value;
  const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.setAttribute('aria-label','移除此字段');remove.onclick=()=>{row.remove();roleDirty=true};row.append(key,content,remove);$('roleCustomFields').append(row);
}
function editRole(card){
  if(busy)return toast('请先停止当前任务。');editingRoleId=card?.id||null;
  $('roleEditorTitle').textContent=card?'编辑 '+card.name:'新建角色卡';
  for(const field of roleFields)$('role_'+field).value=card?.[field]||'';
  $('roleCustomFields').replaceChildren();for(const field of card?.custom_fields||[])addCustomRoleField(field.label,field.value);
  $('roleAutoChoices').checked=card?.auto_choices??true;$('roleVisibleChoices').value=String(card?.visible_choices||3);$('deleteRole').classList.toggle('hidden',!card);
  roleDirty=false;$('roleEditorDialog').showModal();$('role_name').focus();
}
function closeRoleEditor(){if(roleDirty&&!confirm('放弃尚未保存的角色修改？'))return;$('roleEditorDialog').close();roleDirty=false}
async function saveRoleCard(start=false){
  if(busy)return toast('请先停止当前任务。');if(!$('roleForm').reportValidity())return;
  const data={};for(const field of roleFields)data[field]=$('role_'+field).value;
  if(editingRoleId)data.id=editingRoleId;data.auto_choices=$('roleAutoChoices').checked;data.visible_choices=Number($('roleVisibleChoices').value);
  data.custom_fields=[...$('roleCustomFields').children].map(row=>({label:row.children[0].value,value:row.children[1].value}));
  const buttons=[$('saveRole'),$('saveStartRole')];buttons.forEach(b=>b.disabled=true);
  try{const {card}=await api('/api/roles/save',data);roleDirty=false;$('roleEditorDialog').close();await refreshRoleCards();toast('角色已保存在本机');if(start)await startRole(card)}catch(e){toast(e.message)}finally{buttons.forEach(b=>b.disabled=false)}
}
async function startRole(card){
  if(busy)return toast('请先停止当前任务。');const result=await api('/api/new',{role_card_id:card.id});
  $('roleLibraryDialog').close();$('roleEditorDialog').close();archivedView=false;
  await refreshChats();await openChat(result.id);$('prompt').value='';$('prompt').dispatchEvent(new Event('input'));$('prompt').focus();
  toast('已开始与 '+card.name+' 的独立角色会话');
}
function renderReplyChoices(node,choices,visible=3,error=''){
  node._replyChoices=(choices||[]).slice(0,5);node._visibleChoices=Math.max(3,Number(visible)||3);
  node.querySelector('.reply-choices')?.remove();if(!choices?.length&&!error)return;
  const area=document.createElement('section');area.className='reply-choices';area.setAttribute('aria-label','可选接话');
  const title=document.createElement('div');title.className='reply-choices-title';title.textContent='✦ 接下来，你可以这样说';area.append(title);
  if(error){const note=document.createElement('small');note.textContent='本轮接话选项未生成，可以继续自由输入。';area.append(note)}
  else{
    const list=document.createElement('div');list.className='reply-choice-list';const count=Math.min(choices.length,Math.max(3,Number(visible)||3));
    choices.slice(0,5).forEach((choice,i)=>{const button=document.createElement('button');button.className='reply-choice'+(i>=count?' hidden':'');button.dataset.choiceIndex=String(i);const num=document.createElement('span');num.textContent=String(i+1).padStart(2,'0');const text=document.createElement('span');text.textContent=choice;button.append(num,text);button.onclick=()=>{if(busy)return toast('请等待本轮完成。');if(node!==[...document.querySelectorAll('.message.assistant')].at(-1))return;$('prompt').value=choice;$('prompt').dispatchEvent(new Event('input'));$('prompt').focus();list.querySelectorAll('button').forEach(b=>b.classList.toggle('picked',b===button))};list.append(button)});area.append(list);
    if(choices.length>count){const expand=document.createElement('button');expand.className='reply-expand';expand.setAttribute('aria-expanded','false');expand.textContent='展开全部 '+choices.length+' 条 ↓';expand.onclick=()=>{const open=expand.getAttribute('aria-expanded')!=='true';expand.setAttribute('aria-expanded',String(open));list.querySelectorAll('[data-choice-index]').forEach(b=>b.classList.toggle('hidden',!open&&Number(b.dataset.choiceIndex)>=count));expand.textContent=open?'收起 · 显示 '+count+' 条 ↑':'展开全部 '+choices.length+' 条 ↓';scrollDown()};area.append(expand)}
  }
  node.querySelector('.bubble').append(area);updateReplyChoiceAvailability();
}
function updateReplyChoiceAvailability(){
  const last=[...document.querySelectorAll('.message.assistant')].at(-1);
  document.querySelectorAll('.reply-choice').forEach(b=>{b.disabled=busy||b.closest('.message')!==last});
  syncReplyShortcuts(last);
}
function hideReplyShortcuts(){
  $('replyShortcuts').classList.add('hidden');$('prompt').closest('.composer-wrap').classList.remove('has-reply-shortcuts');
  $('replyShortcutList').replaceChildren();shortcutMessage=null;shortcutsExpanded=false;
}
function syncReplyShortcuts(last=[...document.querySelectorAll('.message.assistant')].at(-1)){
  if(!activeRole||!last?._replyChoices?.length){hideReplyShortcuts();return}
  if(shortcutMessage!==last){shortcutMessage=last;shortcutsExpanded=false;$('replyShortcutList').replaceChildren();
    last._replyChoices.forEach((choice,i)=>{
      const button=document.createElement('button');button.className='reply-shortcut';button.type='button';button.dataset.choiceIndex=String(i);button.title=choice;button.setAttribute('aria-label','发送可选回复：'+choice);
      const text=document.createElement('span');text.textContent=choice;const arrow=document.createElement('span');arrow.className='reply-shortcut-arrow';arrow.textContent='↗';button.append(text,arrow);
      button.onclick=()=>{
        if(busy||shortcutMessage!==[...document.querySelectorAll('.message.assistant')].at(-1))return;
        if($('prompt').value.trim()&&$('prompt').value.trim()!==choice){toast('输入框里有未发送的内容，请先发送或清空，再使用快捷回复。');$('prompt').focus();return}
        $('prompt').value=choice;$('prompt').dispatchEvent(new Event('input'));send().catch(e=>toast(e.message));
      };$('replyShortcutList').append(button);
    });
  }
  const count=Math.min(last._replyChoices.length,last._visibleChoices);
  $('replyShortcuts').classList.remove('hidden');$('prompt').closest('.composer-wrap').classList.add('has-reply-shortcuts');
  $('replyShortcutList').querySelectorAll('button').forEach(b=>{b.disabled=busy;b.classList.toggle('hidden',!shortcutsExpanded&&Number(b.dataset.choiceIndex)>=count)});
  const expand=$('expandReplyShortcuts');expand.classList.toggle('hidden',count>=last._replyChoices.length);expand.disabled=busy;expand.setAttribute('aria-expanded',String(shortcutsExpanded));
  expand.textContent=shortcutsExpanded?'收起 · 显示 '+count+' 条':'展开全部 '+last._replyChoices.length+' 条';
}
$('expandReplyShortcuts').onclick=()=>{shortcutsExpanded=!shortcutsExpanded;syncReplyShortcuts()};
$('roleLibraryButton').onclick=openRoleLibrary;$('closeRoleLibrary').onclick=()=>$('roleLibraryDialog').close();$('roleFilter').oninput=renderRoleCards;$('createRole').onclick=()=>editRole(null);
$('closeRoleEditor').onclick=closeRoleEditor;$('roleEditorDialog').addEventListener('cancel',e=>{e.preventDefault();closeRoleEditor()});
$('roleForm').addEventListener('input',()=>{roleDirty=true});$('roleForm').onsubmit=e=>{e.preventDefault();saveRoleCard(false)};$('saveStartRole').onclick=()=>saveRoleCard(true);$('addRoleField').onclick=()=>{addCustomRoleField();roleDirty=true};
$('editActiveRole').onclick=()=>editRole(activeRole);$('exitRole').onclick=()=>newChat().catch(e=>toast(e.message));
$('deleteRole').onclick=async()=>{if(busy)return toast('请先停止当前任务。');if(!editingRoleId||!confirm('删除此角色卡？已有对话记录会保留，对应会话将恢复普通助手模式。'))return;try{await api('/api/roles/delete',{id:editingRoleId});roleDirty=false;$('roleEditorDialog').close();await refreshRoleCards();await refreshChats();if(currentChat)await openChat(currentChat);toast('角色卡已删除，历史对话已保留')}catch(e){toast(e.message)}};
