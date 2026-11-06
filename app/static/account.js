'use strict';
(() => {
  let csrf = '';
  const $ = id => document.getElementById(id);
  const message = text => {$('message').textContent = text || ''};
  async function api(path, options={}) {
    const res = await fetch(path,{credentials:'same-origin',...options,headers:{
      'Accept':'application/json',...(options.body?{'Content-Type':'application/json'}:{}),
      ...(['POST','PUT','DELETE'].includes(options.method)&&csrf?{'X-Atlas-CSRF':csrf}: {})}});
    const data=await res.json().catch(()=>({}));
    if(!res.ok)throw Error(data.detail||`HTTP ${res.status}`);
    return data;
  }
  const clearCodes=()=>{$('codes').value='';$('recovery').hidden=true};
  const showCodes=values=>{$('codes').value=values.join('\n');$('recovery').hidden=false;
    message('Save all recovery codes securely before leaving this screen.');};
  async function refresh() {
    const data=await api('/api/access/mfa/status');
    $('accountStatus').textContent=data.enabled?
      `MFA enabled · ${data.recoveryCodesRemaining} recovery codes unused`:'MFA not enabled';
    $('startEnroll').hidden=data.enabled;$('existing').hidden=!data.enabled;
    if(data.enabled)$('setup').hidden=true;
  }
  async function refreshSessions(){
    const sessions=await api('/api/access/sessions');
    $('sessions').replaceChildren();
    for(const session of sessions){
      const row=document.createElement('div');row.className='item';
      const label=document.createElement('span');label.textContent=`${session.current?'Current session':'Session'} · ${session.id.slice(0,8)} · Last active ${session.lastSeenAt||'unknown'}`;
      const button=document.createElement('button');button.className='button secondary';button.type='button';button.textContent='Revoke';
      button.onclick=async()=>{if(!window.confirm('Revoke this browser session?'))return;
        try{const result=await api(`/api/access/sessions/${session.id}/revoke`,{method:'POST'});
          if(result.selfRevoked){csrf='';$('accountStatus').textContent='Session revoked. Sign in to Atlas again.';}
          else await refreshSessions();message('Session revoked.');
        }catch(error){message(error.message)}};
      row.append(label,button);$('sessions').append(row);
    }
  }
  $('startEnroll').onclick=async()=>{try{const data=await api('/api/access/mfa/enroll',{method:'POST'});
    $('mfaSecret').value=data.secret;$('setup').hidden=false;
    message('Enter the displayed secret in an authenticator app, then confirm with a six-digit code.');
  }catch(e){message(e.message)}};
  $('confirm').onclick=async()=>{try{const data=await api('/api/access/mfa/confirm',{method:'POST',
    body:JSON.stringify({code:$('confirmCode').value.trim()})});
    $('setup').hidden=true;$('mfaSecret').value='';$('confirmCode').value='';$('startEnroll').hidden=true;
    showCodes(data.recoveryCodes);
    message('MFA enabled and old sessions revoked. Save the codes, then sign in again with a new code.');
  }catch(e){message(e.message)}};
  $('rotate').onclick=async()=>{try{const data=await api('/api/access/mfa/recovery/regenerate',{method:'POST',
    body:JSON.stringify({code:$('currentCode').value.trim()})});
    $('currentCode').value='';showCodes(data.recoveryCodes);await refresh();
  }catch(e){message(e.message)}};
  $('disable').onclick=async()=>{if(!window.confirm('Disable MFA and sign out all sessions?'))return;
    try{await api('/api/access/mfa/disable',{method:'POST',body:JSON.stringify({code:$('currentCode').value.trim()})});
      clearCodes();message('MFA disabled. Sign in to Atlas again.');$('existing').hidden=true;
    }catch(e){message(e.message)}};
  $('saved').onclick=()=>{clearCodes();message('Recovery codes cleared. Sign in to Atlas using a new authenticator code.')};
  (async()=>{try{const session=await api('/api/access/session');csrf=session.csrfToken;
    await refresh();await refreshSessions();}catch(e){$('accountStatus').textContent='Sign in to Atlas first, then return here.';message(e.message)}})();
})();
