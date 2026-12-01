import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import core, profile_intake as p

class IntakeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root=Path(temp.name); mocks=patch.multiple(core,DATA=root,PROFILE=root/'profile.json'); mocks.start(); self.addCleanup(mocks.stop)
        env=patch.dict(os.environ,{'JOBPILOT_OLLAMA_MODEL':''}); env.start(); self.addCleanup(env.stop)
    def test_contact_header(self):
        facts=p.extract('Jamie Example\nAustin, TX 78701\njamie@example.com | (512) 555-0123\nEducation\nOther City, NY\n')
        self.assertEqual(facts['name'],'Jamie Example')
        self.assertEqual(facts['state'],'TX'); self.assertEqual(facts['postal_code'],'78701')
        self.assertEqual(facts['email'],'jamie@example.com')
    def test_existing_profile_not_overwritten(self):
        result=p.intake({'email':'old@example.com'},'Jamie Example\njamie@example.com','resume.txt')
        self.assertEqual(result['email'],'old@example.com')
        self.assertEqual(result['resume_suggestions']['conflicts']['email'],'jamie@example.com')
        self.assertTrue(result['profile_review_required'])
    def test_ollama_fallback(self):
        with patch.dict(os.environ,{'JOBPILOT_OLLAMA_MODEL':'test'}),patch.object(p,'model_extract',side_effect=OSError):
            result=p.intake({},'Jamie Example\njamie@example.com','resume.txt')
        self.assertEqual(result['email'],'jamie@example.com')
    def job(self,n):
        url='https://example.com/'+str(n)
        with core.connect() as db: return core.upsert(db,dict(source='test',company='Example',title='Analyst',location='TX',description='SQL',url=url,apply_url=url,remote=0))
    def test_reuse_and_job_only(self):
        one,two=self.job(1),self.job(2)
        for job in (one,two): p.record(job,[p.question('Work authorization?',None,'select',['Yes','No'])])
        rows=p.pending(core.load_profile()); self.assertEqual(len(rows),2)
        with self.assertRaises(ValueError): p.answer(rows[0]['id'],'maybe',True)
        p.answer(rows[0]['id'],'Yes',False); self.assertEqual(len(p.pending(core.load_profile())),1)
        self.assertEqual(core.load_profile().get('answers',{}),{})
        p.answer(p.pending(core.load_profile())[0]['id'],'Yes',True)
        self.assertEqual(p.pending(core.load_profile()),[])
        self.assertEqual(core.load_profile()['answers']['Work authorization?'],'Yes')
    def test_state_options(self):
        self.assertEqual(p.choice_value('TX',['Texas','Indiana'],'state'),'Texas')
        self.assertEqual(p.choice_value('TX',['Indiana'],'state'),'')
if __name__=='__main__': unittest.main()
