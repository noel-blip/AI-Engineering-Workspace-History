import csv, hashlib, io, json, os, pathlib, re, subprocess, time

BASE = pathlib.Path(r'C:\Users\91939\WORKSPACE_JOURNEY_RECONSTRUCTION')
AUDIT = BASE / 'MATERIALIZATION_AUDIT_V1'
OUT = BASE / 'LOCAL_GIT_RECONSTRUCTION'
REPO = OUT / 'AI-Engineering-Workspace-History'
report = json.loads((AUDIT / 'GIT_READINESS_REPORT.json').read_text(encoding='utf-8-sig'))
plan = report['commit_plan']
assert len(plan) == 49 and len(report['epochs']) == 4
assert not OUT.exists(), 'Refusing to overwrite an existing reconstruction'
OUT.mkdir()
env = os.environ.copy()
env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0')
def git(*args, data=None):
    p = subprocess.run(['git', '-C', str(REPO), *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if p.returncode: raise RuntimeError((args, p.returncode, p.stderr.decode(errors='replace')))
    return p.stdout
def sha(b): return hashlib.sha256(b).hexdigest()
def dump(obj): return (json.dumps(obj, indent=2, ensure_ascii=False)+'\n').encode()
def source(f):
    p = pathlib.Path(f['materialized_path']).resolve()
    assert p.is_relative_to(AUDIT.resolve()) and not p.is_symlink()
    b = p.read_bytes()
    assert len(b) == f['size_bytes'] and sha(b).lower() == f['sha256'].lower(), str(p)
    return b

# Validate every approved source before creating any historical commit.
for s in plan:
    assert s['eligible'] == 'YES' and len(s['files']) == s['file_count']
    paths = [f['git_path'] for f in s['files']]
    assert len(paths) == len(set(paths)) == len(set(p.lower() for p in paths))
    assert all(not p.startswith('/') and '..' not in pathlib.PurePosixPath(p).parts and '.git' not in p.lower().split('/') for p in paths)
    assert sum(len(source(f)) for f in s['files']) == s['byte_count']
print('Pre-import SHA-256 validation passed for all 49 approved projections.', flush=True)
subprocess.run(['git', 'init', '--initial-branch=reconstruction-meta', str(REPO)], check=True, env=env, stdout=subprocess.PIPE)
git('config', 'core.autocrlf', 'false')
git('config', 'core.longpaths', 'true')
git('config', 'user.name', 'Workspace Historical Reconstruction')
git('config', 'user.email', 'reconstruction@localhost')
stamp = int(time.time())
identity = f'Workspace Historical Reconstruction <reconstruction@localhost> {stamp} +0000'
def data_block(buf, b): buf.write(f'data {len(b)}\n'.encode()+b+b'\n')
def commit(buf, ref, mark, message, files, parent=None):
    buf.write(f'commit {ref}\nmark :{mark}\ncommitter {identity}\n'.encode())
    data_block(buf, message.encode())
    if parent: buf.write(f'from {parent}\n'.encode())
    buf.write(b'deleteall\n')
    for path, b in files:
        buf.write(('M 100644 inline '+json.dumps(path)+'\n').encode())
        data_block(buf,b)
    buf.write(b'\n')
buf = io.BytesIO()
marks = {}
for n,s in enumerate(plan,1):
    parent = s['proposed_parent_state_id']
    assert not parent or parent in marks
    commit(buf, 'refs/heads/'+s['epoch'], n,
           f"Reconstructed accepted snapshot: {s['version']} [{s['state_id']}]\n\nImported at reconstruction time. Parent edges represent approved snapshot chronology, not original Git/source ancestry. See reconstruction-meta.\n",
           [(f['git_path'],source(f)) for f in s['files']], ':'+str(marks[parent]) if parent else None)
    marks[s['state_id']] = n
buf.write(b'done\n')
git('fast-import','--quiet','--done','--export-marks='+str(OUT/'marks.txt'),data=buf.getvalue())
mark_oids = dict(line.split() for line in (OUT/'marks.txt').read_text().splitlines())
mapping=[]
for s in plan:
    oid=mark_oids[':'+str(marks[s['state_id']])]
    tag = 'accepted/v'+s['version'] if re.fullmatch(r'\d+\.\d+\.\d+',s['version']) else ('accepted/V7-schema-guarded-baseline' if s['state_id']=='S068' else 'accepted/'+s['version'].replace(' ','-') if s['state_id'].startswith('M_') else None)
    if tag:
        git('tag','-a',tag,oid,'-m',f"Proven named accepted state: {s['version']} ({s['state_id']}).\nReconstruction tag, not an original historical tag.\nAcceptance evidence: {s['acceptance_basis']}")
    mapping.append({**{k:v for k,v in s.items() if k!='files'},'commit':oid,'tree':git('rev-parse',oid+'^{tree}').decode().strip(),'annotated_tag':tag,'files':s['files']})

# Compare each complete Git path set and every stored blob with fresh source bytes.
batch=subprocess.Popen(['git','-C',str(REPO),'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
checks=[]
for s in mapping:
    entries={}
    for row in git('ls-tree','-rz','--full-tree',s['commit']).split(b'\0'):
        if not row: continue
        head,path=row.split(b'\t',1); mode,kind,oid=head.decode().split()
        assert mode=='100644' and kind=='blob'
        entries[path.decode()]=oid
    assert set(entries)=={f['git_path'] for f in s['files']}
    for f in s['files']:
        batch.stdin.write((entries[f['git_path']]+'\n').encode()); batch.stdin.flush()
        hdr=batch.stdout.readline().split(); assert hdr[1]==b'blob'
        b=batch.stdout.read(int(hdr[2])); assert batch.stdout.read(1)==b'\n'
        assert b==source(f)
    parents=git('show','-s','--format=%P',s['commit']).decode().split()
    expected=[next(x['commit'] for x in mapping if x['state_id']==s['proposed_parent_state_id'])] if s['proposed_parent_state_id'] else []
    assert parents==expected
    if s['annotated_tag']:
        assert git('cat-file','-t','refs/tags/'+s['annotated_tag']).strip()==b'tag'
        assert git('rev-parse',s['annotated_tag']+'^{commit}').decode().strip()==s['commit']
    checks.append({'state_id':s['state_id'],'commit':s['commit'],'tree':s['tree'],'files':len(entries),'result':'PASS','comparison':'Exact path set and every blob byte versus rehashed approved materialized source'})
batch.stdin.close(); assert batch.wait()==0
r8=next(s for s in mapping if s['state_id']=='M_R8')
r8root=pathlib.Path(r8['source_root'])
manifest=json.loads((r8root/'RELEASE_MANIFEST.json').read_bytes())
assert len(manifest['files'])==191
for f in manifest['files']:
    b=(r8root/f['path']).read_bytes()
    assert sha(b)==f['sha256'].lower() and len(b)==f['size_bytes']
extra=sorted({f['git_path'] for f in r8['files']}-{f['path'] for f in manifest['files']})
r8check={'state':'M_R8','manifest_entries_verified':191,'approved_projection_files':192,'extra_paths_relative_to_manifest':extra,'manifest_bytes_sha256':sha((r8root/'RELEASE_MANIFEST.json').read_bytes()),'result':'PASS','audit_count_discrepancy':'UNRESOLVED: retain original 192-count audit claim separately from 191 managed manifest entries; no normalization or retrospective correction.'}
fsck=git('fsck','--full').decode()
assert int(git('rev-list','--all','--count'))==49
assert len(git('rev-list','--all','--max-parents=0').splitlines())==4
print('49 complete Git trees, parent mapping, annotated tags and R8 191 manifest entries verified.',flush=True)
meta=OUT/'metadata'; meta.mkdir()
for name in ['GIT_READINESS_REPORT.json','GIT_READINESS_REPORT.md','MATERIALIZED_STATES.csv','SOURCE_PROVENANCE.csv','PARENT_RELATIONSHIPS.csv','UNRESOLVED_OR_DEFERRED.csv','MATERIALIZATION_AUDIT.md','MACHINE_SUMMARY.json','TREE_FINGERPRINTS.json']:
    (meta/name).write_bytes((AUDIT/name).read_bytes())
journey=pathlib.Path(r'C:\Users\91939\.codex\.chatgpt-projects\g-p-6a54111f8b3c8191b62e0051da352e50\artifacts\WORKSPACE_DECISION_TIMELINE_PRELIMINARY')
for p in journey.iterdir():
    if p.is_file():
        target=meta/'journey'/p.name; target.parent.mkdir(exist_ok=True); target.write_bytes(p.read_bytes())
(meta/'COMMIT_SOURCE_MAP.json').write_bytes(dump(mapping))
(meta/'TREE_VERIFICATION_REPORT.json').write_bytes(dump(checks))
(meta/'R8_VERIFICATION_REPORT.json').write_bytes(dump(r8check))
(meta/'GIT_FSCK_REPORT.txt').write_text('git fsck --full: PASS, exit 0, historical objects and tags\n'+fsck)
unresolved={'excluded_states':report['excluded_states'],'blockers':report['blockers'],'limitations':report['limitations'],'r8_count_discrepancy':r8check['audit_count_discrepancy'],'boundaries':['Pre-v1.5.3 exact history unavailable.','v4/v5 complete overlay bases unavailable: no synthesized commits or parentage.','v6 to V7 is an evidence-derived rebuild boundary, with no Git parent edge.','Late Gate4 to R5 is a separate root; M_PRE_R5 acceptance unconfirmed.','R1-R4 and R6 are not inserted as accepted snapshots.','S044 duplicate retained only in archive; S042 installed then rejected, excluded.','Original authors, dates, executable modes and original Git ancestry are not reconstructed; regular files use 100644.','Empty directories and excluded runtime/cache/wrapper material remain in the existing archive.']}
(meta/'UNRESOLVED_HISTORY.json').write_bytes(dump(unresolved))
(meta/'RELATIONSHIP_SEMANTICS.md').write_text('''# Relationship semantics

Git parents encode only the readiness report chronological import sequence. They do not assert original source ancestry.

- Source ancestry: retain evidence and limitations in PARENT_RELATIONSHIPS.csv; never infer from chronology, rollback or package name.
- Rollback ancestry: preserve separately typed relationships and original evidence locators in PARENT_RELATIONSHIPS.csv and SOURCE_PROVENANCE.csv.
- Package identity: retain original source identities, hashes, wrappers and managed release identity in SOURCE_PROVENANCE.csv and COMMIT_SOURCE_MAP.json. Package identity does not establish acceptance or parentage.
- Semantic ancestry: v6 informed V7 requirements/problem evidence; V7 rebuilt its production control plane. This is a rebuild boundary, not source inheritance.

The preliminary journey is preserved verbatim as an interpretation artifact. Later readiness decisions govern eligibility and supersede earlier inferences. All audit inputs remain unchanged. R8 has 191 manifest entries; the approved Git projection has 192 files. The original audit discrepancy remains unresolved even though the projection includes RELEASE_MANIFEST.json beyond its entries.
''',encoding='utf-8')
summary={'status':'PASS','repo_path':str(REPO),'historical_commits':49,'metadata_commits':1,'total_commits':50,'independent_historical_roots':4,'metadata_orphan_roots':1,'tags':[s['annotated_tag'] for s in mapping if s['annotated_tag']],'tree_verification':'49/49 PASS; exact approved path sets and bytes','r8_verification':r8check,'fsck':'PASS historical graph; final full-repository check saved outside this commit','originals_modified':False,'pushed':False,'safe_for_next_private_github_step':'YES for local reconstruction integrity and review; deliberately incomplete history, no upload performed'}
(meta/'LOCAL_GIT_RECONSTRUCTION_REPORT.json').write_bytes(dump(summary))
(meta/'build_local_git.py').write_bytes(pathlib.Path(__file__).read_bytes())
buf=io.BytesIO()
commit(buf,'refs/heads/reconstruction-meta',1000,'Reconstruction provenance, journey, source mapping and verification reports\n',[(p.relative_to(meta).as_posix(),p.read_bytes()) for p in sorted(meta.rglob('*')) if p.is_file()])
buf.write(b'done\n'); git('fast-import','--quiet','--done',data=buf.getvalue())
git('reset','--hard','reconstruction-meta')
final_fsck=git('fsck','--full').decode()
assert int(git('rev-list','--all','--count'))==50
assert len(git('rev-list','--all','--max-parents=0').splitlines())==5
assert not git('status','--porcelain') and not git('remote')
for p in meta.rglob('*'):
    if p.is_file(): assert git('show','reconstruction-meta:'+p.relative_to(meta).as_posix())==p.read_bytes()
summary['fsck']='PASS git fsck --full after metadata commit, exit 0'
summary['metadata_commit']=git('rev-parse','reconstruction-meta').decode().strip()
summary['clean_worktree']=True
(OUT/'LOCAL_GIT_RECONSTRUCTION_REPORT.json').write_bytes(dump(summary))
(OUT/'FINAL_GIT_FSCK.txt').write_text('PASS exit 0\n'+final_fsck)
print(json.dumps(summary,indent=2),flush=True)
