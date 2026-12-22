"""Check archived evidence and aggregate saved results. No simulation, fitting or network."""
from pathlib import Path
from statistics import mean
import csv,hashlib,zipfile
root=Path(__file__).resolve().parent
def check(ok,label):
    if not ok: raise ValueError(label)
def rows(file):
    with (root/'results'/file).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
for manifest in ('primary/LOCK.sha256','RESULTS.sha256'):
    path=root/manifest
    entries=path.read_text().splitlines()
    check(len(entries)==(40 if manifest.startswith('primary') else 52),manifest)
    for line in entries:
        digest,name=line.split('  ',1)
        check(hashlib.sha256((path.parent/name).read_bytes()).hexdigest()==digest,name)
    print('PASS',manifest,len(entries))
cases={f'A{i}' for i in range(1,12)}|{f'B{i}' for i in range(4)}
primary=cases-{'A7','A10','B0','B1','B2','B3'}
keys={(c,str(s)) for c in cases for s in range(5000,5015)}
with zipfile.ZipFile(root/'results/primary/primary-inputs.zip') as z:
    expected={f'{c}/{s}/{f}' for c,s in keys for f in ('scores.csv','alerts.csv','exposure.json')}
    check(len(z.namelist())==675 and set(z.namelist())==expected and z.testzip() is None,'archive contents')
a=rows('primary/decision-audit.csv')
check(len(a)==225 and {(r['case'],r['seed']) for r in a}==keys,'primary keys')
def f1(r):
    tp=int(r['actor_TP'])
    return 2*tp/(2*tp+int(r['actor_FP'])+int(r['actor_FN']))
tad=mean(f1(r) for r in a if r['case'] in primary)
check(round(tad,4)==.8629 and sum(int(r['actor_FP']) for r in a if r['case'].startswith('B'))==0,'primary')
print(f'PASS 225 test runs, 675 archive members, nine-scenario TAD F1 {tad:.6f}')
for path,model,target,wrong,benign in [
    ('attribution/per-seed.csv','svm5',.8912,140,614),
    ('attribution/per-seed.csv','SVMpublished',.8266,37499,31),
    ('attribution/per-seed.csv','masked',.8766,0,31),
    ('attribution/zero-benign/TAD-vs-SVM5-per-seed.csv','svm5',.8896,0,59)]:
    data=[r for r in rows(path) if r['model']==model]
    attack=[r for r in data if r['case'] in primary]
    control=[r for r in data if r['case'].startswith('B')]
    check(len(attack)==135 and len(control)==60 and {(r['case'],r['seed']) for r in attack+control}=={(c,s) for c,s in keys if c not in ('A7','A10')},model)
    score=mean(float(r['actor_F1']) for r in attack)
    w=sum(float(r.get('in_window_wrong',r.get('wrong_in_attack'))) for r in attack)
    b=sum(float(r.get('flags',r.get('benign_validator_flags'))) for r in control)
    check((round(score,4),w,b)==(target,wrong,benign),model)
    print(f"PASS {model} {'K2' if 'zero-benign' in path else 'original selection'} F1 {score:.6f}, wrong {w:.0f}, benign {b:.0f}")
check(len(rows('sensitivity/simulation-seeds.csv'))==194,'supplementary count')
d=rows('disturbances/per-seed.csv')
check(len(d)==900,'disturbance count')
for lev,expected in enumerate([-4132,21861,10142]):
    pair=[r for r in d if int(r['level'])==lev and r['case'] in ('A2','A8')]
    delta=sum(float(r['wrong'])*(1 if r['model']=='mask' else -1) for r in pair if r['model'] in ('mask','S6'))
    check(delta==expected,'disturbance contrast')
    print(f'PASS exploratory stress level {lev}, masked minus unmasked wrong flags {delta:+.0f}')
