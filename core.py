"""Local job discovery, scoring and state management."""
import csv, hashlib, html, json, os, re, sqlite3, time
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import quote, urlencode, urlsplit, parse_qsl, urlunsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('JOBPILOT_DATA', ROOT/'data')).expanduser()
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
PROFILE=DATA/'profile.json'
ROLES=['data analyst','business intelligence analyst','reporting analyst','data scientist','machine learning engineer','ai engineer','software engineer','software developer','junior developer','application developer','qa analyst','qa engineer','test engineer','database administrator','database analyst','data engineer','systems analyst','it support','help desk','desktop support','technical support','application support','it technician','computer technician','network technician','systems administrator','implementation specialist','technology analyst','programmer analyst','software tester','security analyst','service desk','technical analyst']
SKILLS=['python','sql','pandas','numpy','scikit-learn','machine learning','java','javascript','typescript','c++','c#','linux','git','docker','excel','tableau','power bi','postgresql','mysql','sqlite','html','css','react','aws','azure','networking','troubleshooting','windows','active directory','statistics','r','c','rest api','technical support','data visualization','etl','tensorflow','pytorch','bash','computer science']
STATES='AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split()
STATE_NAMES='Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia'.split('|')
DEFAULT={'name':'','email':'','phone':'','city':'','state':'','linkedin':'','github':'','website':'','resume':'','resume_text':'','skills':[],'roles':ROLES,'allowed_origins':[],'recipes':[]}

def load_profile():
    return {**DEFAULT, **(json.loads(PROFILE.read_text()) if PROFILE.exists() else {})}
def save_profile(p):
    tmp=PROFILE.with_suffix('.tmp'); tmp.write_text(json.dumps(p,indent=2)); tmp.chmod(0o600); tmp.replace(PROFILE)
def has(text,term):
    return bool(re.search(r'(?<![\w+#])'+re.escape(term)+r'(?![\w+#])',text,re.I))
def title_matches(title,role):
    # Normalize separators and common singular/plural spelling variants without fuzzy word guessing.
    def clean(s):
        s=re.sub(r'[^a-z0-9+#]+',' ',s.lower()).strip()
        s=re.sub(r'\bsystems\b','system',s)
        s=re.sub(r'\b(?:qa|quality assurance)\b','quality assurance',s)
        s=re.sub(r'\b(?:it|information technology)\b','information technology',s)
        return s
    return bool(clean(role)) and has(clean(title),clean(role))

def skills_in(text):
    return [s for s in SKILLS if has(text,s)]
class Strip(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.parts=[]
    def handle_data(self,d): self.parts.append(d)
    def handle_starttag(self,t,a):
        if t in ('p','br','li','div','h1','h2','h3'): self.parts.append('\n')
def plain(s):
    p=Strip(); p.feed(html.unescape(str(s or ''))); return ' '.join(' '.join(p.parts).split())
def read_resume(path):
    ext=path.suffix.lower()
    if ext=='.pdf':
        from pypdf import PdfReader
        return '\n'.join(p.extract_text() or '' for p in PdfReader(path).pages)
    if ext=='.docx':
        from docx import Document
        d=Document(path); return '\n'.join([p.text for p in d.paragraphs]+[c.text for t in d.tables for r in t.rows for c in r.cells])
    if ext in ('.txt','.md'): return path.read_text(errors='replace')
    raise ValueError('Use PDF, DOCX, TXT or MD')
def origin(url):
    u=urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.username or u.password: raise ValueError('Expected a public HTTPS URL')
    return 'https://'+u.netloc.lower()
@contextmanager
def connect():
    db=sqlite3.connect(DATA/'jobs.sqlite3',timeout=20); db.row_factory=sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, source TEXT, company TEXT, title TEXT, location TEXT, description TEXT, url TEXT, apply_url TEXT, remote INTEGER, seen INTEGER, status TEXT DEFAULT 'new', note TEXT DEFAULT '')''')
    columns={row['name'] for row in db.execute('PRAGMA table_info(jobs)')}
    for name in ('bookmarked','first_seen','latest_search','recommended'):
        if name not in columns:
            try: db.execute('ALTER TABLE jobs ADD COLUMN '+name+' INTEGER NOT NULL DEFAULT 0')
            except sqlite3.OperationalError as e:
                if 'duplicate column' not in str(e).lower(): raise
    for name,decl in (('ai_score','INTEGER NOT NULL DEFAULT -1'),('ai_reason',"TEXT NOT NULL DEFAULT ''"),('expires','INTEGER NOT NULL DEFAULT 0')):
        if name not in columns:
            try: db.execute('ALTER TABLE jobs ADD COLUMN '+name+' '+decl)
            except sqlite3.OperationalError as e:
                if 'duplicate column' not in str(e).lower(): raise
    if 'first_seen' not in columns:
        db.execute('UPDATE jobs SET first_seen=seen WHERE first_seen=0')
    db.commit()
    try:
        with db: yield db
    finally: db.close()

def upsert(db,j):
    origin(j['url']); origin(j['apply_url'])
    # Exact normalized listing URL; never create a new application for a refresh.
    u=urlsplit(j['url']); q=urlencode(sorted((k,v) for k,v in parse_qsl(u.query) if not k.lower().startswith('utm_') and k.lower() not in ('ref','source','gh_src'))); canonical=urlunsplit((u.scheme,u.netloc.lower(),u.path.rstrip('/'),q,'')); key=hashlib.sha256(canonical.encode()).hexdigest()[:24]
    fields=('source','company','title','location','description','url','apply_url','remote')
    vals=[j.get(k,'') for k in fields]
    db.execute('INSERT INTO jobs(id,'+','.join(fields)+',seen) VALUES ('+','.join('?' for _ in range(10))+') ON CONFLICT(id) DO UPDATE SET '+','.join(f'{k}=excluded.{k}' for k in fields)+',seen=excluded.seen',[key,*vals,int(time.time())]); db.execute('UPDATE jobs SET first_seen=seen WHERE id=? AND first_seen=0',(key,)); db.execute('UPDATE jobs SET expires=? WHERE id=?',(int(j.get('expires') or 0),key)); return key

def classify(j,p):
    title=j['title'].lower(); desc=j['description'].lower(); loc=j['location']; t=title+' '+desc
    remote=bool(j['remote']) or bool(re.search(r'\bremote\b',loc,re.I))
    states={abbr for abbr in STATES if re.search(r'(?<![A-Za-z])'+abbr+r'(?![A-Za-z])',loc)}
    states.update(a for a,n in zip(STATES,STATE_NAMES) if has(loc,n))
    us=bool(states or re.search(r'\b(?:USA|U\.S\.|United States)\b',loc,re.I))
    foreign=bool(re.search(r'\b(canada|india|united kingdom|germany|france|australia|europe|london|toronto|singapore|brazil|mexico|poland|ireland)\b',loc,re.I))
    if foreign and not us: geo='outside US / verify'
    elif remote and us: geo='US remote / verify '+(p.get('state') or 'state')+' eligibility'
    elif remote: geo='remote / country unknown'
    elif p['state'] in states or (p.get('city') and has(loc,p['city']) and not states): geo='Indiana' if p['state']=='IN' else 'home state'
    elif p['state']=='IN' and states & {'IL','OH','MI','KY'}: geo='neighboring state'
    elif us: geo='US relocation'
    else: geo='location unknown'
    if re.search(r'\b(?:no relocation|relocation (?:assistance|support) (?:is )?not (?:available|provided|offered)|does not (?:offer|provide) relocation)\b',desc): relocation='not offered'
    elif re.search(r'\b(?:relocation assistance|relocation reimbursement|relocation package|relocation support|relocation stipend|paid relocation)\b',desc): relocation='mentioned — verify'
    else: relocation='unknown'
    hits=[r for r in p['roles'] if title_matches(title,r)]
    skills=[s for s in p['skills'] if has(t,s)]
    requested=skills_in(t); missing=[s for s in requested if s not in p['skills']]
    senior=bool(re.search(r'\b(senior|sr\.?|staff|principal|director|manager|lead|architect|head of)\b',title))
    years=[int(x) for x in re.findall(r'\b(\d{1,2})\s*\+?\s*(?:years|yrs)\s+(?:of\s+)?(?:\w+\s+){0,3}experience\b',desc)]
    exp=max(years,default=0)
    junior=bool(re.search(r'\b(junior|jr\.?|entry.level|associate|new grad|graduate|level i|intern)\b',title))
    score=(48 if hits else 0)+min(26,len(skills)*4)+(12 if junior else 0)-(35 if senior else 0)-(18 if exp>=5 else 8 if exp>=3 else 0)
    score+= 12 if geo.startswith(('Indiana','home state','US remote')) else 5 if geo=='neighboring state' else -20 if geo.startswith('outside') else 0
    if relocation.startswith('mentioned') and geo in ('neighboring state','US relocation'): score+=8
    flags=[]
    if senior: flags.append('Senior title')
    if exp>=3: flags.append(f'{exp}+ years mentioned; verify actual requirement')
    if re.search(r'\b(?:security clearance|active clearance|current clearance|citizenship required)\b',desc): flags.append('Clearance/citizenship: verify')
    if 'unknown' in geo or 'verify' in geo: flags.append('Verify work location/eligibility')
    if not hits: flags.append('No target title match')
    if geo in ('neighboring state','US relocation'): flags.append('Relocation: '+relocation)
    return dict(score=max(0,min(100,score)),geo=geo,relocation=relocation,roles=hits,skills=skills,missing=missing,flags=flags)

class ResponseTooLarge(ValueError):
    """A bounded JSON response exceeded the configured maximum."""

JSON_LIMIT=30_000_000

def get_json(url,headers=None):
    req=Request(url,headers={'User-Agent':'JobPilot-personal-search/0.3','Accept':'application/json',**(headers or {})})
    with urlopen(req,timeout=25) as response:
        data=response.read(JSON_LIMIT+1)
    if len(data)>JSON_LIMIT:
        raise ResponseTooLarge(f'JSON response exceeds {JSON_LIMIT:,} bytes')
    return json.loads(data)

def greenhouse_rows(base,roles=None):
    """Use lightweight metadata + selected job details for very large boards."""
    try:
        yield from get_json(base+'/jobs?content=true')['jobs']
        return
    except ResponseTooLarge:
        pass
    for row in get_json(base+'/jobs')['jobs']:
        if roles and not any(title_matches(row['title'],role) for role in roles):
            continue
        ident=quote(str(row['id']),safe='')
        # Fail closed if a listing vanishes or has no usable description.
        try:
            detail=get_json(base+'/jobs/'+ident)
        except HTTPError as exc:
            if exc.code in (404,410):
                continue
            raise
        finally:
            time.sleep(.25)
        if not detail.get('content'):
            continue
        yield {**row,**detail}

def board_jobs(source,board,company,roles=None):
    slug=quote(board,safe='')
    if source=='greenhouse':
        raw=greenhouse_rows(f'https://boards-api.greenhouse.io/v1/boards/{slug}',roles)
        for r in raw:
            yield dict(source=source,company=company,title=r['title'],location=(r.get('location') or {}).get('name',''),description=plain(r.get('content')),url=r['absolute_url'],apply_url=r['absolute_url'],remote=0)
    elif source=='lever':
        raw=get_json(f'https://api.lever.co/v0/postings/{slug}?mode=json')
        for r in raw:
            c=r.get('categories') or {}; loc='; '.join(c.get('allLocations') or [c.get('location') or '']); desc=' '.join([r.get('descriptionPlain') or '',r.get('additionalPlain') or '',* [plain(x.get('content')) for x in r.get('lists',[])]])
            yield dict(source=source,company=company,title=r['text'],location=loc,description=desc,url=r['hostedUrl'],apply_url=r.get('applyUrl') or r['hostedUrl'],remote=int(r.get('workplaceType')=='remote'))
    elif source=='ashby':
        raw=get_json(f'https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true')['jobs']
        for r in raw:
            if r.get('isListed') is False: continue
            yield dict(source=source,company=company,title=r['title'],location=r.get('location') or '',description=r.get('descriptionPlain') or plain(r.get('descriptionHtml')),url=r['jobUrl'],apply_url=r.get('applyUrl') or r['jobUrl'],remote=int(bool(r.get('isRemote'))))
    elif source=='smartrecruiters':
        yield from smartrecruiters(slug,company,roles)
    else: raise ValueError('Unknown board provider')

def smartrecruiters(slug,company,roles=None):
    base=f'https://api.smartrecruiters.com/v1/companies/{slug}/postings'
    for offset in range(0,2000,100):
        data=get_json(base+'?'+urlencode({'limit':100,'offset':offset,'country':'US'}))
        rows=data['content']
        for row in rows:
            if roles and not any(title_matches(row.get('name',''),role) for role in roles): continue
            ident=row.get('id') or row.get('uuid')
            if not ident: continue
            try: detail=get_json(base+'/'+quote(str(ident),safe=''))
            except HTTPError as e:
                if e.code in (404,410): continue
                raise
            finally: time.sleep(.25)
            loc=detail.get('location') or row.get('location') or {}
            if loc.get('country','US').upper() not in ('US','USA','UNITED STATES'): continue
            location=', '.join(str(loc[k]) for k in ('city','region','country') if loc.get(k))
            if loc.get('remote'): location='Remote - '+location
            sections=(detail.get('jobAd') or {}).get('sections') or {}
            desc=' '.join(plain(x.get('text','')) for k,x in sections.items() if isinstance(x,dict) and k!='companyDescription')
            url=detail.get('postingUrl') or 'https://jobs.smartrecruiters.com/'+slug+'/'+quote(str(ident),safe='')
            apply_url=detail.get('applyUrl') or url
            if not desc.strip(): continue
            yield dict(source='smartrecruiters',company=company,title=detail.get('name') or row['name'],location=location,description=desc,url=url,apply_url=apply_url,remote=int(bool(loc.get('remote'))))
        if len(rows)<100 or offset+len(rows)>=int(data.get('totalFound',offset+len(rows))): return
        time.sleep(.5)

def jobicy_jobs(report=lambda message: None):
    """Key-free public feed. One refresh per hour; cached pages are reusable locally."""
    cache=DATA/'jobicy-public.json'
    now=time.time()
    previous={}
    try: previous=json.loads(cache.read_text())
    except (OSError,ValueError): pass
    if now-float(previous.get('attempted',0))<3600:
        report('Jobicy: using cached public feed (refresh limited to once per hour)')
        rows=previous.get('rows',[])
    else:
        # Persist even a failed attempt to avoid repeated requests on throttling.
        def persist(payload):
            tmp=cache.with_suffix('.tmp')
            tmp.write_text(json.dumps(payload)); tmp.chmod(0o600); tmp.replace(cache)
        persist({'attempted':now,'rows':previous.get('rows',[])})
        rows=[]; cursor=None
        for _ in range(5):
            q={'count':100,'geo':'usa'}
            if cursor: q['cursor']=cursor
            try: data=get_json('https://jobicy.com/api/jobs?'+urlencode(q))
            except Exception as e:
                report('Jobicy refresh incomplete: '+str(e)[:100]); break
            rows.extend(data['jobs'])
            next_cursor=data.get('nextCursor')
            if not next_cursor or next_cursor==cursor: break
            cursor=next_cursor; time.sleep(.5)
        persist({'attempted':now,'rows':rows})
    for row in rows:
        url=row.get('url','')
        if urlsplit(url).hostname not in ('jobicy.com','www.jobicy.com'): continue
        title=row.get('jobTitle'); company=row.get('companyName')
        if not title or not company: continue
        # USA-filtered feed; the original region remains visible for verification.
        yield dict(source='jobicy',company=company,title=title,location='Remote - United States eligibility: '+str(row.get('jobGeo') or 'verify'),description=plain(row.get('jobDescription') or row.get('jobExcerpt')),url=url,apply_url=url,remote=1)

def set_bookmarks(ids,saved):
    if not isinstance(ids,list) or len(ids)>10000 or any(not isinstance(i,str) for i in ids): raise ValueError('Invalid job IDs')
    if type(saved) is not bool: raise ValueError('Expected a boolean bookmark value')
    with connect() as db:
        db.executemany('UPDATE jobs SET bookmarked=? WHERE id=?',[(int(saved),i) for i in ids])

def mark_search_results(ids,recommended):
    with connect() as db:
        db.execute('UPDATE jobs SET latest_search=0,recommended=0 WHERE latest_search!=0 OR recommended!=0')
        db.executemany('UPDATE jobs SET latest_search=1,recommended=? WHERE id=?',[(int(i in recommended),i) for i in ids])

def usajobs(keyword,location=''):
    key=os.environ.get('USAJOBS_API_KEY'); email=os.environ.get('USAJOBS_EMAIL')
    if not key or not email: raise ValueError('Set USAJOBS_API_KEY and USAJOBS_EMAIL')
    for page in range(1,4):
        q={'Keyword':keyword,'ResultsPerPage':100,'Page':page,'WhoMayApply':'public'}
        if location: q['LocationName']=location
        r=get_json('https://data.usajobs.gov/api/search?'+urlencode(q),{'Authorization-Key':key,'User-Agent':email})['SearchResult']
        for item in r['SearchResultItems']:
            x=item['MatchedObjectDescriptor']; u=x['PositionURI']; a=(x.get('ApplyURI') or [u])[0]
            yield dict(source='usajobs',company=x.get('OrganizationName',''),title=x['PositionTitle'],location=x.get('PositionLocationDisplay',''),description=' '.join([x.get('QualificationSummary',''),(x.get('UserArea',{}).get('Details',{}).get('JobSummary') or '')]),url=u,apply_url=a,remote=0)
        if len(r['SearchResultItems'])<100: break

def discover(boards, federal=False):
    counts=[]
    with connect() as db:
        for b in boards:
            try:
                n=0
                for j in board_jobs(*b): upsert(db,j); n+=1
                counts.append({'board':b[2],'count':n})
            except Exception as e: counts.append({'board':b[2],'error':str(e)})
            time.sleep(.35)
        if federal:
            for term in ['information technology','computer science','data analyst','software developer']:
                try:
                    n=0
                    for j in usajobs(term): upsert(db,j); n+=1
                    counts.append({'board':'USAJOBS '+term,'count':n})
                except Exception as e: counts.append({'board':'USAJOBS '+term,'error':str(e)})
    return counts

def save_ai_reviews(reviews):
    with connect() as db:
        db.execute("UPDATE jobs SET ai_score=-1,ai_reason='' WHERE ai_score!=-1")
        db.executemany('UPDATE jobs SET ai_score=?,ai_reason=? WHERE id=?',[(v[0],v[1],k) for k,v in reviews.items()])

def all_jobs():
    import resume_library as library
    import autopilot
    p=load_profile(); rs=autopilot.resumes(p)
    with connect() as db: rows=[dict(r) for r in db.execute('SELECT * FROM jobs')]
    now=time.time(); result=[]
    for r in rows:
        if r['expires'] and r['expires']<=now:
            # Preserve personal bookmark/history links, but remove expired source listings from active display.
            if not r['bookmarked'] and r['status']=='new': continue
            r.update(description='',recommended=0,latest_search=0,ai_score=-1,ai_reason='',expired=True)
        else: r['expired']=False
        r.update(classify(r,p)); ranked=library.ranked(rs,r['title'],r['description'],p.get('roles',[])); r['resume_matches']=ranked; result.append(r)
    return sorted(result,key=lambda x:(x['recommended'],x['ai_score'],x['score'],x['seen']),reverse=True)

def update_status(ids,status,note=''):
    if status not in ('new','queued','opened','submitted','needs_review','skipped','interview','rejected','offer'): raise ValueError('Invalid status')
    with connect() as db:
        for i in ids:
            r=db.execute('SELECT status FROM jobs WHERE id=?',(i,)).fetchone()
            if not r: continue
            if r['status'] in ('submitted','interview','rejected','offer') and status in ('new','queued','opened'): continue
            db.execute('UPDATE jobs SET status=?,note=? WHERE id=?',(status,note,i))
