import copy,hashlib,json,pathlib,tempfile,unittest
from unittest.mock import patch
import run
class ProgramGuards(unittest.TestCase):
 def test_actual_original_policy_identity(self):
  self.assertEqual(run.sha(run.ROOT/'retained-policy.json'),'6eb40e9c1cf1a42cff405ab598807c37ee85470c4056f1874c89ab5441d4d0ae')
  run.origin_guard()
 def test_archived_decisions_reproduce(self):run.calibrate()
 def test_corrupted_policy_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);(root/'retained-policy.json').write_text('{}')
   (root/'origin.json').write_text((run.ROOT/'origin.json').read_text())
   with patch.object(run,'ROOT',root):
    with self.assertRaises(AssertionError):run.origin_guard()
 def test_no_repeated_or_partial_response_seal(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);run.dump(root/'initial-seal.json',{})
   with patch.object(run,'WORK',root):
    with self.assertRaises(RuntimeError):run.run_requests('initial',[])
 def test_response_mutation_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);p=root/'raw/x/key.json';run.dump(p,{'v':1});run.dump(root/'x-seal.json',{'manifest':{'key':run.sha(p)}});run.dump(p,{'v':2})
   with patch.object(run,'WORK',root):
    with self.assertRaises(AssertionError):run.responses('x')
 def test_exact_statistics_boundary(self):
  self.assertEqual(run.two_sided(5,0),.0625)
  self.assertEqual(run.two_sided(6,0),.03125)
  self.assertEqual(run.two_sided(0,0),1)
  self.assertEqual(run.two_sided(3,3),1)
 def test_source_only_qualification_requires_case_identity(self):
  base={'tests':{'a':'pass','b':'failure','c':'skipped'}}
  good={'status':'EXECUTED','returncode':0,'tests':{'a':'pass','b':'pass','c':'skipped'}}
  self.assertTrue(run.native.repair_green(base,good))
  for bad in ({'a':'pass','b':'pass'}, {'a':'pass','b':'pass','c':'pass'}, {'a':'pass','b':'failure','c':'skipped'}):
   self.assertFalse(run.native.repair_green(base,{**good,'tests':bad}))
 def test_recipe_is_not_in_repair_prompt(self):
  c={'functions':[{'id':'f','source':'def f(): return 1','name':'f','start':1,'end':1}], 'source_path':'x.py','module_header':'','diagnostic':'failure'}
  with patch.object(run.loop,'features',return_value=[]):p=run.prompt_repair(c,['f'])
  self.assertNotIn('residual_specificity',p);self.assertNotIn('Retained investigation recipe',p)
 def test_ablation_zeroes_exact_declared_graph_features(self):
  rows=run.calibration_rows()
  r=rows[0];c=run.ctx.Context(r['case'],r['residual'],r['initial'])
  original=c.rows(r['initial']);ablated=c.rows(r['initial'],ablate=True)
  for k in original:
   for f in original[k]:self.assertEqual(ablated[k][f],0 if f in run.ctx.GRAPH else original[k][f])
 def test_full_exposure_ledger_not_only_admitted_cases(self):
  refs=run.load(run.ROOT/'exposure-refs.json');self.assertEqual(len(refs),563)
  self.assertTrue(any(any('qualification' in p or 'admission' in p for p in r.get('paths',[])) for r in refs))
 def test_no_missing_whole_function_patch(self):
  with self.assertRaises(ValueError):run.native.patch_source('def f():\n return 1\n',[],['f@1'])
 def test_model_credential_refused_by_native_grader(self):
  with patch.dict(run.os.environ,{'OPENAI_API_KEY':'test-only'}):
   with self.assertRaises(RuntimeError):run.runtime.native_test('/nonexistent','t.py','s.py')
 def test_first_per_repository_is_not_raw_admission_count(self):
  rows=[{'repo':'one/repo','id':'a'},{'repo':'ONE/repo','id':'b'},{'repo':'two/repo','id':'c'}]
  self.assertEqual([r['id'] for r in run.first_per_repository(rows)],['a','c'])
  with self.assertRaises(ValueError):run.assert_cohort_unique(rows)
  run.assert_cohort_unique(run.first_per_repository(rows))
 def test_duplicate_case_identity_is_rejected(self):
  with self.assertRaises(ValueError):run.assert_cohort_unique([{'repo':'one/repo','id':'a'},{'repo':'two/repo','id':'a'}])
if __name__=='__main__':unittest.main()
