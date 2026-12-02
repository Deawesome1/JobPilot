import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import core, question_bank as bank, resume_library as library

class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        p=Path(t.name);m=patch.multiple(core,DATA=p,PROFILE=p/'profile.json');m.start();self.addCleanup(m.stop)
    def test_exact_alias_and_edit(self):
        bank.edit('targetsalary','80000')
        result=bank.observe(['expected annual base salary','salary?','maximum annual base salary'])['matches']
        self.assertEqual(result['expected annual base salary']['answer'],'80000')
        self.assertIn('pending',result['salary'])
        self.assertNotEqual(result['maximum annual base salary']['id'],'targetsalary')
    def test_merge_user_decision_and_delete(self):
        obs=bank.observe(['What is your preferred starting compensation?'])['matches']['what is your preferred starting compensation']['pending']
        bank.resolve(obs,'merge','targetsalary','75000')
        self.assertEqual(bank.observe(['What is your preferred starting compensation?'])['matches']['what is your preferred starting compensation']['answer'],'75000')
        bank.delete('targetsalary')
        self.assertNotIn('what is your preferred starting compensation',bank.observe(['What is your preferred starting compensation?'])['matches'])
    def test_conflict(self):
        bank.edit('targetsalary','80000');obs=bank.observe(['Annual compensation expectation'])['matches']['annual compensation expectation']['pending']
        with self.assertRaises(ValueError): bank.resolve(obs,'merge','targetsalary','90000')
    def test_alias_removal_is_respected(self):
        bank.add_alias('targetsalary','Preferred starting annual salary')
        self.assertEqual(bank.observe(['Preferred starting annual salary'])['matches']['preferred starting annual salary']['id'],'targetsalary')
        bank.remove_alias('targetsalary','Preferred starting annual salary')
        self.assertEqual(bank.observe(['Preferred starting annual salary'])['matches'],{})
    def test_sensitive(self):
        self.assertEqual(bank.observe(['Social Security Number','Password','Date of birth'])['matches'],{})
    def test_resume_selection(self):
        root=core.DATA; a=root/'data.txt';b=root/'it.txt';a.write_text('SQL Python');b.write_text('Linux troubleshooting')
        rs=[{'id':'a','name':'Data','path':str(a),'text':'Data Analyst SQL Python','skills':['sql','python'],'roles':['data analyst']},
            {'id':'b','name':'IT','path':str(b),'text':'IT Support Linux troubleshooting','skills':['linux','troubleshooting'],'roles':['it support']}]
        self.assertEqual(library.ranked(rs,'Data Analyst','SQL Python')[0]['id'],'a')
        self.assertEqual(library.ranked(rs,'IT Support','Linux troubleshooting')[0]['id'],'b')
if __name__=='__main__': unittest.main()
