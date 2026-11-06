'use strict';
(() => {
  let csrf = '';
  const $ = id => document.getElementById(id);
  const message = value => { $('message').textContent = value || ''; };
  async function api(url, options = {}) {
    const {headers, ...rest} = options;
    const response = await fetch(url, {credentials: 'same-origin', ...rest, headers: {
      'Accept': 'application/json', ...(options.body ? {'Content-Type':'application/json'} : {}),
      ...(options.method === 'POST' && csrf ? {'X-Atlas-CSRF':csrf} : {}), ...(headers || {})}});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    return data;
  }
  function tile(name, value) {
    const box = document.createElement('div'); box.className='tile';
    const label=document.createElement('div'); label.className='name'; label.textContent=name;
    const detail=document.createElement('div'); detail.className='value'; detail.textContent=String(value);
    box.append(label, detail); return box;
  }
  function row(label, detail, action) {
    const el=document.createElement('div'); el.className='item';
    const info=document.createElement('div'); const name=document.createElement('strong'); name.textContent=label;
    const hint=document.createElement('small'); hint.textContent=detail;
    info.append(name,hint);el.append(info);
    if (action) el.append(action);
    return el;
  }
  const friendly = value => value ? 'Enabled' : 'Disabled';
  async function refresh() {
    const [status, sessions, audit] = await Promise.all([
      api('/api/admin/status'), api('/api/admin/sessions'), api('/api/admin/audit')]);
    const grid=$('statusGrid');grid.replaceChildren(
      tile('Release',status.version),tile('Owner access','Separate password & session'),
      tile('Saved investigations',status.projectCount),
      tile('API token required',friendly(status.legacyApiTokenRequired)),
      tile('Unattended monitoring',friendly(status.monitoringEnabled)),
      tile('Billable lookups',friendly(status.billableLookupsEnabled)),
      tile('Model provider',friendly(status.aiProviderEnabled)),
      tile('Secure cookie',status.secureCookie?'HTTPS / Secure':'Localhost-only HTTP'));
    const list=$('sessionList');list.replaceChildren();
    if(!sessions.length)list.append(row('No active sessions',''));
    sessions.forEach(({session, current})=>{
      const button=document.createElement('button');button.type='button';button.className='button secondary';
      button.textContent=current?'Revoke this session':'Revoke session';
      button.onclick=async()=>{
        if(!window.confirm(`Revoke ${current?'your current':'the selected'} owner session?`)) return;
        try {const result=await api(`/api/admin/sessions/${session.id}/revoke`,{method:'POST'});
          if(result.selfRevoked){signedOut();message('Owner session revoked.');}else{await refresh();message('Session revoked.');}
        } catch(error){message(error.message);}
      };
      list.append(row(`${current?'Current session':'Owner session'} · ${session.id.slice(0,8)}`,
        `Created ${session.createdAt} · Expires ${session.expiresAt}`,button));
    });
    const logs=$('auditList');logs.replaceChildren();
    if(!audit.length)logs.append(row('No owner security events yet',''));
    audit.forEach(event=>logs.append(row(event.operation,`${event.at} · ${event.details}`)));
  }
  function signedIn(){ $('loginView').hidden=true;$('dashboard').hidden=false;$('ownerPassword').value=''; }
  function signedOut(){ csrf='';$('dashboard').hidden=true;$('loginView').hidden=false; }
  async function resume(){
    try{const session=await api('/api/admin/session');csrf=session.csrfToken;signedIn();await refresh();}
    catch{signedOut();}
  }
  $('ownerLogin').addEventListener('submit',async event=>{
    event.preventDefault();message('');
    try{const login=await api('/api/admin/login',{method:'POST',body:JSON.stringify({password:$('ownerPassword').value})});
      csrf=login.csrfToken;signedIn();await refresh();}
    catch(error){message(error.message);}
  });
  $('logout').addEventListener('click',async()=>{
    try{await api('/api/admin/logout',{method:'POST'});signedOut();message('Signed out.');}
    catch(error){message(error.message);}
  });
  void resume();
})();
