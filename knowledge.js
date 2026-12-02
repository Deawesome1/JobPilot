'use strict';
let bankData={questions:[],pending:[]};
const qel=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e};
function btn(text,fn){let b=qel('button',text);b.type='button';b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){notify(e.message)}finally{b.disabled=false}};return b}
function field(label,value,area=false){let wrap=qel('label',label),input=qel(area?'textarea':'input');input.value=value||'';wrap.append(input);return [wrap,input]}
async function refreshKnowledge(){bankData=await api('bank');renderBank();let rs=await api('resumes');renderResumes(rs)}
window.loadKnowledge=refreshKnowledge;
function renderResumes(rs){
  let host=$('resumeKnowledge');host.replaceChildren();
  for(const r of rs){let card=qel('article');card.className='panel';card.append(qel('h3',r.name),qel('p',r.available?'Available locally':'File missing'));
    const [nl,name]=field('Display name',r.name),[rl,roles]=field('Preferred job-title tags (comma separated)',r.roles.join(', '));card.append(nl,rl);
    let tags=qel('details');tags.append(qel('summary','Detected job families and role scores'));
    for(const [group,data] of Object.entries(r.tags))tags.append(qel('p',group+' — '+data.score+'/100 · '+data.skills.join(', ')));
    for(const role of r.role_scores)tags.append(qel('p',role.title+' · '+role.score+'/100'));
    card.append(tags,btn('Save résumé tags',async()=>{await api('resume-edit',{id:r.id,name:name.value,roles:roles.value.split(',')});await refreshKnowledge();await refresh()}),btn('Remove from résumé library',async()=>{if(!confirm('Remove this résumé from selection? The original uploaded file remains on disk.'))return;await api('resume-edit',{id:r.id,remove:true});showProfile(await api('profile'));await refreshKnowledge();await refresh()}));host.append(card);
  }
  if(!rs.length)host.append(qel('p','No résumés imported.'));
}
function renderBank(){
  let query=$('bankSearch').value.toLowerCase().trim(),overview=$('bankOverview'),other=$('bankOther');overview.replaceChildren();other.replaceChildren();
  $('bankCount').textContent=bankData.questions.filter(x=>x.answer).length+' answered / '+bankData.questions.length+' questions · '+bankData.pending.length+' pending';
  if(query)$('bankMore').open=true;
  for(const q of bankData.questions){
    if(query&&![q.label,q.category,...q.aliases].join(' ').toLowerCase().includes(query))continue;
    let card=qel('article');card.className='panel';card.append(qel('h3',q.label),qel('p',q.category+(q.answer?' · Answered':' · Not answered')));
    const [al,answer]=field('Answer',q.answer,true);answer.disabled=!q.reusable||!!(q.field_key&&bankData.profile_review_required);card.append(al);
    if(!q.reusable)card.append(qel('p','Answer for each employer; not reusable.'));
    const [ll,label]=field('Question wording',q.label),[cl,category]=field('Category',q.category);let details=qel('details');details.append(qel('summary','Edit wording and aliases'),ll,cl);
    let pin=qel('input');pin.type='checkbox';pin.checked=!!q.overview;let pinLabel=qel('label','Show in overview ');pinLabel.append(pin);details.append(pinLabel);
    if(q.reusable)details.append(btn('Add equivalent wording',async()=>{let alias=prompt('Equivalent wording for this question');if(!alias)return;if(!confirm('Confirm these have the same meaning?'))return;await api('bank-alias-add',{id:q.id,label:alias});await refreshKnowledge()}));
    for(const alias of q.aliases){let line=qel('p',alias+' ');line.append(btn('Remove alias',async()=>{await api('bank-alias-delete',{id:q.id,label:alias});await refreshKnowledge()}));details.append(line)}
    card.append(details,btn('Save question',async()=>{await api('bank-edit',{id:q.id,answer:answer.value,label:label.value,category:category.value,overview:pin.checked});showProfile(await api('profile'));await refreshKnowledge()}),
      btn('Delete question',async()=>{if(!confirm('Remove this question from the bank and prevent automatic reuse? Linked contact facts remain in the profile.'))return;await api('bank-delete',{id:q.id});await refreshKnowledge()}));
    (q.overview?overview:other).append(card);
  }
  let host=$('bankPending');host.replaceChildren();
  for(const q of bankData.pending){let card=qel('article');card.className='panel';card.append(qel('h3',q.label),qel('p',q.origin||'Imported legacy answer'),qel('p',q.ai_note||'Compare the suggested questions or choose another canonical question.'));
    let [al,answer]=field('Proposed answer (optional)',q.answer,true);card.append(al);
    let select=qel('select');select.append(new Option('Choose equivalent question…',''));let candidates=new Set(q.candidates);
    for(const item of [...bankData.questions].filter(x=>x.reusable).sort((a,b)=>Number(candidates.has(b.id))-Number(candidates.has(a.id))))select.append(new Option((candidates.has(item.id)?'Suggested: ':'')+item.label,item.id));
    card.append(select,btn('Same question — merge alias',async()=>{if(!select.value)throw Error('Choose the equivalent question');if(!confirm('Treat these questions as the same fact from now on?'))return;await api('bank-resolve',{id:q.id,decision:'merge',target:select.value,answer:answer.value});await refreshKnowledge()}),btn('Different — create question',async()=>{await api('bank-resolve',{id:q.id,decision:'new',answer:answer.value});await refreshKnowledge()}),btn('Ignore',async()=>{await api('bank-resolve',{id:q.id,decision:'ignore'});await refreshKnowledge()}));host.append(card);
  }
  if(!bankData.pending.length)host.append(qel('p','No questions awaiting review.'));
}
$('bankSearch').oninput=renderBank;
$('bankRefresh').onclick=()=>refreshKnowledge().catch(e=>notify(e.message));
$('bankAnalyze').onclick=async()=>{const b=$('bankAnalyze');b.disabled=true;try{const r=await api('bank-analyze',{});notify('AI reviewed '+r.reviewed+' pending questions. Confirm any proposed equivalence yourself.');await refreshKnowledge()}catch(e){notify(e.message)}finally{b.disabled=false}};
$('bankAdd').onclick=async()=>{let label=prompt('New reusable question');if(!label)return;try{await api('bank-create',{label});await refreshKnowledge()}catch(e){notify(e.message)}};
document.querySelector('nav button[data-tab="profile"]').addEventListener('click',()=>refreshKnowledge().catch(e=>notify(e.message)));
refreshKnowledge().catch(e=>notify(e.message));
