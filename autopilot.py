"""Bounded autonomous discovery and application runs. No fabricated answers."""
import datetime as dt, hashlib, ipaddress, json, os, re, socket, threading, time
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
import core, apply, profile_intake as intake, discovery_ai, resume_library

EXTRA_ROLES = {
 'python':['python developer','automation engineer','automation analyst','software developer','data analyst'],
 'sql':['sql developer','database developer','data quality analyst','business analyst','reporting specialist','business intelligence developer','data operations analyst'],
 'linux':['linux administrator','linux support engineer','technical operations analyst','IT operations technician','NOC technician','cloud support associate','site reliability associate'],
 'excel':['operations analyst','business analyst','research assistant','financial data analyst','reporting specialist'],
 'troubleshooting':['IT specialist','IT service desk analyst','computer support specialist','field service technician','technical support engineer','customer support engineer'],
 'computer science':['computer programmer','software support analyst','technology associate','application analyst','technical business analyst','software implementation consultant','technical project coordinator','IT analyst','IT auditor','GIS technician','research assistant','computer science tutor'],
 'machine learning':['machine learning intern','AI associate','AI data analyst','data annotation specialist','AI evaluation specialist','research engineer'],
 'statistics':['statistical analyst','research analyst','operations research analyst','market research analyst'],
 'java':['Java developer','backend developer'], 'javascript':['frontend developer','web developer','full stack developer'],
 'networking':['network support specialist','network operations center technician'], 'docker':['DevOps associate','platform support engineer']}

def resumes(p):
    result=list(p.get('resumes',[]))
    if p.get('resume') and not any(r['path']==p['resume'] for r in result):
        result.append({'id':'legacy','name':Path(p['resume']).name,'path':p['resume'],'skills':p.get('skills',[]),'text':p.get('resume_text',''),'roles':[]})
    return result

def add_resume(p,name,blob,roles):
    ext=Path(name).suffix.lower()
    if ext not in ('.pdf','.docx','.txt','.md') or len(blob)>10_000_000: raise ValueError('Use PDF, DOCX, TXT or MD up to 10 MB')
    ident=hashlib.sha256(blob).hexdigest()[:20]; path=core.DATA/'resumes'/ (ident+ext); path.parent.mkdir(mode=0o700,exist_ok=True)
    path.write_bytes(blob); path.chmod(0o600)
    try:
        t=core.read_resume(path)
        if not t.strip(): raise ValueError('No extractable text')
    except Exception:
        path.unlink(missing_ok=True); raise
    rs=[r for r in resumes(p) if r['id']!=ident]; rs.append({'id':ident,'name':Path(name).name,'path':str(path),'text':t,'skills':core.skills_in(t),'roles':roles}); p['resumes']=rs
    p['resume']=str(path); p['resume_text']=t; p['skills']=list(dict.fromkeys([*p.get('skills',[]),*core.skills_in(t)])); return intake.intake(p,t,Path(name).name)

def recommend(p):
    skills=set(p.get('skills',[])); out=list(core.ROLES)
    for r in resumes(p): skills.update(r.get('skills',[])); out.extend(r.get('roles',[]))
    for s in sorted(skills): out.extend(EXTRA_ROLES.get(s,[]))
    return list(dict.fromkeys(x.lower() for x in out))

def match(j,p,roles):
    rs=[r for r in resumes(p) if Path(r['path']).is_file()]; options=[]
    for r in rs:
        rp={**p,'skills':r.get('skills',[]),'roles':roles}; m=core.classify(j,rp)
        # Resume-specific target titles break ties, rather than mixing skills across resumes.
        affinity=resume_library.suitability(r,j['title'],j['description'],roles)['score']; options.append((m['score'],affinity,len(m['skills']),r,m))
    if not options: return None
    _,_,_,r,m=max(options,key=lambda x:x[:3]); return {**m,'resume':r}

def eligible(j,m,settings):
    if not m or not m['roles'] or m['score']<settings['min_score']: return False
    if 'Senior title' in m['flags'] or any('Clearance/citizenship' in f for f in m['flags']): return False
    # Avoid automatic applications for postings mentioning high experience or licensed credentials.
    if any('years mentioned' in f and int(f.split('+')[0])>=settings['max_years'] for f in m['flags']): return False
    if re.search(r'\b(?:must (?:hold|possess|have) (?:an? )?(?:active |current )?(?:license|licence|certification)|(?:license|licensure) required)\b',j['description'],re.I): return False
    g=m['geo']
    if g in ('Indiana','home state'): return True
    if g.startswith('US remote'):
        home=settings.get('home_state','')
        if home in core.STATES:
            names=(home,core.STATE_NAMES[core.STATES.index(home)])
            if re.search(r'\b(?:excluding|except|not available in|cannot hire in)\s+(?:'+'|'.join(map(re.escape,names))+r')\b',j['description'],re.I): return False
        return bool(settings['remote'])
    if g in ('neighboring state','US relocation'):
        return settings['relocation']=='any' or (settings['relocation']=='assistance' and m['relocation'].startswith('mentioned'))
    return False

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def public_origin(url):
    u=urlsplit(url); o=core.origin(url)
    if u.port not in (None,443) or '.' not in (u.hostname or '') or any(not ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)): raise ValueError('Not a public HTTPS origin')
    if any(u.hostname==x or u.hostname.endswith('.'+x) for x in apply.BLOCKED): raise ValueError('Unsupported site')
    return o

def fetch(url,limit=3_000_000):
    public_origin(url)
    with build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'JobPilot/0.2 (personal job search)','Accept':'text/html,text/plain,application/json'}),timeout=15) as r:
        b=r.read(limit+1)
        if len(b)>limit: raise ValueError('Page exceeds size limit')
        return b.decode('utf-8','replace')

class JSONLD(HTMLParser):
    def __init__(self): super().__init__(); self.active=False; self.buf=[]; self.items=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('type','').lower()=='application/ld+json': self.active=True; self.buf=[]
    def handle_data(self,data):
        if self.active: self.buf.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.active=False
            try: self.items.append(json.loads(''.join(self.buf)))
            except ValueError: pass

def nodes(x):
    if isinstance(x,list):
        for y in x: yield from nodes(y)
    elif isinstance(x,dict):
        typ=x.get('@type',[]); typ=[typ] if isinstance(typ,str) else typ
        if any(str(t).split('/')[-1]=='JobPosting' for t in typ): yield x
        for k in ('@graph','mainEntity','itemListElement','item'):
            if k in x: yield from nodes(x[k])

def parse_postings(text,url):
    parser=JSONLD(); parser.feed(text)
    postings=list(nodes(parser.items))
    if len(postings)!=1: return  # never confuse an aggregate listing page with a single application
    for x in postings:
        try:
            expiry=x.get('validThrough')
            if expiry and dt.date.fromisoformat(expiry[:10])<dt.date.today(): continue
            org=x.get('hiringOrganization') or {}; company=org.get('name',''); title=x.get('title') or x.get('name'); description=core.plain(x.get('description'))
            if not all((company,title,description)): continue
            locs=x.get('jobLocation',[]); locs=[locs] if isinstance(locs,dict) else locs; parts=[]
            for loc in locs:
                a=loc.get('address',{}); a=a if isinstance(a,dict) else {'addressLocality':a}
                parts.append(', '.join(str(a[k].get('name','') if isinstance(a[k],dict) else a[k]) for k in ('addressLocality','addressRegion','addressCountry') if a.get(k)))
            remote=x.get('jobLocationType')=='TELECOMMUTE'; areas=x.get('applicantLocationRequirements',[]); areas=[areas] if isinstance(areas,dict) else areas
            if remote: parts.append('Remote '+', '.join(str(a.get('name','')) for a in areas if isinstance(a,dict)))
            yield dict(source='web',company=company,title=title,location='; '.join(parts),description=description,url=url,apply_url=url,remote=int(remote))
        except (AttributeError,TypeError,ValueError): continue

def scrape(url,approved):
    o=public_origin(url)
    if o not in approved: raise ValueError('Crawl origin not approved')
    robots=RobotFileParser(); robots.parse(fetch(o+'/robots.txt',250_000).splitlines())
    if not robots.can_fetch('JobPilot',url): raise ValueError('robots.txt disallows page')
    time.sleep(max(1,robots.crawl_delay('JobPilot') or 0,robots.crawl_delay('*') or 0))
    yield from parse_postings(fetch(url),url)

def board_from_url(url):
    u=urlsplit(url); parts=u.path.strip('/').split('/'); host=u.hostname or ''
    provider={'boards.greenhouse.io':'greenhouse','job-boards.greenhouse.io':'greenhouse','jobs.lever.co':'lever','jobs.ashbyhq.com':'ashby','jobs.smartrecruiters.com':'smartrecruiters'}.get(host)
    if provider and parts and re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',parts[0]): return [provider,parts[0],parts[0]]

def search_web(roles,limit,stop,report,home_state=''):
    key=os.getenv('BRAVE_SEARCH_API_KEY'); urls=[]
    if not key: report('No general web search key; using public boards, permitted career URLs and role-driven remote feeds.'); return urls
    # Round-robin across regions and titles; never send resume, email or personal details.
    regions=[core.STATE_NAMES[core.STATES.index(home_state)] if home_state in core.STATES else 'United States','United States remote','United States relocation assistance']
    for n in range(limit):
        if stop.is_set(): break
        role=roles[n%len(roles)]; region=regions[(n//len(roles)+n)%len(regions)]
        q=f'"{role}" {region} (site:jobs.lever.co OR site:job-boards.greenhouse.io OR site:jobs.ashbyhq.com OR site:jobs.smartrecruiters.com OR careers)'
        try:
            r=core.get_json('https://api.search.brave.com/res/v1/web/search?'+urlencode({'q':q,'count':20,'country':'US','search_lang':'en'}),{'X-Subscription-Token':key})
            urls.extend(x['url'] for x in r.get('web',{}).get('results',[]) if x.get('url','').startswith('https://'))
        except Exception as e:
            report('Web search stopped: '+str(e)[:200]); break
        time.sleep(1)
    return list(dict.fromkeys(urls))

# Exact accessible labels only. Unknown required fields always stop the application.
LABELS={
 'name':['name','full name','legal name'], 'first_name':['first name','given name'], 'last_name':['last name','surname','family name'],
 'email':['email','email address'], 'phone':['phone','phone number','mobile phone','mobile phone number'], 'city':['city'], 'state':['state','state/province'],
 'linkedin':['linkedin','linkedin profile','linkedin profile url','linkedin url'], 'github':['github','github url','github profile'],
 'website':['website','personal website','portfolio','portfolio url'], 'postal_code':['zip','zip code','postal code'], 'country':['country','country of residence'], 'school':['school','university','college','school name','university name'], 'degree':['degree','degree type'], 'major':['major','field of study'], 'graduation_year':['graduation year','year of graduation'], 'resume':['resume','résumé','cv','resume/cv','resume / cv','upload resume','attach resume']}
def norm(s): return ' '.join(str(s or '').lower().strip().strip('*: ').split())

def generic_submit(page,p,site):
    if core.origin(page.url)!=site['origin']: raise ValueError('Unexpected application origin')
    if page.locator('iframe[src*="captcha" i], [data-sitekey], input[name*="captcha" i], input[type=password]').count(): raise ValueError('CAPTCHA or login requires review')
    form=page.locator('form').filter(has=page.locator('input[type=file]'))
    if form.count()!=1 or not form.is_visible(): raise ValueError('No unique visible resume application form')
    submit=form.locator('button[type=submit],input[type=submit],button:not([type])').filter(has_text=re.compile('submit|apply|send application',re.I))
    # input buttons have no text content, so use a second, explicit locator if needed.
    if submit.count()==0: submit=form.locator('input[type=submit][value*="apply" i],input[type=submit][value*="submit" i]')
    if submit.count()!=1 or not submit.is_visible(): raise ValueError('No unique application submit control')
    if form.evaluate('(e)=>e.method.toLowerCase()')!='post' or (submit.get_attribute('formmethod') or 'post').lower()!='post': raise ValueError('Non-POST form is not supported')
    if core.origin(form.evaluate('(e)=>e.action'))!=site['origin'] or (submit.get_attribute('formaction') and core.origin(submit.evaluate('(e)=>e.formAction'))!=site['origin']): raise ValueError('Unexpected form action')
    vals=apply.known_values(p); answers={norm(k):str(v) for k,v in p.get('answers',{}).items()}; answers.update(p.get('_job_answers',{})); filled=set(); plan=[]; missing=[]; seen_labels=set(); seen_radios=set()
    controls=form.locator('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]),select,textarea')
    if form.locator('[role=combobox], [role=checkbox], [role=radio], [contenteditable=true]').count(): raise ValueError('Custom controls need a verified adapter')
    for c in controls.all():
        typ=(c.get_attribute('type') or '').lower(); required=c.evaluate('(e)=>e.required || e.getAttribute("aria-required")==="true"')
        if not c.is_visible() and typ!='file':
            if required: raise ValueError('Hidden required field')
            continue
        if c.is_disabled(): continue
        if typ=='radio':
            group_name=c.get_attribute('name')
            if not group_name: raise ValueError('Unnamed radio group requires manual review')
            if group_name in seen_radios: continue
            seen_radios.add(group_name)
            members=[x for x in form.locator('input[type=radio]').all() if x.get_attribute('name')==group_name]
            if not members or any(not x.is_visible() for x in members):
                raise ValueError('Hidden radio group requires a verified adapter')
            group_labels=[norm(x.evaluate("""e=>{const group=e.closest('fieldset,[role=radiogroup]');if(!group)return '';
                const legend=group.querySelector('legend');if(legend)return legend.innerText;
                return group.getAttribute('aria-label')||(group.getAttribute('aria-labelledby')||'').split(/\\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ');}""")) for x in members]
            if len(set(group_labels))!=1 or not group_labels[0]: raise ValueError('Radio question has no unique accessible group label')
            label=group_labels[0]
            if label in seen_labels: raise ValueError('Duplicate field label requires adapter: '+label)
            seen_labels.add(label)
            if intake.SENSITIVE.search(label): raise ValueError('Sensitive or attestation question requires manual review: '+label)
            choices={}
            for x in members:
                if x.is_disabled(): continue
                choice=x.evaluate("""e=>[...(e.labels||[])].map(l=>l.innerText.trim()).filter(Boolean).join(' ')||e.getAttribute('aria-label')||''""").strip()
                if not choice or choice in choices: raise ValueError('Radio options not uniquely labeled: '+label)
                choices[choice]=x
            if not choices: raise ValueError('No available radio options: '+label)
            key=next((k for k,ls in LABELS.items() if label in ls),None)
            value=answers.get(label,'') if label in p.get('_job_answers',{}) else (vals.get(key,'') if key else answers.get(label,''))
            if not value and key: value=answers.get(label,'')
            value=intake.choice_value(value,list(choices),key)
            if not value:
                if any(x.evaluate('(e)=>e.required||e.getAttribute("aria-required")==="true"||e.checked') for x in members):
                    missing.append(intake.question(label,key,'radio',list(choices)))
                continue
            plan.append((choices[value],'radio',key,'INPUT',value))
            continue
        labels=c.evaluate('''e=>[...(e.labels||[])].map(x=>x.innerText).concat([e.getAttribute('aria-label')||''])'''); label=next((norm(x) for x in labels if norm(x)), '')
        key=next((k for k,ls in LABELS.items() if label in ls),None)
        if label and label in seen_labels: raise ValueError('Duplicate label requires adapter: '+label)
        if label: seen_labels.add(label)
        if intake.SENSITIVE.search(label): raise ValueError('Sensitive or attestation question requires manual review: '+label)
        tag=c.evaluate('(e)=>e.tagName')
        if typ in ('checkbox','radio','password') or (typ=='file' and key!='resume'):
            raise ValueError('Choice/consent or unsupported control: '+label)
        options=c.evaluate('e=>[...e.options].filter(o=>!o.disabled && o.value).map(o=>o.label)') if tag=='SELECT' else []
        val=answers.get(label,'') if label in p.get('_job_answers',{}) else (vals.get(key,'') if key else answers.get(label,''))
        if not val and key and key!='resume': val=answers.get(label,'')
        if tag=='SELECT': val=intake.choice_value(val,options,key) if options else ''
        if not val:
            if required or typ=='file':
                if not label or typ=='file' or (tag=='SELECT' and not options): raise ValueError('Unmapped required control: '+(label or '(unlabeled)'))
                missing.append(intake.question(label,key,'select' if tag=='SELECT' else typ,options))
            elif c.evaluate('(e)=>!!e.value'): raise ValueError('Unverified prefilled field: '+label)
            continue
        if tag!='SELECT' and typ not in ('','text','email','tel','url','number','date','file'):
            raise ValueError('Unsupported field type: '+typ)
        plan.append((c,typ,key,tag,val))
    if missing: raise intake.MissingQuestions(missing)
    # Do not fill or upload anything until all supported required questions are answered.
    for c,typ,key,tag,val in plan:
        if typ=='file': c.set_input_files(val)
        elif typ=='radio': c.check()
        elif tag=='SELECT': c.select_option(label=val)
        else: c.fill(str(val))
        if key: filled.add(key)
    if not ({'email','resume'}<=filled and ('name' in filled or {'first_name','last_name'}<=filled)): raise ValueError('Identity and resume not all mapped')
    if not form.evaluate('(e)=>e.checkValidity()'): raise ValueError('Form did not validate')
    success=page.locator(site['success_selector']) if site.get('success_selector') else page.get_by_text(re.compile(r'^(?:Thank you for (?:your application|applying)[.!]?|Your application (?:has been|was) (?:successfully )?submitted[.!]?|Application (?:successfully submitted|received)[.!]?)$',re.I))
    if success.count()>1 or success.is_visible(): raise ValueError('Ambiguous or pre-existing confirmation')
    if core.origin(page.url)!=site['origin']: raise ValueError('Unexpected navigation')
    submit.click(timeout=5000)
    success.wait_for(state='visible',timeout=15000)
    if core.origin(page.url)!=site['origin']: raise ValueError('Confirmation on unexpected origin')

RUN_LOCK=threading.Lock(); STATE_LOCK=threading.Lock(); STOP=threading.Event()
STATE={'running':False,'phase':'idle','log':[],'discovered':0,'eligible':0,'submitted':0,'review':0,'skipped':0}
def state():
    with STATE_LOCK: return json.loads(json.dumps(STATE))
def change(**kw):
    with STATE_LOCK: STATE.update(kw)
def log(msg):
    with STATE_LOCK: STATE['log']=(STATE['log']+[str(msg)[:350]])[-150:]
def inc(k):
    with STATE_LOCK: STATE[k]+=1

def settings_of(d):
    roles=list(dict.fromkeys(str(x).strip().lower() for x in d.get('roles',[]) if str(x).strip()))
    if not roles or len(roles)>150 or any(len(x)>100 for x in roles): raise ValueError('Enter 1–150 target titles, at most 100 characters each')
    reloc=d.get('relocation','assistance')
    if reloc not in ('none','assistance','any'): raise ValueError('Invalid relocation setting')
    return dict(roles=roles,min_score=max(48,min(100,int(d.get('min_score',60)))),max_years=max(3,min(8,int(d.get('max_years',3)))),limit=max(1,min(100,int(d.get('limit',50)))),queries=max(0,min(150,int(d.get('queries',12)))),relocation=reloc,remote=d.get('remote') is True,auto=d.get('auto') is True,ai=d.get('ai') is True)

def start(d):
    s=settings_of(d); p=core.load_profile(); s['home_state']=p.get('state','')
    if s['auto'] and not resumes(p): raise ValueError('Import at least one resume first')
    if s['auto'] and p.get('profile_review_required'): raise ValueError('Review and save the imported profile before auto submission')
    if s['auto'] and not (p.get('name') and p.get('email') and d.get('approved') is True): raise ValueError('Save name and email and approve the batch before auto submission')
    if not RUN_LOCK.acquire(False): raise ValueError('A run is already active')
    try:
        p['roles']=s['roles']; core.save_profile(p)
    except Exception:
        RUN_LOCK.release(); raise
    STOP.clear(); change(running=True,phase='starting',log=[],discovered=0,eligible=0,submitted=0,review=0,skipped=0)
    threading.Thread(target=run,args=(p,s),daemon=True).start(); return state()

def run(p,s):
    try:
        change(phase='discovering'); s={**s,'roles':list(s['roles'])}
        if not s['auto'] and s.get('ai'):
            s['roles']=discovery_ai.expand_roles(s['roles'],p.get('skills',[]),log)
        urls=search_web(s['roles'],s['queries'],STOP,log,p.get('state','')); boards=json.loads((core.ROOT/'boards.json').read_text())+p.get('extra_boards',[])
        boards += [b for u in urls if (b:=board_from_url(u))]; unique={ (b[0],b[1].lower()):b for b in reversed(boards)}
        current={}
        def save(j):
            if not core.origin(j['url']) or not core.origin(j['apply_url']): return
            with core.connect() as db: i=core.upsert(db,j)
            current[i]=dict(j,id=i)
        if not s['auto'] and s['remote'] and s['queries'] and not STOP.is_set():
            n=0
            try:
                for j in discovery_ai.himalayas_jobs(s['roles'],STOP,log,s['queries']):
                    if STOP.is_set(): break
                    if any(core.title_matches(j['title'],r) for r in s['roles']): save(j); n+=1
                log(f'Himalayas: {n} matching remote listings')
            except Exception as e: log('Himalayas source incomplete: '+str(e)[:120])
            finally: change(discovered=len(current))
        for b in list(unique.values())[:300]:
            if STOP.is_set(): break
            try:
                n=0
                for j in core.board_jobs(*b,roles=s['roles']):
                    if STOP.is_set(): break
                    if any(core.title_matches(j['title'],r) for r in s['roles']): save(j); n+=1
                log(f'{b[2]}: {n} title matches'); change(discovered=len(current))
            except core.HTTPError as e:
                if e.code in (404,410): log(f'{b[2]}: board unavailable ({e.code}); verify its provider and identifier in Discovery sources')
                else: log(f'{b[2]}: HTTP {e.code}; source not completed')
            except Exception as e: log(f'{b[2]}: {str(e)[:160]}')
            finally: change(discovered=len(current))
            time.sleep(.5)
        if not s['auto'] and s['remote'] and not STOP.is_set():
            try:
                n=0
                for j in core.jobicy_jobs(log):
                    if STOP.is_set(): break
                    if any(core.title_matches(j['title'],r) for r in s['roles']): save(j); n+=1
                log(f'Jobicy: {n} title matches (source listing links)')
            except Exception as e: log('Jobicy: '+str(e)[:160])
            finally: change(discovered=len(current))
        approved=set(p.get('crawl_origins',[])); crawl=list(dict.fromkeys(p.get('crawl_urls',[])+[u for u in urls if (urlsplit(u).scheme+'://'+urlsplit(u).netloc.lower()) in approved]))
        for u in crawl[:250]:
            if STOP.is_set(): break
            try:
                for j in scrape(u,approved):
                    if any(core.title_matches(j['title'],r) for r in s['roles']): save(j)
                change(discovered=len(current))
            except Exception as e: log('Crawl '+urlsplit(u).netloc+': '+str(e)[:160])
        if os.getenv('USAJOBS_API_KEY') and os.getenv('USAJOBS_EMAIL'):
            for role in s['roles'][:min(s['queries'],20)]:
                if STOP.is_set(): break
                try:
                    for j in core.usajobs(role):
                        if STOP.is_set(): break
                        if any(core.title_matches(j['title'],r) for r in s['roles']): save(j)
                    change(discovered=len(current))
                except Exception as e: log('USAJOBS: '+str(e)[:160]); break
        change(phase='ranking'); ranked=[]
        if not s['auto']:
            suggested=set(); shortlist=[]
            with core.connect() as db:
                handled={r['id'] for r in db.execute("SELECT id FROM jobs WHERE status IN ('submitted','interview','rejected','offer','skipped')")}
            for i,j in current.items():
                m=match(j,p,s['roles']) or core.classify(j,{**p,'roles':s['roles']})
                if i not in handled and eligible(j,m,s):
                    suggested.add(i); shortlist.append((m['score'],j))
            core.mark_search_results(current,suggested)
            change(discovered=len(current),eligible=len(suggested))
            reviews={}
            if s.get('ai') and not STOP.is_set():
                change(phase='AI review')
                reviews=discovery_ai.semantic_review([j for _,j in sorted(shortlist,key=lambda x:x[0],reverse=True)],s['roles'],p.get('skills',[]),log,STOP)
            core.save_ai_reviews(reviews)
            log(f'Saved {len(current)} title matches to the Job library; {len(suggested)} match the selected filters.')
            if not current: log('No links found. Review source errors, try fewer broader titles, enable remote search, or add verified employer boards.')
            elif not suggested: log('Links found but none pass recommendation filters; use Latest search to see all retained matches and review home state, score, years and relocation settings.')
            log('Search only: no applications submitted. Links are retained, even if a later scan does not find them.')
            return
        with core.connect() as db: statuses={r['id']:r['status'] for r in db.execute('SELECT id,status FROM jobs')}
        for j in current.values():
            m=match(j,p,s['roles'])
            if statuses.get(j['id']) in ('new','queued') and eligible(j,m,s) and not intake.pending(p,j['id']): ranked.append((j,m))
        ranked.sort(key=lambda x:(x[1]['geo'] in ('Indiana','home state'),x[1]['geo'].startswith('US remote'),x[1]['relocation'].startswith('mentioned'),x[1]['score']),reverse=True)
        def fingerprint(j): return tuple(norm(j[k]) for k in ('company','title','location'))
        with core.connect() as db: already={fingerprint(dict(r)) for r in db.execute("SELECT company,title,location FROM jobs WHERE status IN ('submitted','interview','rejected','offer','needs_review')")}
        unique_ranked=[]
        for j,m in ranked:
            key=fingerprint(j)
            if key in already: continue
            already.add(key); unique_ranked.append((j,m))
        ranked=unique_ranked
        change(eligible=len(ranked)); batch=ranked[:s['limit']]
        if STOP.is_set(): return
        if not s['auto']:
            for j,m in batch: core.update_status([j['id']],'queued','Matched '+m['resume']['name']+'; discovery-only run')
            log(f'Queued {len(batch)} applications; no submission attempted.'); return
        change(phase='applying'); sites={x['origin']:x for x in p.get('auto_sites',[]) if x.get('authorized') is True}
        # Never navigate unsupported origins or disclose personal data there.
        if not sites: log('No authorized application sites configured. Discovery succeeded; all eligible jobs will be queued, not submitted.')
        supported=[]
        for j,m in ranked:
            if STOP.is_set(): break
            if core.origin(j['apply_url']) in sites: supported.append((j,m))
            else:
                core.update_status([j['id']],'queued','No authorized submission adapter for '+core.origin(j['apply_url'])); inc('skipped')
        from collections import Counter
        origins=Counter(core.origin(j['apply_url']) for j,m in ranked if core.origin(j['apply_url']) not in sites)
        log(f'Eligible: {len(ranked)}; supported: {len(supported)}; missing authorized adapter: {sum(origins.values())}')
        for origin,count in origins.most_common(12): log(f'Adapter needed: {origin} ({count} eligible)')
        batch=supported[:s['limit']]
        if not batch: log('No submissions attempted. Review queued listings or configure permitted and tested adapters.')
        for j,m in batch:
            if STOP.is_set(): break
            i=j['id']; dest=core.origin(j['apply_url']); site=sites.get(dest)
            if not site:
                # Leave unmatched sites queued for a later supported run, rather than misreport them as applied.
                core.update_status([i],'queued','No authorized submission adapter for '+dest); inc('skipped'); continue
            # Atomic claim: a crash or timeout cannot cause an automatic duplicate submission.
            with core.connect() as db:
                claim=db.execute("UPDATE jobs SET status='needs_review',note=? WHERE id=? AND status IN ('new','queued')",('Auto attempt started; verify employer before retrying',i)).rowcount
            if not claim: continue
            try:
                public_origin(j['apply_url']); from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(headless=True,**({'executable_path':os.environ['JOBPILOT_CHROMIUM']} if os.getenv('JOBPILOT_CHROMIUM') else {})); ctx=browser.new_context(service_workers='block')
                    # Restrict page requests to its authorized public origin. Some ATS integrations will need a dedicated adapter.
                    def route_req(route):
                        try:
                            if core.origin(route.request.url)==dest: route.continue_()
                            else: route.abort()
                        except Exception: route.abort()
                    ctx.route('**/*',route_req); page=ctx.new_page(); page.goto(j['apply_url'],wait_until='domcontentloaded',timeout=25000)
                    rp={**p,'resume':m['resume']['path'],'_job_answers':intake.job_answers(i,p)}; generic_submit(page,rp,site); browser.close()
                core.update_status([i],'submitted','Observed configured employer confirmation; resume: '+m['resume']['name']); inc('submitted'); log('Confirmed: '+j['company']+' — '+j['title'])
            except intake.MissingQuestions as e:
                intake.record(i,e.questions); core.update_status([i],'queued','Awaiting answers; no submission attempted'); inc('review'); log('Questions needed: '+j['company']+' — '+str(e)[:160])
            except Exception as e:
                core.update_status([i],'needs_review',str(e)[:450]+'; verify employer before retrying'); inc('review'); log('Review: '+j['company']+' — '+str(e)[:160])
            time.sleep(2)
    except Exception as e: log('Run failed: '+str(e)[:300]); change(phase='failed')
    finally:
        if state()['phase']!='failed': change(phase='stopped' if STOP.is_set() else 'complete')
        change(running=False)
        try:
            path=core.DATA/'last_run.json'; tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(state(),indent=2)); tmp.chmod(0o600); tmp.replace(path)
        finally: RUN_LOCK.release()
