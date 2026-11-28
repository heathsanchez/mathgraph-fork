"""Arm-independent new-source acquisition. No model calls or selector fitting."""
from pathlib import Path, PurePosixPath
import hashlib, io, json, re, shutil, subprocess, sys, tarfile, tempfile, time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'engine'))
import native, admit_legacy as legacy
import runtime


def run(command, *, timeout=90):
    completed = subprocess.run(command, capture_output=True, timeout=timeout)
    if completed.returncode:
        raise RuntimeError('SOURCE_COMMAND_FAILED: ' + command[1])
    return completed.stdout


def blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def check_freeze():
    for name, want in native.load(ROOT/'freeze.json').items():
        if native.digest(ROOT/name) != want:
            raise ValueError('FREEZE_MISMATCH: ' + name)


def checkout(repo, commit, directory):
    assert re.fullmatch(r'[0-9a-f]{40}', commit)
    git = ROOT/'sources'/(repo.replace('/', '_')+'.git')
    if not git.exists():
        run(['git', 'init', '--bare', '--quiet', str(git)])
    exists = subprocess.run(['git', '--git-dir='+str(git), 'cat-file', '-e', commit+'^{commit}'], capture_output=True)
    if exists.returncode:
        run(['git', '--git-dir='+str(git), 'fetch', '--quiet', '--no-tags', '--depth=1',
             'https://github.com/'+repo+'.git', commit])
    data = run(['git', '--git-dir='+str(git), 'archive', '--format=tar', commit])
    assert len(data) <= 65*1024*1024
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        assert sum(m.size for m in archive.getmembers()) <= 240*1024*1024
        archive.extractall(directory, filter='data')
    return git, hashlib.sha256(data).hexdigest()


def prepare(repo, record, environment, ident, native_remaining, on_native_start):
    commit = record['commit']; head = commit['sha']
    if not commit.get('parents'):
        return None, 'INELIGIBLE_NO_PARENT', False
    parent = commit['parents'][0]['sha']
    pair = legacy.layout(commit.get('files', []))
    if pair is None:
        return None, 'INELIGIBLE_LAYOUT', False
    source, test = pair; sp, tp = source['filename'], test['filename']
    for name in (sp, tp):
        assert not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts
    with tempfile.TemporaryDirectory(prefix='p7-admission-') as temp:
        work = Path(temp); base=work/'base'; fixed=work/'author'
        base.mkdir();fixed.mkdir()
        git, base_tar = checkout(repo, parent, base)
        _, head_tar = checkout(repo, head, fixed)
        for p in (base/sp, base/tp, fixed/sp, fixed/tp):
            if not p.is_file() or p.is_symlink():
                return None, 'INELIGIBLE_EXACT_FILES', False
        old = (base/sp).read_text(); new = (fixed/sp).read_text()
        before_functions=native.inventory(old);after_functions=native.inventory(new)
        before_names={f['name']:f for f in before_functions};after_names={f['name']:f for f in after_functions}
        if len(before_names)!=len(before_functions) or len(after_names)!=len(after_functions):
            return None,'INELIGIBLE_AMBIGUOUS_FUNCTION_NAMES',False
        edits=[{'id':f['id'],'replacement':after_names[f['name']]['source']}
               for f in before_functions if f['name'] in after_names and f['source']!=after_names[f['name']]['source']]
        if not 1<=len(edits)<=2:
            return None,'INELIGIBLE_ONE_OR_TWO_FUNCTIONS',False
        locations=[e['id'] for e in edits]
        try:reconstructed=native.patch_source(old,edits,locations)
        except (ValueError,TypeError,KeyError,SyntaxError):
            return None,'INELIGIBLE_AUTHOR_EDIT_GUARD',False
        if reconstructed!=new:
            return None,'INELIGIBLE_OTHER_SOURCE_CHANGES',False
        location=locations[0] if len(locations)==1 else None
        functions = [f for f in native.inventory(old) if len(f['source']) <= 6500]
        if not set(locations)<={f['id'] for f in functions} or len(functions) < 3:
            return None, 'INELIGIBLE_BOUNDED_FUNCTIONS', False
        if native_remaining <= 0:
            return None, 'NOT_RUN_NATIVE_CAP_REACHED', False
        assert blob((fixed/sp).read_bytes()) == source['sha']
        assert blob((fixed/tp).read_bytes()) == test['sha']
        base_blob = blob((base/sp).read_bytes()); original_test_blob=blob((base/tp).read_bytes())
        for tree, path, expected in ((base, sp, base_blob), (base,tp,original_test_blob),
                                     (fixed,sp,source['sha']), (fixed,tp,test['sha'])):
            sha = parent if tree == base else head
            git_blob = run(['git', '--git-dir='+str(git), 'rev-parse', sha+':'+path]).decode().strip()
            assert git_blob == expected
            assert subprocess.check_output(['git','hash-object','--stdin'], input=(tree/path).read_bytes()).decode().strip() == expected
        (base/tp).write_bytes((fixed/tp).read_bytes())
        # Hold every file except the exact author source edit fixed. Documentation
        # or other head-tree differences must not help the author control pass.
        isolated_author=work/'isolated-author'
        shutil.copytree(base,isolated_author)
        (isolated_author/sp).write_bytes((fixed/sp).read_bytes())
        assert native.digest(isolated_author/tp)==native.digest(base/tp)
        on_native_start()
        red = runtime.native_test(base, tp, sp)
        green = runtime.native_test(isolated_author, tp, sp)
        proof = {'base': red, 'author': green}
        qualified = native.admit_red_green(red, green)
        spectrum = bool(red['trace']) and any(x.get('lines') for x in red['trace'].values())
        if not qualified or not spectrum:
            failed=ROOT/'rejected'/(repo.replace('/','_')+'_'+str(record['number']))
            failed.mkdir()
            native.dump(failed/'native.json', proof)
            native.dump(failed/'source.json', {'repo':repo,'pr':record['number'],'parent':parent,'head':head,
                                              'source_path':sp,'test_path':tp,'source_blob':base_blob,
                                              'test_blob':test['sha'],'author_blob':source['sha']})
            # Preserve the exact failed admission source/oracle, not a substituted fixture.
            with tarfile.open(failed/'base.tar.gz','w:gz') as archive:archive.add(base,arcname='base')
            (failed/'author_source.py').write_text(new)
            return {'native_counts':{k:runtime.counts(v) for k,v in proof.items()},
                    'native_status':{k:v['status'] for k,v in proof.items()}}, 'UNKNOWN_NATIVE_AUTHORITY' if not qualified else 'UNKNOWN_SOURCE_SPECTRUM', True
        private=ROOT/'private'/ident;private.mkdir()
        with tarfile.open(private/'base.tar.gz','w:gz') as archive:archive.add(base,arcname='base')
        (private/'author_source.py').write_text(new)
        authority={'id':ident,'repo':repo,'pr':record['number'],'parent':parent,'merge':head,
                   'source_path':sp,'test_path':tp,'base_blob':base_blob,'head_blob':source['sha'],
                   'original_test_blob':original_test_blob,'author_test_blob':test['sha'],
                   'base_git_archive_sha256':base_tar,'head_git_archive_sha256':head_tar,
                   'overlay_archive_sha256':native.digest(private/'base.tar.gz'),
                   'source_sha256':native.digest(base/sp),'test_sha256':native.digest(base/tp),
                   'author_source_sha256':native.digest(private/'author_source.py'),
                   'location':location,'locations':locations,'environment':environment,'native':proof}
        native.dump(private/'authority.json',authority)
        packet={'id':ident,'source_path':sp,'test_path':tp,'diagnostic':red['diagnostic'],
                'tests':red['tests'],'trace':red['trace'],'test_excerpt':'[All maintainer test bodies withheld in P7-B. Use only the supplied original-source observations and native failure diagnostics.]',
                'functions':functions,'module_header':'\n'.join(old.splitlines()[:min(70,min(f['start'] for f in functions)-1)])[:5000],
                'source_sha256':authority['source_sha256'],'test_sha256':authority['test_sha256']}
        native.dump(ROOT/'public'/(ident+'.json'),packet)
        summary={'id':ident,'repo':repo,'pr':record['number'],'parent':parent,'merge':head,
                 'source_path':sp,'test_path':tp,'base_counts':runtime.counts(red),'author_counts':runtime.counts(green),
                 'public_sha256':native.digest(ROOT/'public'/(ident+'.json')),
                 'authority_sha256':native.digest(private/'authority.json')}
        return summary,'ADMITTED',True


def main():
    if (ROOT/'receipts/admission.json').exists():
        raise RuntimeError('ACQUISITION_ALREADY_STARTED: preserve this record; no implicit restart or resampling')
    check_freeze(); protocol=native.load(ROOT/'PROTOCOL.json');env=runtime.environment()
    exposed={(r['repo'].lower(),r['pr']) for r in native.load(ROOT/'prior_exposure_refs.json')}
    attempts=[];selected=[];started=time.monotonic()
    def save():
        native.dump(ROOT/'receipts/admission.json',{'status':'ADMITTED' if len(selected)>=8 else 'ACQUIRING',
                    'protocol_sha256':native.digest(ROOT/'PROTOCOL.json'),'environment':env,
                    'selected':selected,'attempts':attempts,'seconds':round(time.monotonic()-started,3)})
    save()
    for repo in protocol['repository_pool']:
        if len(selected)>=12:break
        data=native.load(ROOT/'metadata'/(repo.replace('/','_')+'.json'))
        native_used=0
        if not data['candidates']:
            attempts.append({'repo':repo,'status':'NO_SEARCH_CANDIDATES'});save();continue
        for record in data['candidates']:
            trial={'repo':repo,'pr':record['number']}
            if (repo.lower(),record['number']) in exposed:
                trial['status']='INELIGIBLE_PRIOR_EXPOSURE';attempts.append(trial);save();continue
            if record.get('status')!='METADATA':
                trial['status']=record.get('status','UNKNOWN_METADATA');attempts.append(trial);save();continue
            if not legacy.eligible_title(record['title']):
                trial['status']='INELIGIBLE_TITLE';attempts.append(trial);save();continue
            if native_used >= 3:
                trial['status']='NOT_RUN_NATIVE_CAP_REACHED';attempts.append(trial);save();continue
            def on_native_start():
                nonlocal native_used
                native_used += 1
                trial.update({'native_started':True,'native_attempt_number':native_used})
            try:
                value,status,used=prepare(repo,record,env,'case-'+str(len(selected)+1).zfill(3),3-native_used,on_native_start)
                trial.update({'status':status,'native_attempt_number':native_used})
                if value is not None:trial['result']=value
                if status=='ADMITTED':selected.append(value)
            except Exception as exc:
                trial.update({'status':'UNKNOWN_ACQUISITION','error_type':type(exc).__name__,'detail':str(exc)[:180]})
            attempts.append(trial);save()
            print(json.dumps({'repo':repo,'pr':record['number'],'status':trial['status'],'selected':len(selected)}),flush=True)
            if trial['status']=='ADMITTED':break
    result=native.load(ROOT/'receipts/admission.json')
    result['status']='ADMITTED' if len(selected)>=8 else 'UNKNOWN_INSUFFICIENT_NATIVE_COHORT'
    result['repository_order_exhausted']=len(selected)<12
    native.dump(ROOT/'receipts/admission.json',result)
    print(json.dumps({'status':result['status'],'selected':len(selected),'attempts':len(attempts)}),flush=True)

if __name__=='__main__':main()
