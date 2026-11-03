"""Phase 5 pilot: read-only, provenance-first graph review UI.

Applied after the Phase 4 login patch so the analysis uses the existing Bearer
API helper, active-project ID, and save synchronization.
"""
from pathlib import Path

path = Path(__file__).parent / "app/static/index.html"
html = path.read_text().replace("v0.5", "v0.6")
anchor = "void initializeBackend();"
assert html.count(anchor) == 1
script = r'''
// ============ Phase 5 pilot: deterministic evidence review ============
const evidenceButton=document.createElement('button');
evidenceButton.type='button';evidenceButton.className='button quiet';
evidenceButton.textContent='Evidence review';
$('exportJson').insertAdjacentElement('beforebegin',evidenceButton);
const evidenceOverlay=document.createElement('div');
evidenceOverlay.className='modalback';evidenceOverlay.setAttribute('role','presentation');
const evidenceModal=document.createElement('section');
evidenceModal.className='modal evidence-review';
evidenceModal.setAttribute('role','dialog');
evidenceModal.setAttribute('aria-modal','true');
evidenceModal.setAttribute('aria-labelledby','evidenceTitle');
const evidenceHeader=document.createElement('div');evidenceHeader.className='modalhead';
const evidenceTitle=document.createElement('h2');evidenceTitle.className='modaltitle';
evidenceTitle.id='evidenceTitle';evidenceTitle.textContent='Evidence review';
const evidenceClose=document.createElement('button');evidenceClose.className='close';
evidenceClose.type='button';evidenceClose.setAttribute('aria-label','Close evidence review');
evidenceClose.textContent='×';
evidenceHeader.append(evidenceTitle,evidenceClose);
const evidenceContents=document.createElement('div');evidenceContents.id='evidenceContents';
evidenceContents.setAttribute('aria-live','polite');
evidenceModal.append(evidenceHeader,evidenceContents);evidenceOverlay.append(evidenceModal);
document.body.append(evidenceOverlay);
function closeEvidenceReview(){evidenceOverlay.classList.remove('open');evidenceButton.focus()}
evidenceClose.onclick=closeEvidenceReview;
evidenceOverlay.addEventListener('click',ev=>{if(ev.target===evidenceOverlay)closeEvidenceReview()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&evidenceOverlay.classList.contains('open'))closeEvidenceReview()});
function evidenceElement(tag,text,className=''){
 const el=document.createElement(tag);if(className)el.className=className;
 el.textContent=text;return el;
}
function showEvidenceReport(report){
 evidenceContents.replaceChildren();
 const summary=report.summary;
 evidenceContents.append(evidenceElement('p',
  `Saved project: ${report.title} · database version ${report.version}`, 'subtle'));
 const metrics=document.createElement('div');metrics.className='evidence-metrics';
 for(const [name,value] of [
  ['Entities',summary.entities],['Relationships',summary.relationships],
  ['Unverified',summary.unverified],['Missing sources',summary.relationshipsMissingSources],
  ['Isolated',summary.isolatedEntities],['Total review items',report.totalIssues]
 ]){
  const tile=document.createElement('div');tile.className='evidence-tile';
  tile.append(evidenceElement('strong',String(value)),evidenceElement('span',name));metrics.append(tile);
 }
 evidenceContents.append(metrics);
 evidenceContents.append(evidenceElement('p',report.methodology,'fineprint'));
 evidenceContents.append(evidenceElement('h3','Suggested research checks','evidence-section'));
 for(const recommendation of report.recommendations){
  const card=document.createElement('article');card.className='evidence-item';
  card.append(evidenceElement('strong',recommendation.title),evidenceElement('p',recommendation.detail));
  evidenceContents.append(card);
 }
 evidenceContents.append(evidenceElement('h3','Review items','evidence-section'));
 if(report.issues.length===0){evidenceContents.append(evidenceElement('p',
  'No issues detected by these checks. The underlying claims still require human verification.','fineprint'));}
 for(const issue of report.issues){
  const card=document.createElement('article');card.className='evidence-item';
  card.append(evidenceElement('strong',`${issue.severity.toUpperCase()} · ${issue.title}`));
  const labels=[issue.sourceLabel,issue.targetLabel].filter(Boolean).join(' → ');
  const subject=labels||issue.entityLabel||'Graph';
  card.append(evidenceElement('p',subject,'evidence-subject'),evidenceElement('p',issue.detail));
  card.append(evidenceElement('p','Suggested check: '+issue.action,'fineprint'));
  if(issue.edgeId)card.append(evidenceElement('small','Relationship ID: '+issue.edgeId,'fineprint'));
  else if(issue.entityId)card.append(evidenceElement('small','Entity ID: '+issue.entityId,'fineprint'));
  evidenceContents.append(card);
 }
 if(report.issuesTruncated){evidenceContents.append(evidenceElement('p',
  `Showing the first ${report.issues.length} of ${report.totalIssues} checks.`, 'fineprint'));}
}
evidenceButton.onclick=async()=>{
 evidenceOverlay.classList.add('open');evidenceContents.replaceChildren(
  evidenceElement('p','Reviewing the saved investigation…','subtle'));
 try{
  if(!serverReady||!activeProjectId)throw Error('Sign in and open a project first.');
  await settleWrites(); // Never present stale, locally unsaved changes as analyzed.
  const id=activeProjectId;
  const result=await api(`/api/projects/${encodeURIComponent(id)}/analysis`);
  if(activeProjectId!==id)throw Error('Project changed while reviewing. Please retry.');
  showEvidenceReport(result);
 }catch(err){evidenceContents.replaceChildren(evidenceElement('p',
  'Unable to review saved graph: '+err.message,'transformnote'));}
};
'''
html = html.replace(anchor, script + "\n" + anchor)
html=html.replace('</style>', '''
.evidence-review{width:min(760px,100%);max-height:90vh;}
.evidence-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin:16px 0;}
.evidence-tile{border:1px solid #354c61;background:#1b3041;border-radius:9px;padding:10px;}
.evidence-tile strong{font-size:19px;display:block;color:#d6fff4;}
.evidence-tile span{font-size:11px;color:#a4b5c6;}
.evidence-section{margin:21px 0 9px;font-size:14px;}
.evidence-item{padding:11px 13px;border:1px solid #31475b;border-radius:9px;margin:8px 0;}
.evidence-item strong{font-size:12px;}.evidence-item p{font-size:12px;margin:6px 0;overflow-wrap:anywhere;}
.evidence-subject{color:#91d9d1;}
@media(max-width:600px){.evidence-metrics{grid-template-columns:repeat(2,minmax(0,1fr));}}
</style>''')
path.write_text(html)
print('Phase 5 evidence-review panel generated:',path)
