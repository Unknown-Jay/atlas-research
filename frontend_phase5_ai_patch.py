"""Add a read-only AI assistant dialog after the v0.6 evidence review UI."""
from pathlib import Path
p = Path(__file__).parent / 'app/static/index.html'
html = p.read_text().replace('v0.6', 'v0.7')
anchor = 'void initializeBackend();'
assert html.count(anchor) == 1
script = r'''
// ========== Phase 5.2: optional evidence-bounded AI assistance ==========
const aiButton=document.createElement('button');aiButton.type='button';aiButton.className='button quiet';aiButton.textContent='AI assistant';
evidenceButton.insertAdjacentElement('afterend',aiButton);
const aiOverlay=document.createElement('div');aiOverlay.className='modalback';aiOverlay.setAttribute('role','presentation');
const aiModal=document.createElement('section');aiModal.className='modal ai-assistant';aiModal.setAttribute('role','dialog');aiModal.setAttribute('aria-modal','true');aiModal.setAttribute('aria-labelledby','aiTitle');
const aiHeader=document.createElement('div');aiHeader.className='modalhead';
const aiTitle=document.createElement('h2');aiTitle.className='modaltitle';aiTitle.id='aiTitle';aiTitle.textContent='Research assistant';
const aiClose=document.createElement('button');aiClose.className='close';aiClose.type='button';aiClose.setAttribute('aria-label','Close research assistant');aiClose.textContent='×';
aiHeader.append(aiTitle,aiClose);
const aiNote=document.createElement('p');aiNote.className='fineprint';aiNote.textContent='Read-only · Analyzes saved graph records, not the live web. If OpenAI is enabled, relevant graph content is sent to the provider.';
const aiForm=document.createElement('form');aiForm.className='ai-form';
const aiLabel=document.createElement('label');aiLabel.className='formlabel';aiLabel.setAttribute('for','aiQuestion');aiLabel.textContent='Ask about this investigation';
const aiQuestion=document.createElement('textarea');aiQuestion.className='input';aiQuestion.id='aiQuestion';aiQuestion.maxLength=800;aiQuestion.required=true;aiQuestion.minLength=5;aiQuestion.rows=3;aiQuestion.placeholder='Which connections are weakly evidenced, and what should I verify next?';
const aiSubmit=document.createElement('button');aiSubmit.className='button primary';aiSubmit.type='submit';aiSubmit.textContent='Analyze saved graph';
aiForm.append(aiLabel,aiQuestion,aiSubmit);
const aiOutput=document.createElement('section');aiOutput.className='ai-output';aiOutput.setAttribute('aria-live','polite');
aiModal.append(aiHeader,aiNote,aiForm,aiOutput);aiOverlay.append(aiModal);document.body.append(aiOverlay);
function closeAi(){aiOverlay.classList.remove('open');aiButton.focus()}
aiClose.onclick=closeAi;aiOverlay.addEventListener('click',ev=>{if(ev.target===aiOverlay)closeAi()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&aiOverlay.classList.contains('open'))closeAi()});
function aiText(tag,text,cls){const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el}
aiButton.onclick=async()=>{
 aiOverlay.classList.add('open');aiOutput.replaceChildren(aiText('p','Checking model configuration…','fineprint'));
 try{
   const cfg=await api('/api/assistant/status');
   const message=cfg.configured?`Provider: ${cfg.provider} · Model: ${cfg.model}`:'No AI provider is configured. See docs/AI_ASSISTANT.md to enable Ollama or OpenAI.';
   aiOutput.replaceChildren(aiText('p',message,'fineprint'));
   aiSubmit.disabled=!cfg.configured;
 }catch(err){aiSubmit.disabled=true;aiOutput.replaceChildren(aiText('p','Unable to check assistant: '+err.message,'fineprint'))}
 aiQuestion.focus();
};
aiForm.addEventListener('submit',async ev=>{
 ev.preventDefault();if(aiSubmit.disabled)return;
 aiSubmit.disabled=true;aiOutput.replaceChildren(aiText('p','Analyzing the latest saved graph…','subtle'));
 try{
   if(!serverReady||!activeProjectId)throw Error('Sign in and open a project first.');
   await settleWrites();
   const id=activeProjectId;
   const result=await api(`/api/projects/${encodeURIComponent(id)}/assistant`,{method:'POST',body:JSON.stringify({question:aiQuestion.value})});
   if(activeProjectId!==id)throw Error('The project changed. Please try again.');
   aiOutput.replaceChildren();
   aiOutput.append(aiText('p',`${result.provider} · ${result.model} · graph v${result.graphVersion}`,'fineprint'));
   if(result.partialGraph)aiOutput.append(aiText('p','Note: This is an analysis of a limited graph excerpt. Narrow your question or split large investigations.','ai-warning'));
   aiOutput.append(aiText('div',result.answer,'ai-answer'));
   const refs=Array.isArray(result.references)?result.references:[];
   aiOutput.append(aiText('h3',`Referenced graph records (${refs.length})`,'evidence-section'));
   if(!refs.length)aiOutput.append(aiText('p','No matching graph reference tags were found in the answer. Treat it as unsupported until checked.','ai-warning'));
   for(const r of refs){
    const section=document.createElement('article');section.className='evidence-item';
    section.append(aiText('strong',`[${r.ref}] ${r.from} — ${r.relationship} → ${r.to}`));
    section.append(aiText('p',`Confidence label: ${r.confidence} · ${r.citation||'No citation recorded'}`,'fineprint'));
    if(/^https:\/\//i.test(r.url||'')){
      const a=document.createElement('a');a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Open source record ↗';section.append(a);
    }
    aiOutput.append(section);
   }
   aiOutput.append(aiText('p',result.note,'fineprint'));
 }catch(err){aiOutput.replaceChildren(aiText('p','Assistant error: '+err.message,'ai-warning'))}
 finally{aiSubmit.disabled=false}
});
'''
html = html.replace(anchor, script + '\n' + anchor)
html = html.replace('</style>', '''
.ai-assistant{width:min(760px,100%);max-height:92vh;}
.ai-form{display:flex;flex-direction:column;gap:10px;}
.ai-form button{align-self:flex-start;}
.ai-output{margin-top:20px;}
.ai-answer{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;line-height:1.7;padding:16px;background:#101e2e;border:1px solid #32475a;border-radius:10px;}
.ai-warning{font-size:12px;padding:10px;color:#ffd49a;border:1px solid #825a28;border-radius:7px;}
</style>''')
p.write_text(html)
print('Phase 5.2 AI assistant panel generated:', p)
