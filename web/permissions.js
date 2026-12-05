'use strict';
(() => {
  const saved = JSON.parse(localStorage.getItem('qwen-settings') || '{}');
  const modes = {ask:'请求批准', auto:'帮我批准', full:'完全访问权限', custom:'自定义'};
  let mode = Object.hasOwn(modes, saved.permission_mode) ? saved.permission_mode : 'auto';
  let custom = {web:true, files:true, shell:true, desktop:true, media:true, file_scope:'workspace', approval:'ask', ...(saved.permission_custom || {})};
  const button = document.getElementById('permissionButton');
  const popup = document.getElementById('permissionMenu');
  const dialog = document.getElementById('customPermissions');
  const update = () => {
    button.textContent = '♧ ' + modes[mode] + ' ▾';
    button.classList.toggle('full-access', mode === 'full');
    button.title = modes[mode] + ' · 从下一条消息生效';
    document.querySelectorAll('[data-permission-mode]').forEach(row => row.setAttribute('aria-checked', String(row.dataset.permissionMode === mode)));
  };
  const close = () => {popup.hidden = true; button.setAttribute('aria-expanded','false');};
  const save = () => {update(); saveSettings();};
  button.onclick = event => {
    event.stopPropagation();
    const opening = popup.hidden;
    close();
    if (opening) {
      popup.hidden = false;
      const rect = button.getBoundingClientRect();
      popup.style.left = Math.max(12, Math.min(rect.left, innerWidth - 334)) + 'px';
      popup.style.bottom = Math.max(12, innerHeight - rect.top + 8) + 'px';
      button.setAttribute('aria-expanded','true');
      popup.querySelector('[aria-checked="true"]')?.focus();
    }
  };
  document.querySelectorAll('[data-permission-mode]').forEach(row => row.onclick = () => {
    const next = row.dataset.permissionMode;
    close();
    if (next === 'custom') {
      for (const key of ['web','files','shell','desktop','media']) document.getElementById('custom_' + key).checked = custom[key];
      document.getElementById('customScope').value = custom.file_scope;
      document.getElementById('customApproval').value = custom.approval;
      dialog.showModal();
      return;
    }
    mode = next; save();
    toast('权限已切换为' + modes[mode] + (busy ? '，下一条消息生效。' : '。'));
  });
  document.getElementById('saveCustomPermissions').onclick = () => {
    for (const key of ['web','files','shell','desktop','media']) custom[key] = document.getElementById('custom_' + key).checked;
    custom.file_scope = document.getElementById('customScope').value;
    custom.approval = document.getElementById('customApproval').value;
    mode = 'custom'; save(); dialog.close(); toast('自定义权限已保存，下一条消息生效。');
  };
  document.getElementById('closeCustomPermissions').onclick = () => dialog.close();
  document.addEventListener('click', event => {if (!popup.contains(event.target) && event.target !== button) close();});
  document.addEventListener('keydown', event => {if (event.key === 'Escape') close();});
  window.deepSeaPermissions = {snapshot: () => ({permission_mode:mode, permission_custom:{...custom}})};
  update();
})();
