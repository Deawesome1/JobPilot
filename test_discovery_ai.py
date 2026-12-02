import os, unittest, tempfile, time, threading
from pathlib import Path
from unittest.mock import patch
import core, discovery_ai as ai

class DiscoveryTests(unittest.TestCase):
    def test_expansion_only_existing_roles(self):
        with patch.dict(os.environ,{'JOBPILOT_OLLAMA_MODEL':'test'}),patch.object(ai,'model_json',return_value={'aliases':[{'role':'data analyst','title':'Reporting Analyst'},{'role':'unrequested','title':'Manager'}]}):
            self.assertEqual(ai.expand_roles(['data analyst'],['sql'],lambda _:None),['data analyst','reporting analyst'])
    def test_review_cannot_create_job(self):
        j={'id':'a','title':'Analyst','description':'SQL','location':'IN'}
        with patch.dict(os.environ,{'JOBPILOT_OLLAMA_MODEL':'test'}),patch.object(ai,'model_json',return_value={'reviews':[{'id':'a','score':80,'reason':'SQL'},{'id':'invented','score':99,'reason':'fake'}]}):
            self.assertEqual(ai.semantic_review([j],['analyst'],['sql'],lambda _:None,threading.Event()),{'a':(80,'SQL')})
    def test_remote_source_retains_url(self):
        row={'title':'Data Analyst','companyName':'Example','guid':'example','applicationLink':'https://himalayas.app/companies/example/jobs/analyst?utm_source=api','expiryDate':time.time()+3600,'description':'<p>SQL</p>'}
        with tempfile.TemporaryDirectory() as root,patch.object(core,'DATA',Path(root)),patch.object(core,'get_json',return_value={'jobs':[row]}),patch.object(ai.time,'sleep'):
            result=list(ai.himalayas_jobs(['data analyst'],threading.Event(),lambda _:None))
        self.assertEqual(result[0]['apply_url'],row['applicationLink'])
        self.assertEqual(result[0]['description'],'SQL')
if __name__=='__main__': unittest.main()
