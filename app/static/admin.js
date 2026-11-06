'use strict';
(() => {
  let csrf = '';
  const $ = id => document.getElementById(id);
  const message = value => { $('message').textContent = value || ''; };
  async function api(url, options = {}) {
    const {headers, ...rest} = options;
    const response = await fetch(url, {credentials: 'same-origin', ...rest, headers: {
      'Accept': 'application/json', ...(options.body ? {'Content-Type':'application/json'} : {}),
      ...(['POST','PUT','PATCH','DELETE'].includes(options.method) && csrf ? {'X-Atlas-CSRF':csrf} : {}), ...(headers || {})}});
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
      tile('Secure cookie',status.secureCookie?'HTTPS / Secure':'Localhost-only HTTP'),
      tile('Investigation access mode',status.accessMode||'legacy'),
      tile('Owner MFA',friendly(status.ownerMfaEnabled)),
      tile('Enrolled user authenticators',status.userMfaEnrolled),
      tile('Owner recovery codes remaining',status.ownerMfaRecoveryRemaining),
      tile('Recorded access denials',status.accessDenialEvents),
      tile('Recorded failed sign-ins',status.failedSignInEvents));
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
    await refreshOwnerMfa();
    await refreshUsers();
    const logs=$('auditList');logs.replaceChildren();
    if(!audit.length)logs.append(row('No owner security events yet',''));
    audit.forEach(event=>logs.append(row(event.operation,`${event.at} · ${event.details}`)));
  }
  async function refreshUsers(){
    const [users, projects]=await Promise.all([api('/api/admin/users'),api('/api/admin/projects')]);
    const list=$('usersList');list.replaceChildren();
    if(!users.length)list.append(row('No user accounts yet','Create an operator account before enabling user mode.'));
    for(const user of users){
      const container=document.createElement('div');container.className='item';
      const heading=document.createElement('strong');heading.textContent=`${user.username} · ${user.role} · ${user.enabled?'enabled':'disabled'} · MFA ${user.mfaEnabled?'enabled':'off'}`;
      const actions=document.createElement('div');actions.className='access-actions';
      function action(label,fn){const b=document.createElement('button');b.type='button';b.className='button secondary';b.textContent=label;
        b.onclick=async()=>{try{await fn();await refreshUsers();message('User permissions updated.');}catch(e){message(e.message)}};actions.append(b)}
      action(user.enabled?'Disable':'Enable',()=>api(`/api/admin/users/${user.id}/status`,{method:'POST',body:JSON.stringify({enabled:!user.enabled})}));
      if(user.mfaEnabled)action('Reset user MFA',async()=>{
        if(!window.confirm(`Reset MFA for ${user.username} and revoke their sessions?`))return;
        const password=window.prompt('Re-enter your owner password to authorize the reset:');if(!password)return;
        const code=window.prompt('Current owner authenticator or recovery code (leave blank only if not enrolled):')||'';
        await api(`/api/admin/users/${user.id}/mfa/reset`,{method:'POST',body:JSON.stringify({password,code})});
      });
      const resetPassword=document.createElement('input');resetPassword.type='password';
      resetPassword.autocomplete='new-password';resetPassword.placeholder='New password (16+ characters)';
      resetPassword.minLength=16;resetPassword.maxLength=1024;
      resetPassword.setAttribute('aria-label','New password for '+user.username);
      actions.append(resetPassword);
      action('Reset password',async()=>{
        const pw=resetPassword.value;resetPassword.value='';
        if(!pw||pw.length<16)throw Error('Enter a new password of at least 16 characters.');
        await api(`/api/admin/users/${user.id}/password`,{method:'POST',body:JSON.stringify({password:pw})});
      });
      action('Change role',()=>{const role=window.prompt('Account role: operator, analyst, viewer',user.role);
        if(!role)return Promise.resolve();return api(`/api/admin/users/${user.id}/role`,{method:'POST',body:JSON.stringify({role})})});
      const grants=document.createElement('div');
      for(const grant of user.grants){
        const project=projects.find(p=>p.id===grant.projectId);
        action(`Revoke ${project?.title||grant.projectId} (${grant.role})`,()=>api(`/api/admin/users/${user.id}/projects/${grant.projectId}`,{method:'DELETE'}));
      }
      const picker=document.createElement('select');picker.setAttribute('aria-label','Choose investigation for '+user.username);
      const blank=document.createElement('option');blank.value='';blank.textContent='Select investigation';picker.append(blank);
      for(const project of projects){const o=document.createElement('option');o.value=project.id;o.textContent=project.title;picker.append(o)}
      const role=document.createElement('select');role.setAttribute('aria-label','Project permission for '+user.username);
      for(const key of ['viewer','editor']){const o=document.createElement('option');o.value=key;o.textContent=key;role.append(o)}
      const grant=document.createElement('button');grant.className='button';grant.textContent='Grant access';grant.type='button';
      grant.onclick=async()=>{if(!picker.value){message('Choose a project first.');return}
        try{await api(`/api/admin/users/${user.id}/projects/${picker.value}`,{method:'PUT',body:JSON.stringify({role:role.value})});await refreshUsers();message('Project grant saved.')}
        catch(e){message(e.message)}};
      grants.append(picker,role,grant);
      const body=document.createElement('div');body.append(heading,actions,grants);container.append(body);list.append(container);
    }
  }
  $('newUserForm').addEventListener('submit',async event=>{
    event.preventDefault();message('');
    const username=$('newUsername').value.trim(),password=$('newUserPassword').value,role=$('newUserRole').value;
    try{await api('/api/admin/users',{method:'POST',body:JSON.stringify({username,password,role})});
      $('newUserPassword').value='';$('newUsername').value='';await refreshUsers();message('User created. Assign investigations before enabling user mode.')}
    catch(e){message(e.message)}
  });
  function showRecoveryCodes(codes){
    $('ownerMfaCodes').value=codes.join('\n');$('ownerMfaCodesArea').hidden=false;
    message('Copy these recovery codes to a secure location. They will not be shown again.');
  }
  async function refreshOwnerMfa(){
    const data=await api('/api/admin/mfa/status');
    $('ownerMfaStatus').textContent=data.enabled?
      `Enabled · ${data.recoveryCodesRemaining} unused recovery codes`:'Not enabled';
    $('ownerMfaEnroll').hidden=data.enabled;
    $('ownerMfaExisting').hidden=!data.enabled;
    if(data.enabled)$('ownerMfaSetup').hidden=true;
  }
  $('ownerMfaEnroll').onclick=async()=>{
    try{const data=await api('/api/admin/mfa/enroll',{method:'POST'});
      $('ownerMfaSecret').value=data.secret;$('ownerMfaSetup').hidden=false;
      message('Set up your authenticator, then enter its current six-digit code.');}
    catch(e){message(e.message)}
  };
  $('ownerMfaConfirm').onclick=async()=>{
    try{const data=await api('/api/admin/mfa/confirm',{method:'POST',
      body:JSON.stringify({code:$('ownerMfaConfirmCode').value.trim()})});
      showRecoveryCodes(data.recoveryCodes);
      // Keep codes visible until owner confirms storage; session is now revoked.
      $('ownerMfaSetup').hidden=true;$('ownerMfaSecret').value='';
      $('ownerMfaConfirmCode').value='';$('ownerMfaExisting').hidden=true;
      $('ownerMfaEnroll').hidden=true;
      message('MFA enabled. Save the recovery codes, then sign in again with a NEW authenticator code.');
    }catch(e){message(e.message)}
  };
  $('ownerMfaSaved').onclick=()=>{
    $('ownerMfaCodes').value='';$('ownerMfaCodesArea').hidden=true;signedOut();
    message('Recovery codes cleared from this page. Sign in with your owner password and authenticator.');
  };
  $('ownerMfaRotate').onclick=async()=>{
    try{const data=await api('/api/admin/mfa/recovery/regenerate',{method:'POST',
      body:JSON.stringify({code:$('ownerMfaCurrentCode').value.trim()})});
      $('ownerMfaCurrentCode').value='';showRecoveryCodes(data.recoveryCodes);await refreshOwnerMfa();}
    catch(e){message(e.message)}
  };
  $('ownerMfaDisable').onclick=async()=>{
    if(!window.confirm('Disable owner MFA and revoke all owner sessions?'))return;
    try{await api('/api/admin/mfa/disable',{method:'POST',
      body:JSON.stringify({code:$('ownerMfaCurrentCode').value.trim()})});
      $('ownerMfaCurrentCode').value='';signedOut();message('Owner MFA disabled. Sign in again.');}
    catch(e){message(e.message)}
  };
  function signedIn(){ $('loginView').hidden=true;$('dashboard').hidden=false;$('ownerPassword').value='';$('ownerMfaCode').value=''; }
  function signedOut(){ csrf='';$('dashboard').hidden=true;$('loginView').hidden=false;
    $('ownerMfaCodes').value='';$('ownerMfaCodesArea').hidden=true;$('ownerMfaSecret').value='';$('ownerMfaSetup').hidden=true; }
  async function resume(){
    try{const session=await api('/api/admin/session');csrf=session.csrfToken;signedIn();await refresh();}
    catch{signedOut();}
  }
  $('ownerLogin').addEventListener('submit',async event=>{
    event.preventDefault();message('');
    try{const login=await api('/api/admin/login',{method:'POST',body:JSON.stringify({password:$('ownerPassword').value,code:$('ownerMfaCode').value.trim()})});
      csrf=login.csrfToken;signedIn();await refresh();}
    catch(error){message(error.message);}
  });
  $('logout').addEventListener('click',async()=>{
    try{await api('/api/admin/logout',{method:'POST'});signedOut();message('Signed out.');}
    catch(error){message(error.message);}
  });
  void resume();
})();
