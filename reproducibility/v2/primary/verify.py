from pathlib import Path
import sys,hashlib,tempfile,pickle,collections
from unittest.mock import patch
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'src'))
from tad_vdf.config import ExperimentConfig
from tad_vdf.simulator import Simulator
from tad_vdf.calibration import CalibrationBundle
from tad_vdf.two_phase_runner import run_calibration,run_test
from tad_vdf.baseline_profiler import BaselineProfiler
from tad_vdf.detector import TADVDFDetector
def digest(x):return hashlib.sha256(x).hexdigest()
def check():
 c=ExperimentConfig.from_yaml(root/'configs/A1_delayed_proposal.yaml')
 c.n_rounds=300;c.warmup_rounds=30;c.attack.onset_round=90;c.attack.duration_rounds=150
 c.validators.n_validators=8
 def record(seed):
  c.seed=seed;s=Simulator(c);counts=collections.Counter();old=s._derive_leader
  def leader(key):
   v=old(key);counts[v]+=1;return v
  s._derive_leader=leader
  events=s.run()
  return digest(repr(events).encode()),counts
 x=record(5000);y=record(5001);assert x[0]!=y[0] and x[1]!=y[1] and sum(x[1].values())==300
 s=Simulator(c);s._current_view=2
 assert s._derive_seed(8)==digest(b'genesis-5001-round-8-view-2')[:16]
 print('PASS: event logs, leader counts and view 2',flush=True)
 with tempfile.TemporaryDirectory() as tmp:
  c.output_dir=tmp;folder=Path(tmp)/'calibration'
  run_calibration(c,[1000,1001],force_benign=True).save(folder)
  bundle=CalibrationBundle.load(folder)
  try:run_test(c,[1000],bundle)
  except ValueError:pass
  else:raise AssertionError('seed overlap')
  initial=digest(pickle.dumps(bundle))
  def reject(*args,**kwargs):raise AssertionError('Test phase attempted calibration')
  def alerts():
   data=(Path(tmp)/c.experiment_id/'seed_5000/alerts.csv').read_bytes()
   assert len(data.splitlines())>1
   return digest(data)
  with patch.object(BaselineProfiler,'snapshot',reject),patch.object(TADVDFDetector,'enter_calibration',reject),patch.object(TADVDFDetector,'finish_calibration',reject):
   a=run_test(c,[5000,5001],bundle);h=alerts()
   b=run_test(c,[5000],bundle);assert h==alerts()
   assert digest(pickle.dumps(bundle))==initial
   assert a[0].baseline_metrics==b[0].baseline_metrics
   print('PASS: frozen bundle, profile, seed overlap rejection, repeated baseline metrics and alerts',h,flush=True)
 c=ExperimentConfig.from_yaml(root/'configs/A12_partition_confound.yaml')
 c.n_rounds=6;c.attack.onset_round=2;c.attack.duration_rounds=2
 s=Simulator(c);s.run();assert [n for _,_,n in s.partition_trace]==[0,0,64,64,0,0]
 print('PASS: bounded A12')
if __name__=='__main__':check()
