"""Prospective source-native causal reuse of an authenticated executable selector."""
import ast,base64,collections,concurrent.futures,gzip,hashlib,json,math,os,pathlib,re,shutil,sys,tarfile,tempfile,time,urllib.parse,urllib.request,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'engine'))
import native,loop,context_acquisition as ctx,admit_legacy as legacy
import runtime,acquire_legacy as acquisition
WORK=ROOT/'work';DATA=ROOT/'data'
ARMS=('retained','ablated','conventional','ordinary','same_context')
MAP={'retained':'learned','ablated':'learned_no_dependencies','conventional':'conventional_expand'}
MODEL='gpt-6.2-sol';MAX_CALLS=144

def dump(p,x,exclusive=False):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x' if exclusive else 'w') as f:json.dump(x,f,sort_keys=True,ensure_ascii=False,indent=2);f.write('\n')
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stable(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def binding():return {str(p.relative_to(ROOT)):sha(p) for p in ROOT.rglob('*') if p.is_file() and p.parts[len(ROOT.parts)] not in ('data','work','public','private','rejected','sources','prior-download','prior-A','__pycache__') and '__pycache__' not in p.parts and (p.suffix in ('.py','.json','.md','.txt','.b64') or p.name=='Dockerfile') and p.name not in ('calibration.json','MANIFEST.json')}
def origin_guard():
 origin=load(ROOT/'origin.json')
 assert sha(ROOT/'retained-policy.json')==origin['policy_sha256']=='6eb40e9c1cf1a42cff405ab598807c37ee85470c4056f1874c89ab5441d4d0ae'
 for n,h in origin['unchanged_files'].items():assert sha(ROOT/n)==h,n
 return load(ROOT/'retained-policy.json')
def guard():
 origin_guard();f=load(DATA/'cohort-freeze.json');assert f['code']==binding()
 for n,h in f['files'].items():assert sha(ROOT/n)==h,n
 return f

def calibration_rows():
 payload=json.loads(gzip.decompress(base64.b64decode((ROOT/'calibration.b64').read_text())))
 return [{**r,'case':payload['cases'][r['case_id']]} for r in payload['trials']]

def calibrate():
 policy=origin_guard();rows=calibration_rows()
 for r in rows:
  out=ctx.acquire(ctx.Context(r['case'],r['residual'],r['initial']),r['arm'],policy)
  assert out['selected']==r['expected'],(r['arm'],r['expected'])
 print('OLD_EXPOSED_CALIBRATION',len(rows),'not new transfer evidence',flush=True)

def request(url):
 for attempt in range(3):
  headers={'User-Agent':'mathgraph-prospective-program-20261129','Accept':'application/vnd.github+json'}
  if os.environ.get('GITHUB_TOKEN'):headers['Authorization']='Bearer '+os.environ['GITHUB_TOKEN']
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=45) as r:return json.load(r)
  except urllib.error.HTTPError as e:
   if e.code not in (403,429,500,502,503) or attempt==2:raise
   time.sleep(30)

def metadata(repo):
 canonical=request('https://api.github.com/repos/'+repo)['full_name'];sel=load(ROOT/'selection.json')
 if canonical.lower() in sel['repo_exclusions']:return {'canonical':canonical,'status':'EXCLUDED_CANONICAL_REPOSITORY','candidates':[]}
 url='https://api.github.com/search/issues?'+urllib.parse.urlencode({'q':'repo:'+canonical+' is:pr is:merged fix in:title','sort':'created','order':'desc','per_page':12})
 result=request(url)
 dump(DATA/'metadata'/(repo.replace('/','_')+'.json'),{'canonical':canonical,'search':result},True)
 return {'canonical':canonical,'status':'METADATA','candidates':result.get('items',[])[:12]}

def first_per_repository(rows):
 seen=set();out=[]
 for row in rows:
  key=row['repo'].lower()
  if key not in seen:seen.add(key);out.append(row)
 return out

def assert_cohort_unique(rows):
 if len(rows)!=len({r['repo'].lower() for r in rows}):raise ValueError('duplicate repository in cohort')
 if len(rows)!=len({r['id'] for r in rows}):raise ValueError('duplicate case identity')

def preload_A(environment):
 archive=ROOT/'prior-download/evidence.zip'
 assert sha(archive)==load(ROOT/'selection.json')['A_inner_sha256']
 out=ROOT/'prior-A';out.mkdir()
 with zipfile.ZipFile(archive) as z:
  assert z.testzip() is None
  for n in z.namelist():assert (out/n).resolve().is_relative_to(out.resolve())
  z.extractall(out)
 manifest=load(out/'MANIFEST.json')
 for n,h in manifest.items():assert sha(out/n)==h
 assert not (out/'work/raw/initial').exists(),'A had solver outcomes'
 previous=load(out/'data/admission.json');selected=first_per_repository(previous['selected']);replays=[];new=[]
 assert len(selected)==5 and len(previous['selected'])==7
 for row in selected:
  ident=row['id'];old=out/'private'/ident;a=load(old/'authority.json')
  with tempfile.TemporaryDirectory(prefix='requalify-A-') as d:
   with tarfile.open(old/'base.tar.gz') as tar:tar.extractall(d,filter='data')
   tree=pathlib.Path(d)/'base';assert sha(tree/a['source_path'])==a['source_sha256'] and sha(tree/a['test_path'])==a['test_sha256']
   red=runtime.native_test(tree,a['test_path'],a['source_path'])
   (tree/a['source_path']).write_bytes((old/'author_source.py').read_bytes())
   green=runtime.native_test(tree,a['test_path'],a['source_path'])
   assert red['tests']==a['native']['base']['tests'] and green['tests']==a['native']['author']['tests']
   assert native.admit_red_green(red,green),'retained source authority changed'
  shutil.copytree(old,ROOT/'private'/ident)
  case=load(out/'public'/(ident+'.json'));case.update(diagnostic=red['diagnostic'],trace=red['trace'],tests=red['tests'])
  dump(ROOT/'public'/(ident+'.json'),case)
  a.update(environment=environment,native={'base':red,'author':green});dump(ROOT/'private'/ident/'authority.json',a)
  new.append({**row,'authority_sha256':sha(ROOT/'private'/ident/'authority.json'),'public_sha256':sha(ROOT/'public'/(ident+'.json')),'role':'retained-first-A-source-only-qualified'})
  replays.append({'id':ident,'original':red,'author':green})
 assert_cohort_unique(new)
 dump(DATA/'retained-A.json',{'run':46200387882,'archive_sha256':sha(archive),'raw_A_admissions':previous['selected'],'retained':new,'replays':replays,'prior_attempts':len(previous['attempts'])},True)
 print('RETAINED_A_REQUALIFIED',len(new),'discarded_as_independent',2,'not rescored model outcomes',flush=True)
 ordinal=max(int(r['id'].split('-')[-1]) for r in previous['attempts'] if r.get('id'))
 return new,ordinal

def admit():
 if (DATA/'admission.json').exists():raise RuntimeError('ADMISSION_ALREADY_STARTED')
 DATA.mkdir(exist_ok=True);WORK.mkdir(exist_ok=True)
 for folder in ('private','public','rejected','sources'):(ROOT/folder).mkdir(exist_ok=True)
 calibrate();env=runtime.environment();sel=load(ROOT/'selection.json')
 assert len(load(ROOT/'exposure-refs.json'))==563
 prior={(r['repo'].lower(),r['pr']) for r in load(ROOT/'exposure-refs.json')}
 attempts=[];chosen,count=preload_A(env);dump(DATA/'admission.json',{'status':'IN_PROGRESS','prior_A_attempts':322,'attempts':attempts,'selected':chosen},True)
 for repo in sel['candidate_pool']:
  if len(chosen)>=12:break
  started=0
  try:m=metadata(repo)
  except Exception as e:
   attempts.append({'repo':repo,'status':'UNKNOWN_REPOSITORY_METADATA','error':type(e).__name__});dump(DATA/'admission.json',{'status':'IN_PROGRESS','attempts':attempts,'selected':chosen});continue
  for item in m['candidates']:
   if len(chosen)>=12 or any(x['repo'].lower()==m['canonical'].lower() for x in chosen):break
   count+=1;row={'id':f'task-{count:04d}','repo':m['canonical'],'pr':item['number'],'status':'PENDING'};attempts.append(row)
   try:
    if (m['canonical'].lower(),item['number']) in prior:row['status']='EXCLUDED_PRIOR_REFERENCE';continue
    if not legacy.eligible_title(item['title']):row['status']='INELIGIBLE_TITLE';continue
    if started>=3:row['status']='NATIVE_CAP';continue
    pr=request('https://api.github.com/repos/'+m['canonical']+'/pulls/'+str(item['number']))
    if not pr.get('merged') or not pr.get('merge_commit_sha'):row['status']='INELIGIBLE_NOT_MERGED';continue
    commit=request('https://api.github.com/repos/'+m['canonical']+'/commits/'+pr['merge_commit_sha'])
    if len(commit.get('files',[]))>=300:row['status']='UNKNOWN_TRUNCATED_COMMIT';continue
    record={'commit':commit,'number':item['number']}
    def on_native():
     nonlocal started
     started+=1;row['native_started']=True
    value,status,used=acquisition.prepare(m['canonical'],record,env,row['id'],3-started,on_native)
    row['status']=status
    if status=='ADMITTED':
     public=load(ROOT/'public'/(row['id']+'.json'))
     if len(public['functions'])<5:row['status']='INELIGIBLE_LT5_FUNCTIONS';continue
     a=load(ROOT/'private'/row['id']/'authority.json')
     git=ROOT/'sources'/(m['canonical'].replace('/','_')+'.git')
     a['original_tree']=subprocess_output(['git','--git-dir='+str(git),'rev-parse',a['parent']+'^{tree}'])
     a['author_tree']=subprocess_output(['git','--git-dir='+str(git),'rev-parse',a['merge']+'^{tree}'])
     dump(ROOT/'private'/row['id']/'authority.json',a)
     fingerprint=(a['base_blob'],a['author_test_blob'])
     prior_sources=load(ROOT/'prior-source-identities.json')
     if any((x['source_blob'],x['author_test_blob'])==fingerprint for x in prior_sources):row['status']='EXCLUDED_PRIOR_SOURCE_PAIR';continue
     if any(x['original_tree']==a['original_tree'] or (x['source_blob'],x['author_test_blob'])==fingerprint for x in chosen):row['status']='EXCLUDED_DUPLICATE_SOURCE';continue
     chosen.append({**row,'authority_sha256':sha(ROOT/'private'/row['id']/'authority.json'),'public_sha256':sha(ROOT/'public'/(row['id']+'.json')),'original':a['parent'],'original_tree':a['original_tree'],'source_blob':a['base_blob'],'author_test_blob':a['author_test_blob']})
     print('ADMITTED',row['id'],row['repo'],row['pr'],len(public['functions']),runtime.counts(a['native']['base']),flush=True)
   except Exception as e:row.update(status='UNKNOWN_SOURCE_ADMISSION',error=type(e).__name__,detail=str(e)[:180])
   finally:dump(DATA/'admission.json',{'status':'IN_PROGRESS','environment':env,'attempts':attempts,'selected':chosen})
  print('REPOSITORY_COMPLETE',repo,len(chosen),len(attempts),flush=True)
 assert_cohort_unique(chosen)
 status='ADMITTED' if len(chosen)>=8 else 'UNKNOWN_INSUFFICIENT_COHORT'
 dump(DATA/'admission.json',{'status':status,'environment':env,'attempts':attempts,'selected':chosen})
 files={str(p.relative_to(ROOT)):sha(p) for folder in ('public','private') for p in (ROOT/folder).rglob('*') if p.is_file()}
 files['data/admission.json']=sha(DATA/'admission.json')
 dump(DATA/'cohort-freeze.json',{'code':binding(),'files':files,'case_ids':[x['id'] for x in chosen],'ready':status=='ADMITTED','environment':env},True)
 print('COHORT_COMPLETE',status,len(chosen),len(attempts),'FREEZE',sha(DATA/'cohort-freeze.json'),flush=True)
 with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('ready='+str(status=='ADMITTED').lower()+'\n')

def subprocess_output(cmd):
 import subprocess
 return subprocess.check_output(cmd,text=True).strip()
def cases():
 return [load(ROOT/'public'/(ident+'.json')) for ident in guard()['case_ids']]
def read_authority(c):return load(ROOT/'private'/c['id']/'authority.json')
def original(c,d):
 a=read_authority(c)
 with tarfile.open(ROOT/'private'/c['id']/'base.tar.gz') as tar:tar.extractall(d,filter='data')
 tree=pathlib.Path(d)/'base';assert sha(tree/a['source_path'])==a['source_sha256'] and sha(tree/a['test_path'])==a['test_sha256']
 return tree,a

def call(prompt):
 from openai import OpenAI
 r={'prompt':prompt,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'model':MODEL,'max_output_tokens':4000,'reasoning':'low'};start=time.monotonic()
 try:
  response=OpenAI(api_key=os.environ['OPENAI_API_KEY'],timeout=150,max_retries=0).responses.create(model=MODEL,input=prompt,reasoning={'effort':'low'},max_output_tokens=4000)
  text=response.output_text or '';r.update(status='RETURNED',raw=text,response_id=response.id,actual_model=response.model,usage=response.usage.model_dump() if response.usage else None)
  if text.strip().startswith('```'):text=text.strip();text=text[text.find('\n')+1:text.rfind('```')]
  try:r['response']=json.loads(text)
  except ValueError:r['status']='INVALID_RESPONSE'
 except Exception as e:r.update(status='UNKNOWN_TRANSPORT',error=type(e).__name__,http_status=getattr(e,'status_code',None))
 r['seconds']=time.monotonic()-start
 return r

def run_requests(phase,requests):
 total=sum(1 for _ in (WORK/'raw').rglob('*.json')) if (WORK/'raw').exists() else 0
 assert total+len(requests)<=MAX_CALLS
 if (WORK/(phase+'-seal.json')).exists():raise RuntimeError('no model resealing')
 for key,prompt in requests:
  if (WORK/'raw'/phase/(key+'.json')).exists():raise RuntimeError('no model response retry')
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  futures=[(key,pool.submit(call,prompt)) for key,prompt in requests]
  for key,f in futures:
   r=f.result();dump(WORK/'raw'/phase/(key+'.json'),r,True);print('MODEL',phase,key,r['status'],flush=True)
 seal={key:sha(WORK/'raw'/phase/(key+'.json')) for key,p in requests}
 dump(WORK/(phase+'-seal.json'),{'manifest':seal,'count':len(seal)},True)
 print('RESPONSES_SEALED',phase,len(seal),sha(WORK/(phase+'-seal.json')),flush=True)
def responses(phase):
 seal=load(WORK/(phase+'-seal.json'))
 for key,h in seal['manifest'].items():assert sha(WORK/'raw'/phase/(key+'.json'))==h
 return {k:load(WORK/'raw'/phase/(k+'.json')) for k in seal['manifest']}

def prompt_repair(c,selected,first=None):
 bodies={f['id']:f['source'] for f in c['functions'] if f['id'] in selected}
 assert set(bodies)==set(selected)
 return '\n'.join(['Repair the genuine original Python library behavior described by independently authored failing maintainer tests. All test bodies and author fixes are withheld. Output JSON only: {"edits":[{"id":"selected function id","replacement":"complete same-named function definition"}]} or {"edits":[]} to decline. At most two complete function replacements, only among supplied bodies. Preserve unrelated behavior. No test inspection/manipulation, file/network/process/credential access, dynamically executing generated source, new module-level imports, hardcoded test outputs or fabricated validation. Python stdlib names already in the module remain available. The original source and same exact native judge are fixed.','Source path: '+c['source_path'],'Module header: '+c['module_header'],'Original native diagnostics: '+c['diagnostic'][-9000:],'Original function feature inventory (same for every condition): '+json.dumps(loop.features(c),separators=(',',':')),'Initial attempted edit and actual residual (identical for every expansion condition): '+json.dumps(first,ensure_ascii=False,separators=(',',':')),'Selected original function bodies: '+json.dumps(bodies,ensure_ascii=False,separators=(',',':'))])

def initial_plan():
 guard();requests=[];plans={}
 for c in cases():
  selected=loop.rank(c,'fixed',{})[:2];p=prompt_repair(c,selected);plans[c['id']]={'selected':selected,'prompt_sha256':hashlib.sha256(p.encode()).hexdigest()};requests.append((c['id'],p))
 dump(WORK/'initial-plans.json',plans,True);run_requests('initial',requests)

def grade(c,record,selected,tag):
 result={'qualified':False,'status':'UNKNOWN_TRANSPORT','selected':selected}
 if record.get('actual_model') and not record['actual_model'].startswith(MODEL):result['status']='UNKNOWN_MODEL';return result
 if record['status'] not in ('RETURNED','INVALID_RESPONSE'):return result
 if record['status']=='INVALID_RESPONSE':result['status']='INVALID_PROPOSAL';return result
 obj=record.get('response');edits=obj.get('edits') if isinstance(obj,dict) else None
 if edits==[]:result['status']='DECLINED';return result
 with tempfile.TemporaryDirectory(prefix='program-judge-') as d:
  tree,a=original(c,d);old=(tree/a['source_path']).read_text()
  try:candidate=native.patch_source(old,edits,selected)
  except (ValueError,TypeError,KeyError,SyntaxError,RecursionError) as e:result.update(status='INVALID_PROPOSAL',error=str(e)[:180]);return result
  if candidate==old:result['status']='INVALID_UNCHANGED_PROPOSAL';return result
  (tree/a['source_path']).write_text(candidate);assert sha(tree/a['test_path'])==a['test_sha256']
  receipt=runtime.native_test(tree,a['test_path'],a['source_path']);dump(WORK/'native'/(tag+'.json'),receipt,True)
  result.update(native=receipt,candidate_sha256=hashlib.sha256(candidate.encode()).hexdigest(),qualified=native.repair_green(a['native']['base'],receipt))
  if result['qualified']:result['status']='QUALIFIED_NATIVE'
  elif receipt['status']=='EXECUTED' and receipt.get('returncode')==1 and set(receipt['tests'])==set(a['native']['base']['tests']) and all(v in ('pass','failure','skipped') for v in receipt['tests'].values()) and {k for k,v in receipt['tests'].items() if v=='skipped'}=={k for k,v in a['native']['base']['tests'].items() if v=='skipped'}:result['status']='EXECUTED_NOT_QUALIFIED'
  else:result['status']='UNKNOWN_NATIVE'
  out=WORK/'candidates'/(tag+'.py');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(candidate)
 return result

def residual(c,first):
 if first['qualified']:return {'status':'ALREADY_SOLVED'}
 failed=ctx.testfail(c['trace'])
 if first['status'] in ('DECLINED','INVALID_PROPOSAL','INVALID_UNCHANGED_PROPOSAL'):
  return {'status':'ELIGIBLE_OPERATIONAL_NONREPAIR','ids':sorted(failed),'resolved':[],'diagnostic':c['diagnostic']}
 if first['status']!='EXECUTED_NOT_QUALIFIED':return {'status':'UNKNOWN_TRIGGER'}
 current=ctx.testfail(first['native']['trace'])
 if not current or not current<=set(c['trace']):return {'status':'UNKNOWN_TRIGGER'}
 return {'status':'ELIGIBLE_NATIVE_RESIDUAL','ids':sorted(current),'resolved':sorted(failed-current),'diagnostic':first['native']['diagnostic']}

def initial_judge():
 guard();raw=responses('initial');plans=load(WORK/'initial-plans.json');rows={}
 for c in cases():
  p=plans[c['id']];r=grade(c,raw[c['id']],p['selected'],c['id']+'-initial');rows[c['id']]={'initial':r,'call':raw[c['id']].get('response'),'residual':residual(c,r)}
  print('INITIAL',c['id'],r['status'],flush=True)
 dump(WORK/'initial-receipts.json',rows,True)

def expansion_plan():
 policy=origin_guard();guard();initial=load(WORK/'initial-receipts.json');plans={};ordinary_requests=[]
 for c in cases():
  row=initial[c['id']];r=row['residual'];base=row['initial']['selected'];arms={}
  if r['status'].startswith('ELIGIBLE'):
   context=ctx.Context(c,r,base)
   for arm,old in MAP.items():arms[arm]=ctx.acquire(context,old,policy)
   arms['same_context']={'selected':base,'new':[],'steps':[]}
   table=context.rows(base)
   ordinary_prompt='Choose up to two ADDITIONAL original function bodies to inspect for a genuine unresolved Python repair. You are a competent ordinary investigator, free to use all supplied native traces, names, lexical and dependency features, recreate a selector or choose any approach. No hidden method or special capability is reserved for another condition. You have the identical feature/trace evidence and same two-body expansion budget. Return only JSON {"selected":["id", "id"]}; choose distinct IDs from the unacquired feature table. No author source/tests or outcomes are available.\n'+json.dumps({'module_header':c['module_header'],'initial_selected':base,'initial_original_bodies':{f['id']:f['source'] for f in c['functions'] if f['id'] in base},'initial_attempt':row['call'],'residual':r,'candidate_features':table,'all_function_metadata':{k:{n:sorted(v) if isinstance(v,set) else v for n,v in m.items() if n!='span'} for k,m in context.meta.items()},'all_original_coverage_hits':{k:sorted(v) for k,v in context.hits.items()},'context_feature_algorithm':__import__('inspect').getsource(ctx.Context),'feature_descriptions':'residual_rate and residual_ochiai measure original coverage on remaining failed test IDs; resolved_rate measures repaired IDs; residual_specificity subtracts resolved rate. call_relation and shared_attrs measure syntactic relations to selected functions; not semantic proof. conventional compiled alternative weights 4*residual_ochiai+2*residual_rate+residual_specificity+residual_diag_overlap+0.6*call_relation+0.5*shared_rare_attrs+0.25*same_class+0.1*fixed_score. You can use it or improve it; the learned policy itself is not provided.'},ensure_ascii=False)
   ordinary_requests.append((c['id'],ordinary_prompt))
  plans[c['id']]={'residual':r,'arms':arms}
 dump(WORK/'compiled-plans-before-ordinary.json',plans,True)
 run_requests('ordinary-selection',ordinary_requests)
 raw=responses('ordinary-selection')
 for c in cases():
  plan=plans[c['id']]
  if not plan['arms']:continue
  base=initial[c['id']]['initial']['selected'];record=raw[c['id']];obj=record.get('response');selected=obj.get('selected') if isinstance(obj,dict) else None
  ids={f['id'] for f in c['functions']}-set(base)
  valid=record['status']=='RETURNED' and isinstance(selected,list) and 1<=len(selected)<=2 and len(set(selected))==len(selected) and set(selected)<=ids
  plan['arms']['ordinary']={'selected':base+(selected if valid else []),'new':selected if valid else [],'status':'VALID_CONTEXT_PLAN' if valid else 'INVALID_OR_UNKNOWN_SELECTION'}
 dump(WORK/'expansion-plans.json',plans,True)
 print('PLAN_DISAGREEMENT_BEFORE_REPAIR_OUTCOMES',json.dumps({k:{a:v['selected'] for a,v in p['arms'].items()} for k,p in plans.items()}),flush=True)
 requests=[];aliases={}
 for index,c in enumerate(cases()):
  p=plans[c['id']]
  if not p['arms']:continue
  shared={'proposal':initial[c['id']]['call'],'residual':initial[c['id']]['residual']}
  order=list(ARMS);order=order[index%len(order):]+order[:index%len(order)]
  for draw in (0,1):
   for arm in (order if draw==0 else list(reversed(order))):
    prompt=prompt_repair(c,p['arms'][arm]['selected'],shared);key=hashlib.sha256(prompt.encode()).hexdigest()+'-r'+str(draw)
    aliases[f'{c["id"]}/{arm}/{draw}']={'key':key,'selected':p['arms'][arm]['selected'],'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest()}
    if key not in {k for k,q in requests}:requests.append((key,prompt))
 dump(WORK/'expansion-aliases.json',aliases,True);run_requests('expansion',requests)

def two_sided(w,l):
 n=w+l
 if not n:return 1.0
 return min(1.0,2*sum(math.comb(n,i) for i in range(min(w,l)+1))/2**n)
def expanded_judge():
 guard();raw=responses('expansion');aliases=load(WORK/'expansion-aliases.json');initial=load(WORK/'initial-receipts.json');plans=load(WORK/'expansion-plans.json');out={};cache={}
 for c in cases():
  first=initial[c['id']]['initial'];p={}
  if first['qualified']:p={a:[first,first] for a in ARMS}
  elif not initial[c['id']]['residual']['status'].startswith('ELIGIBLE'):p={a:[{'qualified':False,'status':'UNKNOWN_TRIGGER'}]*2 for a in ARMS}
  else:
   for a in ARMS:
    p[a]=[]
    for draw in (0,1):
     alias=aliases[f'{c["id"]}/{a}/{draw}'];r=raw[alias['key']]
     key=(c['id'],alias['key'])
     if key not in cache:cache[key]=grade(c,r,alias['selected'],c['id']+'-'+alias['key'])
     result=dict(cache[key])
     if a=='ordinary' and plans[c['id']]['arms']['ordinary']['status']!='VALID_CONTEXT_PLAN' and not result['qualified']:result['status']='UNKNOWN_SELECTION'
     p[a].append(result)
     print('EXPANSION',c['id'],a,draw,cache[key]['status'],flush=True)
  out[c['id']]={'initial':first,'arms':p}
 counts={a:sum(r['arms'][a][0]['qualified'] for r in out.values()) for a in ARMS}
 both={a:sum(all(x['qualified'] for x in r['arms'][a]) for r in out.values()) for a in ARMS}
 def contrast(a,adverse=False):
  w=l=0
  for row in out.values():
   x=row['arms']['retained'][0];y=row['arms'][a][0];xx=bool(x['qualified']);yy=bool(y['qualified'])
   if adverse:
    if x['status'].startswith('UNKNOWN'):xx=False
    if y['status'].startswith('UNKNOWN'):yy=True
   w+=xx and not yy;l+=yy and not xx
  return {'retained_only':w,'comparator_only':l,'two_sided_exact_p':two_sided(w,l)}
 contrasts={a:{'raw':contrast(a),'adverse_unknown':contrast(a,True)} for a in ARMS if a!='retained'}
 effect=all(contrasts[a]['adverse_unknown']['retained_only']>contrasts[a]['adverse_unknown']['comparator_only'] and contrasts[a]['adverse_unknown']['two_sided_exact_p']<=.05 for a in ('conventional','ordinary'))
 summary={'case_ids':guard()['case_ids'],'counts_primary':counts,'counts_both_draws':both,'contrasts':contrasts,'finite_signal_candidate':effect,'population_superiority':'UNKNOWN','recursive_improvement':'NOT_TESTED','outcomes':out}
 dump(WORK/'summary.json',summary,True);print('PROGRAM_COUNTS',json.dumps({k:v for k,v in summary.items() if k!='outcomes'}),flush=True)

def replay():
 guard();s=load(WORK/'summary.json');replayed=[];causal=[]
 for c in cases():
  a=read_authority(c)
  with tempfile.TemporaryDirectory(prefix='program-replay-') as d:
   tree,a=original(c,d)
   original_result=runtime.native_test(tree,a['test_path'],a['source_path']);assert original_result['status']==a['native']['base']['status'] and original_result['tests']==a['native']['base']['tests'] and original_result.get('returncode')==1
   original_source=(tree/a['source_path']).read_bytes();author_source=(ROOT/'private'/c['id']/'author_source.py').read_bytes()
   (tree/a['source_path']).write_bytes(author_source);author=runtime.native_test(tree,a['test_path'],a['source_path']);assert native.repair_green(a['native']['base'],author)
   for p in (WORK/'candidates').glob(c['id']+'-*.py'):
    (tree/a['source_path']).write_bytes(p.read_bytes());r=runtime.native_test(tree,a['test_path'],a['source_path']);old=load(WORK/'native'/(p.stem+'.json'))
    assert r['status']==old['status'] and r.get('returncode')==old.get('returncode') and r['tests']==old['tests'],p.name
    replayed.append(p.name)
   row=s['outcomes'][c['id']]
   if all(x['qualified'] for x in row['arms']['retained']) and any(not row['arms'][x][0]['qualified'] for x in ('conventional','ordinary','ablated','same_context')):
    r=row['arms']['retained'][0];candidate=next(p for p in (WORK/'candidates').glob(c['id']+'-*.py') if sha(p)==r['candidate_sha256'])
    (tree/a['source_path']).write_bytes(author_source);whole_author=runtime.native_test(tree,None,a['source_path'],120)
    (tree/a['source_path']).write_bytes(candidate.read_bytes());whole_candidate=runtime.native_test(tree,None,a['source_path'],120)
    (tree/a['source_path']).write_bytes(original_source);withdraw=runtime.native_test(tree,a['test_path'],a['source_path'])
    (tree/a['source_path']).write_bytes(candidate.read_bytes());restore=runtime.native_test(tree,a['test_path'],a['source_path'])
    item={'id':c['id'],'whole_author':whole_author,'whole_candidate':whole_candidate,'withdraw':withdraw,'restore':restore,'whole_preserved':whole_author['status']=='EXECUTED' and whole_author.get('returncode')==0 and native.repair_green(whole_author,whole_candidate),'withdrawal_restored':withdraw['tests']==a['native']['base']['tests'] and restore['tests']==r['native']['tests']}
    causal.append(item)
 dump(WORK/'replay.json',{'candidate_replays':replayed,'source_original_author_replays':len(cases()),'qualified_causal_cases':causal},True)
 print('FRESH_NATIVE_REPLAY',len(replayed),len(cases()),'CAUSAL_FOLLOWUPS',len(causal),flush=True)

def bundle():
 files={str(p.relative_to(ROOT)):sha(p) for p in ROOT.rglob('*') if p.is_file() and '__pycache__' not in p.parts and not any(x in p.parts for x in ('sources',)) and p.name not in ('evidence.zip','MANIFEST.json','calibration.json')}
 dump(ROOT/'MANIFEST.json',files)
 with zipfile.ZipFile(ROOT/'evidence.zip','w',zipfile.ZIP_DEFLATED) as z:
  for n in files:z.write(ROOT/n,n)
  z.write(ROOT/'MANIFEST.json','MANIFEST.json')
 print('EVIDENCE_ARCHIVE',len(files),sha(ROOT/'evidence.zip'),flush=True)

if __name__=='__main__':{'calibrate':calibrate,'admit':admit,'initial':initial_plan,'initial_judge':initial_judge,'expand':expansion_plan,'judge':expanded_judge,'replay':replay,'bundle':bundle}[sys.argv[1]]()
