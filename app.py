import base64, json, os, secrets, sys, csv, io, webbrowser, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import core, autopilot, profile_intake as intake, question_bank as bank, resume_library as library
TOKEN=secrets.token_urlsafe(32)
PORT=int(os.environ.get('JOBPILOT_PORT','8795'))
HOST=f'127.0.0.1:{PORT}'
LOCK=threading.Lock()

def import_csv(text):
    n=0; errors=[]
    with core.connect() as db:
        for row in csv.DictReader(io.StringIO(text)):
            try:
                j={k:(row.get(k) or '') for k in ('company','title','location','description','url','apply_url')}
                if not j['title'] or not j['company']: raise ValueError('Missing company/title')
                j['apply_url']=j['apply_url'] or j['url']; j['source']='import'; j['remote']=int(str(row.get('remote','')).lower() in ('1','true','yes'))
                core.upsert(db,j); n+=1
            except Exception as e: errors.append(f'Row {n+len(errors)+2}: {e}')
    return {'count':n,'errors':errors}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,data,status=200,ctype='application/json'):
        if isinstance(data,dict) or isinstance(data,list): data=json.dumps(data).encode()
        if isinstance(data,str): data=data.encode()
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'"); self.end_headers(); self.wfile.write(data)
    def allowed(self): return self.headers.get('Host')==HOST
    def do_GET(self):
        if not self.allowed(): return self.send({'error':'Invalid host'},403)
        path=urlsplit(self.path).path
        if path=='/': return self.send((core.ROOT/'index.html').read_text().replace('TOKEN_PLACEHOLDER',TOKEN),ctype='text/html; charset=utf-8')
        if path in ('/ui.js','/knowledge.js','/style.css'): return self.send((core.ROOT/path[1:]).read_bytes(),ctype='text/javascript' if path.endswith('.js') else 'text/css')
        if self.headers.get('X-JobPilot-Token')!=TOKEN: return self.send({'error':'Invalid token'},403)
        try:
            if path=='/api/profile': return self.send(core.load_profile())
            if path=='/api/bank': return self.send(bank.snapshot())
            if path=='/api/resumes':
                p=core.load_profile(); return self.send(library.list_resumes(autopilot.resumes(p),p.get('roles',[])))
            if path=='/api/extension-profile':
                p=core.load_profile()
                if p.get('profile_review_required'): raise ValueError('Review and save your profile before importing it into the extension')
                return self.send({'fields':{k:p.get(k,'') for k in intake.FIELDS},'answers':p.get('answers',{})})
            if path=='/api/questions': return self.send(intake.pending(core.load_profile()))
            if path=='/api/run': return self.send(autopilot.state())
            if path=='/api/recommend': return self.send(autopilot.recommend(core.load_profile()))
            if path=='/api/jobs': return self.send(core.all_jobs())
            if path=='/api/boards': return self.send(json.loads((core.ROOT/'boards.json').read_text()))
            if path=='/api/export':
                out=io.StringIO(); cols=['id','source','company','title','location','score','geo','relocation','status','bookmarked','first_seen','seen','latest_search','recommended','url','apply_url','note']; w=csv.DictWriter(out,fieldnames=cols,extrasaction='ignore'); w.writeheader()
                saved_only=urlsplit(self.path).query=='saved=1'
                for j in core.all_jobs():
                    if saved_only and not j['bookmarked']: continue
                    w.writerow({k:("'"+str(v) if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in j.items()})
                return self.send(out.getvalue(),ctype='text/csv')
            return self.send({'error':'Not found'},404)
        except Exception as e: return self.send({'error':str(e)},400)
    def do_POST(self):
        if not self.allowed() or self.headers.get('Origin')!=f'http://{HOST}' or self.headers.get('X-JobPilot-Token')!=TOKEN: return self.send({'error':'Invalid origin/token'},403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size>20_000_000 or size<0: raise ValueError('Request too large')
            d=json.loads(self.rfile.read(size)); path=self.path
            if path=='/api/start':
                if not LOCK.acquire(False): return self.send({'error':'Discovery already running'},409)
                try: return self.send(autopilot.start(d))
                finally: LOCK.release()
            if path=='/api/stop': autopilot.STOP.set(); return self.send({'ok':True})
            if autopilot.state()['running']: return self.send({'error':'Stop or finish the current run before changing data'},409)
            if path=='/api/bank-observe': return self.send(bank.observe(d['labels'],str(d.get('origin',''))[:300]))
            if path=='/api/bank-edit': return self.send(bank.edit(d['id'],d.get('answer',''),d.get('label'),d.get('category'),d.get('overview')))
            if path=='/api/bank-delete': return self.send(bank.delete(d['id']))
            if path=='/api/bank-alias-add': return self.send(bank.add_alias(d['id'],d['label']))
            if path=='/api/bank-alias-delete': return self.send(bank.remove_alias(d['id'],d['label']))
            if path=='/api/bank-create': return self.send(bank.create(d['label'],d.get('category','Custom'),d.get('answer',''),d.get('overview',False)))
            if path=='/api/bank-pending-answer': return self.send(bank.pending_answer(d['id'],d['answer']))
            if path=='/api/bank-resolve': return self.send(bank.resolve(d['id'],d['decision'],d.get('target',''),d.get('answer')))
            if path=='/api/bank-analyze':
                ids=d.get('ids');
                if ids is not None and (not isinstance(ids,list) or len(ids)>150 or any(not isinstance(x,str) for x in ids)): raise ValueError('Invalid observations')
                return self.send(bank.analyze(ids))
            if path=='/api/resume-rank':
                p=core.load_profile(); return self.send(library.ai_choose(autopilot.resumes(p),str(d.get('title','')),str(d.get('description',''))))
            if path=='/api/resume-edit':
                p=core.load_profile(); rs=autopilot.resumes(p); selected=next((x for x in rs if x['id']==d['id']),None)
                if not selected: raise ValueError('Unknown résumé')
                if d.get('remove') is True:
                    rs=[x for x in rs if x['id']!=d['id']]
                    if p.get('resume')==selected['path']:
                        p['resume']=rs[-1]['path'] if rs else ''; p['resume_text']=rs[-1]['text'] if rs else ''
                else:
                    selected['roles']=[str(x).strip()[:100] for x in d.get('roles',[])[:80] if str(x).strip()]
                    selected['name']=str(d.get('name') or selected['name'])[:200]
                p['resumes']=rs; core.save_profile(p); return self.send({'ok':True})
            if path=='/api/bookmarks': core.set_bookmarks(d['ids'],d['saved']); return self.send({'ok':True})
            if path=='/api/extension-learn':
                answers=d.get('answers',{})
                if not isinstance(answers,dict) or len(answers)>200: raise ValueError('Invalid answers')
                p=core.load_profile(); existing=dict(p.get('answers',{})); accepted=0
                for k,v in answers.items():
                    if not isinstance(k,str) or not isinstance(v,str) or not k.strip() or not v.strip() or len(k)>300 or len(v)>3000 or intake.SENSITIVE.search(k): continue
                    if not any(intake.norm(k)==intake.norm(old) for old in existing): existing[k]=v; accepted+=1
                p['answers']=existing; core.save_profile(p); return self.send({'accepted':accepted})
            if path=='/api/question-answer': return self.send(intake.answer(d['id'],d['value'],d.get('reuse') is True))
            if path=='/api/profile':
                p=core.load_profile()
                for k in (*intake.FIELDS,'skills','roles','allowed_origins','answers','crawl_origins','crawl_urls','extra_boards','auto_sites'):
                    if k in d: p[k]=d[k]
                if all(k in d for k in intake.FIELDS):
                    if p.get('state'):
                        p['state']=intake.STATES.get(p['state'].lower(),p['state'].upper())
                        if p['state'] not in core.STATES: raise ValueError('Use a valid US state abbreviation or name')
                    p['profile_review_required']=False
                core.save_profile(p); return self.send({'ok':True})
            if path=='/api/resume':
                blob=base64.b64decode(d['data'],validate=True)
                p=autopilot.add_resume(core.load_profile(),d['filename'],blob,d.get('roles',[])); core.save_profile(p); return self.send(p)
            if path=='/api/discover':
                if not LOCK.acquire(blocking=False): return self.send({'error':'Discovery already running'},409)
                try:
                    boards=d['boards']; assert isinstance(boards,list) and len(boards)<=150
                    return self.send({'results':core.discover(boards,d.get('federal',False))})
                finally: LOCK.release()
            if path=='/api/import': return self.send(import_csv(d['csv']))
            if path=='/api/status': core.update_status(d['ids'],d['status'],d.get('note','')); return self.send({'ok':True})
            return self.send({'error':'Not found'},404)
        except Exception as e: return self.send({'error':str(e)},400)

if __name__=='__main__':
    os.umask(0o077)
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    print(f'JobPilot: http://{HOST} (Ctrl+C to stop)',flush=True)
    if '--no-browser' not in sys.argv: threading.Timer(.5,lambda:webbrowser.open(f'http://{HOST}')).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
