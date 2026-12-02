import os,tempfile,unittest
from unittest.mock import patch
TEMP=tempfile.TemporaryDirectory(); os.environ['JOBPILOT_DATA']=TEMP.name
import core,apply,app
class Test(unittest.TestCase):
    def setUp(self):
        with core.connect() as db: db.execute('DELETE FROM jobs')
        self.p={**core.DEFAULT,'state':'IN','city':'Indianapolis','skills':['python','sql','linux']}
    def job(self,**kw):
        return dict(source='test',company='Example',title='Junior Data Analyst',location='Indianapolis, IN',description='Python and SQL',url='https://example.com/job?id=1',apply_url='https://example.com/apply/1',remote=0)|kw
    def test_match(self):
        a=core.classify(self.job(),self.p); self.assertEqual(a['geo'],'Indiana'); self.assertGreater(a['score'],65); self.assertEqual(a['skills'],['python','sql'])
    def test_relocation(self):
        a=core.classify(self.job(location='Austin, TX',description='No relocation assistance'),self.p); self.assertEqual(a['geo'],'US relocation'); self.assertEqual(a['relocation'],'not offered')
    def test_remote(self):
        self.assertEqual(core.classify(self.job(location='Remote - United States'),self.p)['geo'],'US remote / verify IN eligibility')
    def test_senior(self):
        self.assertLess(core.classify(self.job(title='Senior Data Analyst',description='5 years of experience'),self.p)['score'],48)
    def test_dedup_and_status(self):
        with core.connect() as db:
            i=core.upsert(db,self.job()); self.assertEqual(i,core.upsert(db,self.job(url='https://example.com/job?id=1&utm_source=x'))); self.assertNotEqual(i,core.upsert(db,self.job(url='https://example.com/job?id=2')))
        core.update_status([i],'submitted'); core.update_status([i],'queued'); self.assertEqual(next(j['status'] for j in core.all_jobs() if j['id']==i),'submitted')
    def test_origin(self):
        with self.assertRaises(ValueError): core.origin('javascript:alert(1)')
        self.assertFalse(apply.allowed('https://www.indeed.com/jobs',{'allowed_origins':['https://www.indeed.com']}))
        self.assertTrue(apply.allowed('https://example.com/apply',{'allowed_origins':['https://example.com']}))
    def test_unauthorized_recipe(self):
        self.assertIsNone(apply.recipe_for('https://example.com/apply/1',[{'origin':'https://example.com','path_prefix':'/apply/','authorized':False}]))
    def test_greenhouse(self):
        with patch('core.get_json',return_value={'jobs':[{'title':'Data Analyst','location':{'name':'Indiana'},'content':'<p>SQL</p>','absolute_url':'https://example.com/1'}]}):
            self.assertEqual(next(core.board_jobs('greenhouse','example','Example'))['description'],'SQL')
    def test_response_limit_is_explicit(self):
        from io import BytesIO
        with patch('core.JSON_LIMIT',5),patch('core.urlopen',return_value=BytesIO(b'{"long":true}')):
            with self.assertRaises(core.ResponseTooLarge): core.get_json('https://example.com')
    def test_greenhouse_large_board_fallback(self):
        base='https://boards-api.greenhouse.io/v1/boards/example'
        rows={'jobs':[{'id':1,'title':'Data Analyst','absolute_url':'https://example.com/1','location':{'name':'Indiana'}},{'id':2,'title':'Marketing Manager'}]}
        with patch('core.get_json',side_effect=[core.ResponseTooLarge('too large'),rows,{'content':'<p>SQL</p>'}]) as mock,patch('core.time.sleep'):
            found=list(core.board_jobs('greenhouse','example','Example',roles=['data analyst']))
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['description'],'SQL')
        self.assertEqual([c.args[0] for c in mock.call_args_list],[base+'/jobs?content=true',base+'/jobs',base+'/jobs/1'])
    def test_bookmarks_survive_refresh(self):
        with core.connect() as db: ident=core.upsert(db,self.job())
        core.set_bookmarks([ident],True)
        core.mark_search_results([ident],{ident})
        with core.connect() as db: core.upsert(db,self.job(description='Updated SQL'))
        row=next(j for j in core.all_jobs() if j['id']==ident)
        self.assertEqual((row['bookmarked'],row['latest_search'],row['recommended']),(1,1,1))
        core.mark_search_results([],set())
        row=next(j for j in core.all_jobs() if j['id']==ident)
        self.assertEqual((row['bookmarked'],row['latest_search']),(1,0))
        core.set_bookmarks([ident],False)
        self.assertTrue(any(j['id']==ident for j in core.all_jobs()))
    def test_smartrecruiters(self):
        rows={'content':[{'id':'123','name':'Data Analyst'}],'totalFound':1}
        detail={'name':'Data Analyst','location':{'city':'Indianapolis','region':'IN','country':'US'},'postingUrl':'https://jobs.smartrecruiters.com/example/123','jobAd':{'sections':{'jobDescription':{'text':'<p>SQL</p>'}}}}
        with patch('core.get_json',side_effect=[rows,detail]),patch('core.time.sleep'):
            j=next(core.board_jobs('smartrecruiters','example','Example',['data analyst']))
        self.assertEqual(j['description'],'SQL')
        self.assertEqual(j['apply_url'],detail['postingUrl'])
    def test_jobicy_public_feed(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        row={'url':'https://jobicy.com/jobs/example','jobTitle':'Data Analyst','companyName':'Example','jobGeo':'USA','jobDescription':'<p>SQL</p>'}
        with TemporaryDirectory() as root,patch('core.DATA',Path(root)),patch('core.get_json',return_value={'jobs':[row],'nextCursor':None}) as fetch:
            first=list(core.jobicy_jobs())
            second=list(core.jobicy_jobs())
        self.assertEqual(first,second)
        self.assertEqual(first[0]['url'],row['url'])
        self.assertEqual(first[0]['source'],'jobicy')
        self.assertEqual(fetch.call_count,1)
    def test_title_variants(self):
        self.assertTrue(core.title_matches('System Administrator','systems administrator'))
        self.assertTrue(core.title_matches('Quality Assurance Analyst','qa analyst'))
        self.assertFalse(core.title_matches('Marketing Manager','data analyst'))
    def test_lever(self):
        with patch('core.get_json',return_value=[{'text':'QA Engineer','categories':{'location':'Remote'},'descriptionPlain':'Python','hostedUrl':'https://example.com/1','applyUrl':'https://example.com/2','workplaceType':'remote'}]):
            self.assertEqual(next(core.board_jobs('lever','example','Example'))['remote'],1)
    def test_ashby(self):
        with patch('core.get_json',return_value={'jobs':[{'title':'Developer','location':'IN','descriptionPlain':'SQL','jobUrl':'https://example.com/1','applyUrl':'https://example.com/2'}]}):
            self.assertEqual(next(core.board_jobs('ashby','example','Example'))['apply_url'],'https://example.com/2')
    def test_csv(self):
        r=app.import_csv('company,title,location,description,url\nExample,Data Analyst,Indiana,SQL,https://example.com/job\n'); self.assertEqual(r['count'],1)
    def test_resume(self):
        p=core.DATA/'sample.txt';p.write_text('Python, SQL, C++');self.assertIn('c++',core.skills_in(core.read_resume(p)))
if __name__=='__main__': unittest.main()
