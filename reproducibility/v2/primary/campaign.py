"""Run only after public registration. One configuration per process. No AWS API calls."""
import sys,hashlib,subprocess,os,time,json,shutil
from pathlib import Path
base=Path(__file__).resolve().parent
def verify():
 for line in (base/'LOCK.sha256').read_text().splitlines():
  expected,name=line.split('  ',1)
  if hashlib.sha256((base/name).read_bytes()).hexdigest()!=expected:raise ValueError('Changed: '+name)
def run(name):
 from full_pilot import Compact,runner,ExperimentConfig,CalibrationBundle
 import psutil
 runner.Simulator=Compact
 c=ExperimentConfig.from_yaml(base/'configs'/name)
 folder=base/'primary'/c.experiment_id
 folder.mkdir(parents=True,exist_ok=False)
 c.output_dir=str(folder.parent)
 t=time.perf_counter()
 def log(label):
  peak=psutil.Process().memory_info().peak_wset/1048576 if os.name=='nt' else __import__('resource').getrusage(0).ru_maxrss/1024
  with (folder/'progress.jsonl').open('a') as f:print(json.dumps(dict(stage=label,seconds=time.perf_counter()-t,peak_MiB=peak)),file=f)
 log('start')
 bundle=folder/'bundle'
 runner.run_calibration(c,list(range(1000,1010)),force_benign=True).save(bundle)
 def hashes():return {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in bundle.iterdir()}
 saved=hashes();(folder/'bundle_hashes.json').write_text(json.dumps(saved));log('calibration')
 for seed in range(5000,5015):
  if hashes()!=saved:raise ValueError('Calibration changed')
  result=runner.run_test(c,[seed],CalibrationBundle.load(bundle))[0]
  if len(result.baseline_metrics)!=10 or hashes()!=saved:raise ValueError('Invalid result')
  log(seed)
 (folder/'COMPLETE').write_text('10 benign calibration + 15 test seeds')
if __name__=='__main__':
 verify()
 configs=sorted(p.name for p in (base/'configs').glob('*.yaml') if not p.name.startswith(('_','A12_')))
 assert len(configs)==15
 if sys.argv[1:]==['check']:
  print('Verified 15 primary configurations. No runs launched.')
 elif len(sys.argv)==3 and sys.argv[1]=='launch' and sys.argv[2].startswith('https://'):
  record=base/'primary'/'registration.txt'
  record.parent.mkdir(exist_ok=True)
  if record.exists() and record.read_text()!=sys.argv[2]:raise ValueError('Registration differs')
  record.write_text(sys.argv[2])
  for name in configs:
   p=record.parent/name[:-5]
   if (p/'COMPLETE').exists():continue
   if p.exists():raise RuntimeError('Preserve and examine incomplete results before retrying '+name)
   subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).resolve()),'worker',name],check=True)
 elif len(sys.argv)==3 and sys.argv[1]=='worker' and sys.argv[2] in configs and (base/'primary/registration.txt').exists():
  run(sys.argv[2])
 else:raise SystemExit('Use check, or launch followed by the actual public registration URL.')
