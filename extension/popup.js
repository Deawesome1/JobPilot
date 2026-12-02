'use strict';
const api=globalThis.browser||globalThis.chrome, $=id=>document.getElementById(id);
const norm=s=>String(s||'').toLowerCase().trim().replace(/\s+/g,' ').replace(/[*:]+$/,'').trim();
const blocked=/\b(?:password|passcode|social security|ssn|passport|driver.s licen[cs]e|bank account|credit card|date of birth|birth date|race|ethnicity|religion|gender|disability|veteran|signature|certify|agree|consent|acknowledge|terms and conditions|privacy policy|criminal history|captcha|verification code|one.time code)\b/i;
const aliases={
 name:['full name','name','legal name'],first_name:['first name','given name'],last_name:['last name','family name','surname'],
 email:['email','email address','e-mail'],phone:['phone','phone number','mobile phone','telephone'],city:['city'],state:['state','state/province'],
 postal_code:['zip','zip code','postal code'],country:['country','country of residence'],linkedin:['linkedin','linkedin profile','linkedin url','linkedin profile url'],
 github:['github','github url','github profile'],website:['website','portfolio','portfolio url','personal website'],school:['school','university','college','school name'],
 degree:['degree','degree type'],major:['major','field of study'],graduation_year:['graduation year','year of graduation']};
const ac={name:'name','given-name':'first_name','family-name':'last_name',email:'email',tel:'phone','address-level2':'city','address-level1':'state','postal-code':'postal_code','country-name':'country',url:'website'};
let snapshot=null, tabId=null, fields=[], memory={fields:{},answers:{},sites:{}};
function status(t){$('status').textContent=t}
async function load(){const x=await api.storage.local.get('jobpilot');memory=x.jobpilot||{fields:{},answers:{},sites:{}}}
async function store(){await api.storage.local.set({jobpilot:memory})}
async function active(){const [t]=await api.tabs.query({active:true,currentWindow:true});if(!t||t.id==null)throw Error('No active tab');return t}
async function inject(t,func,args=[]){const result=await api.scripting.executeScript({target:{tabId:t.id},func,args});if(!result.length)throw Error('No result from page');return result[0].result}
function dashboard(action,data){
    if(location.origin!=='http://127.0.0.1:8795')throw Error('Open JobPilot at http://127.0.0.1:8795 first');
    const token=document.querySelector('meta[name=jobpilot-token]')?.content;
    if(!token)throw Error('This is not the JobPilot dashboard');
    const headers={'X-JobPilot-Token':token,'Content-Type':'application/json'};
    const endpoints={import:['extension-profile','GET'],bank:['bank','GET'],observe:['bank-observe','POST'],edit:['bank-edit','POST'],pending:['bank-pending-answer','POST'],analyze:['bank-analyze','POST'],rank:['resume-rank','POST']};const [path,method]=endpoints[action];
    return fetch('/api/'+path,{method,headers,...(method==='GET'?{}:{body:JSON.stringify(data)})}).then(async r=>{let d=await r.json();if(!r.ok)throw Error(d.error||'Dashboard request failed');return d});
}
async function bridge(action,data={}){const tabs=await api.tabs.query({url:'http://127.0.0.1/*'});const t=tabs.find(x=>{try{return new URL(x.url).origin==='http://127.0.0.1:8795'}catch{return false}});if(!t)throw Error('Keep JobPilot dashboard open at http://127.0.0.1:8795');return inject(t,dashboard,[action,data])}
let mapping={},bankCache={questions:[],pending:[]};
// Runs only in the active page, on explicit user invocation. Never reads existing field values.
function inspectPage(action,expected,plan){
    const norm=s=>String(s||'').toLowerCase().trim().replace(/\s+/g,' ').replace(/[*:]+$/,'').trim();
    const blocked=/\b(?:password|passcode|social security|ssn|passport|driver.s licen[cs]e|bank account|credit card|date of birth|birth date|race|ethnicity|religion|gender|disability|veteran|signature|certify|agree|consent|acknowledge|terms and conditions|privacy policy|criminal history|captcha|verification code|one.time code)\b/i;
    if(location.protocol!=='https:')return {error:'Only HTTPS application pages are supported'};
    const nodes=[...document.querySelectorAll('input,textarea,select')].slice(0,500);
    const visible=e=>!e.disabled&&!e.readOnly&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'&&getComputedStyle(e).display!=='none';
    function meta(e,i){
        if(!visible(e))return null;
        const type=e.tagName==='SELECT'?'select':e.tagName==='TEXTAREA'?'textarea':(e.type||'text');
        if(!['select','textarea','text','email','tel','url','number','date'].includes(type)||e.multiple)return null;
        const label=norm([...(e.labels||[])].map(l=>l.innerText).filter(Boolean).join(' ')||e.getAttribute('aria-label')||
            (e.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' '));
        const autocomplete=(e.getAttribute('autocomplete')||'').split(/\s+/).pop();
        if(!label||label.length>300||blocked.test([label,e.name,e.id,autocomplete].join(' '))||/^(?:current-password|new-password|one-time-code|cc-)/.test(autocomplete))return null;
        const options=type==='select'?[...e.options].filter(o=>!o.disabled&&o.value).map(o=>o.label):[];
        return {i,label,type,autocomplete,options,required:e.required||e.getAttribute('aria-required')==='true',filled:!!e.value};
    }
    const found=nodes.map(meta).filter(Boolean), counts={};for(const m of found)counts[m.label]=(counts[m.label]||0)+1;
    const unique=found.filter(m=>counts[m.label]===1);
    const heading=[document.title,...[...document.querySelectorAll('h1,h2,legend,button[type=submit]')].slice(0,30).map(e=>e.innerText)].join(' ');
    const ats=/(?:greenhouse|lever|ashbyhq|smartrecruiters|myworkdayjobs|workable|icims|jobvite|bamboohr)/i.test(location.hostname);
    const signal=/\b(?:apply|application|applicant|career|candidate|resume|résumé|cover letter|employment)\b/i.test(heading)||/\/(?:jobs?|careers?|apply|applications?)(?:\/|$)/i.test(location.pathname);
    const contact=unique.some(m=>/email|phone|name/.test(m.label)), resume=nodes.some(e=>e.type==='file'&&visible(e));
    if(!((signal||ats)&&(contact||resume)&&unique.length>=2))return {error:'No recognizable application form in the main frame. Open the actual application step.'};
    if(action==='scan')return {url:location.href,origin:location.origin,fields:unique,jobTitle:(document.querySelector('h1')?.innerText||document.title).slice(0,200),jobContext:[...document.querySelectorAll('[itemprop="description"],#job-description,.job-description,[data-testid="job-description"]')].filter(e=>!e.querySelector('form,input,textarea,select')).slice(0,3).map(e=>e.innerText).join(' ').slice(0,5000),signal:ats?'Recruiting platform':'Application-like form'};
    if(expected!==location.href)return {error:'Page changed; scan again'};
    let filled=0,skipped=0;
    for(const item of plan){
        const m=unique.find(x=>x.i===item.i&&x.label===item.label&&x.type===item.type), e=nodes[item.i];
        if(!m||!e||e.value||typeof item.value!=='string'||!item.value||item.value.length>3000){skipped++;continue}
        if(m.type==='select'){
            const options=[...e.options].filter(o=>!o.disabled&&o.value&&o.label===item.value);
            if(options.length!==1){skipped++;continue}
            Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(e,options[0].value);
        }else{
            const proto=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
            Object.getOwnPropertyDescriptor(proto,'value').set.call(e,item.value);
            if(e.value!==item.value||!e.checkValidity()){Object.getOwnPropertyDescriptor(proto,'value').set.call(e,'');skipped++;continue}
        }
        e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));filled++;
    }
    return {filled,skipped};
}
function bankNorm(s){return String(s||'').toLowerCase().replace(/[^a-z0-9+#]+/g,' ').trim()}
function known(m){
    let info=mapping[bankNorm(m.label)];let v=info?.answer||'';
    if(m.options.length&&!m.options.includes(v))return '';
    return v;
}
function make(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e}
function render(){
    $('fields').replaceChildren();fields=[];
    for(const m of snapshot.fields){
        const box=make('article'), title=make('strong',m.label+(m.required?' *':''));box.append(title);
        if(m.filled){box.append(make('small','Already filled — not read or changed'));$('fields').append(box);continue}
        const value=known(m), info=mapping[bankNorm(m.label)];box.append(make('small',info?.id?'Question bank: '+info.label:info?.pending?'New question queued for review':'Not reusable / unsupported'));let input;
        if(m.type==='select'){input=make('select');input.append(new Option('Choose…',''));for(const option of m.options)input.append(new Option(option,option))}
        else{input=make(m.type==='textarea'?'textarea':'input');if(input.tagName==='INPUT')input.type='text'}
        input.value=value;box.append(input);
        const label=make('label'), check=make('input');check.type='checkbox';check.checked=!!value;label.append(check,document.createTextNode(' Include in autofill'));box.append(label);
        const save=make('button','Save answer to shared bank');save.disabled=!info||(!info.pending&&!info.reusable);save.onclick=async()=>{try{
            if(!input.value.trim()||input.value.length>3000||blocked.test(m.label))throw Error('Answer not eligible for storage');
            if(info.id){if(info.answer&&info.answer!==input.value&&!confirm('Replace the existing shared answer?'))return;await bridge('edit',{id:info.id,answer:input.value});info.answer=input.value}
            else if(info.pending){await bridge('pending',{id:info.pending,answer:input.value})}
            check.checked=true;status(info.pending?'Proposed answer saved; confirm equivalence or create a new question in dashboard.':'Shared question bank updated.')
        }catch(e){status(e.message)}};box.append(save);
        fields.push({m,input,check});$('fields').append(box);
    }
    $('fill').disabled=!fields.length;
}
function action(id,fn){$(id).onclick=async()=>{try{$(id).disabled=true;await fn()}catch(e){status(e.message)}finally{$(id).disabled=id==='fill'&&!fields.length}}}
action('import',async()=>{bankCache=await bridge('bank');status('Shared bank connected: '+bankCache.questions.length+' questions. Open an application and scan.')});
action('sync',async()=>{await load();bankCache=await bridge('bank');status('Shared bank refreshed. Old local answers are not imported automatically; enter or review them in the shared bank.')});
action('clear',async()=>{if(!confirm('Erase local extension profile and answers? Dashboard data is unchanged.'))return;await api.storage.local.remove('jobpilot');snapshot=null;fields=[];$('fields').replaceChildren();$('fill').disabled=true;status('Extension memory cleared.')});
action('scan',async()=>{snapshot=null;fields=[];$('fields').replaceChildren();$('fill').disabled=true;await load();const t=await active(),r=await inject(t,inspectPage,['scan',null,[]]);if(r.error)throw Error(r.error);snapshot=r;tabId=t.id;const result=await bridge('observe',{labels:r.fields.map(x=>x.label),origin:r.origin});mapping=result.matches;render();$('resumeChoice').replaceChildren();let rank=make('button','Compare résumés for this application');rank.onclick=async()=>{rank.disabled=true;try{let result=await bridge('rank',{title:r.jobTitle,description:r.jobContext});let best=result.ai?result.ranked.find(x=>x.id===result.ai.id):result.ranked[0];$('resumeChoice').append(make('p',best?'Suggested résumé: '+best.name+' · '+best.score+'/100'+(result.ai?' — '+result.ai.reason:''):'No résumé available.'));for(const row of result.ranked)$('resumeChoice').append(make('small',row.name+' — '+row.score+'/100'));}catch(e){status(e.message)}finally{rank.disabled=false}};$('resumeChoice').append(rank);status(r.signal+' — '+r.fields.length+' supported fields. New questions added to review queue.');const pendingIds=Object.values(mapping).filter(x=>x.pending&&!x.ai_reviewed).map(x=>x.pending);if(pendingIds.length&&$('analyzeNew').checked){try{const result=await bridge('analyze',{ids:pendingIds});status('Queued unknown questions; Ollama reviewed '+result.reviewed+'. Confirm equivalences in the dashboard.')}catch(e){status('Questions queued; AI analysis unavailable. Review candidates in dashboard.')}}});
action('fill',async()=>{const t=await active();if(!snapshot||t.id!==tabId)throw Error('Scan this tab first');const fresh=(await bridge('observe',{labels:snapshot.fields.map(x=>x.label),origin:snapshot.origin})).matches;const plan=fields.filter(x=>x.check.checked&&x.input.value.trim()).map(x=>{let key=bankNorm(x.m.label),old=mapping[key],latest=fresh[key];if((old?.id&&(!latest||latest.id!==old.id||latest.answer!==old.answer))||(old?.pending&&latest?.pending!==old.pending))throw Error('Shared question changed; scan again before filling');return {...x.m,value:x.input.value}});if(!plan.length)throw Error('Select at least one answer');if(!confirm('Fill '+plan.length+' fields on '+snapshot.origin+'? Nothing will be submitted.'))return;const r=await inject(t,inspectPage,['fill',snapshot.url,plan]);if(r.error)throw Error(r.error);status('Filled '+r.filled+'; skipped '+r.skipped+'. Verify the form before submitting.')});
load().catch(e=>status(e.message));
