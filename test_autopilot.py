import unittest,tempfile,os,json,shutil,threading
from pathlib import Path
from unittest.mock import patch
import core,autopilot as a

class AutoTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name); self.patch=patch.multiple(core,DATA=root,PROFILE=root/'profile.json'); self.patch.start(); self.addCleanup(self.patch.stop)
        self.p=dict(core.DEFAULT,name='Test Person',email='test@example.com',state='IN',city='Indianapolis',skills=[])
        a.add_resume(self.p,'data.txt',b'Python SQL Excel computer science',['data analyst']); a.add_resume(self.p,'support.txt',b'Linux troubleshooting networking',['IT support'])
    def job(self,**kw): return dict(source='test',company='Test Company',title='Junior Data Analyst',location='Indianapolis, IN',description='Python and SQL',url='https://example.com/job/1',apply_url='https://example.com/apply/1',remote=0)|kw
    def test_resume_variants(self):
        self.assertEqual(len(a.resumes(self.p)),2); self.assertEqual(a.match(self.job(),self.p,['data analyst'])['resume']['name'],'data.txt'); self.assertIn('operations analyst',a.recommend(self.p))
    def test_custom_titles(self):
        j=self.job(title='Research Assistant',description='Python SQL'); self.assertTrue(a.match(j,self.p,['research assistant'])['roles'])
    def test_eligibility(self):
        s=a.settings_of({'roles':['data analyst'],'relocation':'assistance','remote':True})
        for j,yes in [(self.job(),True),(self.job(location='Austin, TX'),False),(self.job(location='Austin, TX',description='Python SQL; relocation assistance'),True),(self.job(title='Senior Data Analyst'),False),(self.job(description='Python SQL and 5 years of experience'),False),(self.job(location='Toronto, Canada'),False)]:
            self.assertEqual(a.eligible(j,a.match(j,self.p,s['roles']),s),yes,j)
    def test_web_schema(self):
        data={'@context':'https://schema.org','@graph':[{'@type':'JobPosting','title':'Data Analyst','description':'<p>Python</p>','hiringOrganization':{'name':'Example'},'jobLocation':{'address':{'addressLocality':'Indianapolis','addressRegion':'IN','addressCountry':'US'}}}]}
        html='<script type="application/ld+json">'+json.dumps(data)+'</script>'; j=list(a.parse_postings(html,'https://example.com/1'))[0]; self.assertEqual(j['location'],'Indianapolis, IN, US'); self.assertEqual(j['description'],'Python')
        data['@graph'][0]['validThrough']='2000-01-01'; self.assertEqual(list(a.parse_postings('<script type="application/ld+json">'+json.dumps(data)+'</script>','https://example.com/1')),[])
    def test_board_discovery(self):
        self.assertEqual(a.board_from_url('https://jobs.lever.co/acme/abc'),['lever','acme','acme']); self.assertIsNone(a.board_from_url('https://fake.example/jobs'))
    def test_mock_run_and_duplicate(self):
        core.save_profile(self.p); s=a.settings_of({'roles':['data analyst'],'auto':False}); a.STOP.clear(); a.RUN_LOCK.acquire(); a.change(running=True,phase='starting',log=[])
        with patch.object(a,'search_web',return_value=[]),patch.object(core,'board_jobs',return_value=[self.job()]),patch.object(a.time,'sleep'),patch.dict(os.environ,{'USAJOBS_API_KEY':'','USAJOBS_EMAIL':''}): a.run(self.p,s)
        self.assertEqual(len(core.all_jobs()),1); self.assertEqual(core.all_jobs()[0]['status'],'new'); self.assertTrue((core.DATA/'last_run.json').exists())
        core.update_status([core.all_jobs()[0]['id']],'submitted'); a.RUN_LOCK.acquire(); a.change(running=True,phase='starting',log=[])
        with patch.object(a,'search_web',return_value=[]),patch.object(core,'board_jobs',return_value=[self.job()]),patch.object(a.time,'sleep'),patch.dict(os.environ,{'USAJOBS_API_KEY':'','USAJOBS_EMAIL':''}): a.run(self.p,s)
        self.assertEqual(a.state()['eligible'],0)
        self.assertEqual(core.all_jobs()[0]['status'],'submitted')
    def test_search_without_resume(self):
        p=dict(core.DEFAULT,state='IN',city='Indianapolis'); core.save_profile(p)
        s=a.settings_of({'roles':['data analyst'],'auto':False,'remote':False})
        a.STOP.clear(); a.RUN_LOCK.acquire(); a.change(running=True,phase='starting',log=[])
        with patch.object(a,'search_web',return_value=[]),patch.object(core,'board_jobs',return_value=[self.job()]),patch.object(a.time,'sleep'),patch.dict(os.environ,{'USAJOBS_API_KEY':'','USAJOBS_EMAIL':''}): a.run(p,s)
        rows=core.all_jobs(); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['latest_search'],1); self.assertEqual(rows[0]['status'],'new')
    @unittest.skipUnless(shutil.which('chromium'),'System Chromium not installed')
    def test_browser_confirm_and_unknown_question(self):
        from playwright.sync_api import sync_playwright
        base='<form method="post" action="/apply"><label>Full name<input required name="name"></label><label>Email<input required name="email" type="email"></label><label>Resume<input required name="resume" type="file"></label>{}<button type="submit">Submit application</button></form>'
        for extra,should_submit in [('',True),('<label>Unknown required answer<input required name="unknown"></label>',False),('<fieldset><legend>Are you available to travel?</legend><label>Yes<input type="radio" name="travel" required value="yes"></label><label>No<input type="radio" name="travel" value="no"></label></fieldset>',False)]:
            posts=[]
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=shutil.which('chromium'),headless=True,args=['--no-sandbox']); page=browser.new_page()
                # Fixture uses the real browser DOM and submit event without network navigation.
                page.set_content(base.format(extra).replace('action="/apply"','action="https://example.com/apply"')+ '<script>window.posts=0;document.querySelector("form").addEventListener("submit", e=>{e.preventDefault();window.posts++;document.body.innerHTML="<h1>Thank you for your application.</h1>";});</script>')
                with patch.object(core,'origin',return_value='https://example.com'):
                    if should_submit: a.generic_submit(page,self.p,{'origin':'https://example.com'}); self.assertEqual(page.evaluate('window.posts'),1)
                    else:
                        with self.assertRaisesRegex(ValueError,'Unanswered field'): a.generic_submit(page,self.p,{'origin':'https://example.com'})
                        self.assertEqual(page.evaluate('window.posts'),0)
                        self.assertEqual(page.locator('input[name=name]').input_value(),'')
                        if 'travel' in extra:
                            a.generic_submit(page,{**self.p,'answers':{'Are you available to travel?':'Yes'}},{'origin':'https://example.com'})
                            self.assertEqual(page.evaluate('window.posts'),1)
                browser.close()
if __name__=='__main__': unittest.main()
