"""New immutable Docker runtime for the unchanged archived selector."""
import os, pathlib, subprocess, tempfile, time, xml.etree.ElementTree as ET, json, collections
ROOT=pathlib.Path(__file__).resolve().parent
IMAGE='mathgraph-frozen-program:20261129'
def native_test(tree,test_path,source_path,timeout=60):
    if os.environ.get('OPENAI_API_KEY'):raise RuntimeError('model credential forbidden in native grading stage')
    tree=pathlib.Path(tree).resolve()
    with tempfile.TemporaryDirectory(prefix='program-native-') as tmp:
        out=pathlib.Path(tmp);out.chmod(0o777)
        cmd=['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','1800m','--cpus','2','--user','65534:65534','--tmpfs','/tmp:rw,nosuid,nodev,size=256m','-v',str(tree)+':/work:ro','-v',str(out)+':/out:rw','-e','HOME=/tmp','-e','PYTHONDONTWRITEBYTECODE=1','-e','PYTEST_DISABLE_PLUGIN_AUTOLOAD=1','-e','PYTHONPATH=/harness:/work/src:/work','-e','NATIVE_SOURCE=/work/'+source_path,'-w','/work',IMAGE,'python','-m','pytest','-p','trace_plugin','-p','no:cacheprovider','-p','pytest_asyncio.plugin','-p','pytest_mock','-o','asyncio_default_fixture_loop_scope=function','-q','--tb=short','--junitxml=/out/junit.xml']+([test_path] if test_path else [])
        start=time.monotonic()
        try:p=subprocess.run(cmd,text=True,capture_output=True,timeout=timeout,env={k:v for k,v in os.environ.items() if k not in ('OPENAI_API_KEY','GITHUB_TOKEN')})
        except subprocess.TimeoutExpired:return {'status':'UNKNOWN_TIMEOUT','tests':{},'trace':{},'diagnostic':'','seconds':time.monotonic()-start}
        r={'status':'EXECUTED','returncode':p.returncode,'tests':{},'trace':{},'diagnostic':(p.stdout+'\n'+p.stderr)[-16000:],'seconds':time.monotonic()-start}
        try:
            for c in ET.parse(out/'junit.xml').getroot().iter('testcase'):
                k=c.attrib.get('classname','')+'::'+c.attrib.get('name','');assert k not in r['tests']
                r['tests'][k]=next((s for s in ('failure','error','skipped') if c.find(s) is not None),'pass')
            if (out/'trace.json').exists():r['trace']=json.loads((out/'trace.json').read_text())
        except (OSError,ValueError,AssertionError,ET.ParseError):r['status']='UNKNOWN_BAD_NATIVE_RECEIPT'
        return r

def environment():
    p=subprocess.run(['docker','build','-t',IMAGE,str(ROOT)],text=True,capture_output=True)
    (ROOT/'work').mkdir(exist_ok=True)
    (ROOT/'work/build.json').write_text(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))
    if p.returncode:raise RuntimeError('FIXED_IMAGE_BUILD_FAILED')
    packages=subprocess.check_output(['docker','run','--rm','--network','none',IMAGE,'python','-m','pip','freeze'],text=True).splitlines()
    required=(ROOT/'requirements.txt').read_text().splitlines()
    assert set(packages)==set(required),(sorted(set(packages)-set(required)),sorted(set(required)-set(packages)))
    ver=subprocess.check_output(['docker','run','--rm','--network','none',IMAGE,'python','--version'],text=True).strip();assert ver=='Python 3.12.14'
    image=subprocess.check_output(['docker','image','inspect',IMAGE,'--format','{{.Id}}'],text=True).strip()
    return {'python':ver,'packages':sorted(packages),'image':image,'network':'none','source':'read-only','user':'65534:65534'}
def counts(r):return dict(collections.Counter(r.get('tests',{}).values()))
