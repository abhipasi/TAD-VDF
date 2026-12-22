from pathlib import Path
import sys,time,hashlib,json,psutil,os,csv,tempfile
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'src'))
from tad_vdf import two_phase_runner as runner
from tad_vdf.simulator import Simulator
from tad_vdf.config import ExperimentConfig
from tad_vdf.events import EventType as E
from tad_vdf.calibration import CalibrationBundle
class Log(list):
    count=0
    skip={E.VOTE_SENT,E.VOTE_RECEIVED,E.PROOF_SENT,E.PROOF_RECEIVED,E.PROPOSAL_SENT,E.VDF_STARTED}
    def append(self,e):
        self.count+=1
        if e.event_type not in self.skip:super().append(e)
    def __len__(self):return self.count
class Compact(Simulator):
    def __init__(self,cfg):
        super().__init__(cfg);self.event_log=Log()
def check():
    with tempfile.TemporaryDirectory() as tmp:
        c=ExperimentConfig.from_yaml(root/'configs/A1_delayed_proposal.yaml')
        c.n_rounds=100;c.validators.n_validators=8;c.attack.onset_round=15;c.attack.duration_rounds=65
        runs=[]
        for cls in [Simulator,Compact]:
            runner.Simulator=cls;c.output_dir=str(Path(tmp)/cls.__name__)
            b=runner.run_calibration(c,[8000],force_benign=True)
            r=runner.run_test(c,[9000],b)[0]
            runs.append((r.n_events,r.tad_vdf_metrics,r.baseline_metrics,b.tad_vdf_baseline_profile,b.tad_vdf_thresholds,{p.name:p.read_bytes() for p in Path(c.output_dir).rglob('*.csv')}))
        assert runs[0]==runs[1] and len(runs[0][-1])==3
        print('Compact path matched original: profile, thresholds, all metrics, features, scores and alerts',flush=True)
def main(name):
    runner.Simulator=Compact
    out=root/'full_pilot'/name;out.mkdir(parents=True,exist_ok=False)
    c=ExperimentConfig.from_yaml(root/'configs'/name);c.output_dir=str(out);assert c.n_rounds==3000
    proc=psutil.Process();start=time.perf_counter()
    def record(stage,**extra):
        d=dict(stage=stage,elapsed_s=time.perf_counter()-start,peak_working_set_MiB=(proc.memory_info().peak_wset/1048576 if os.name=='nt' else __import__('resource').getrusage(0).ru_maxrss/1024),**extra)
        print(d,flush=True)
        with (out/'monitor.jsonl').open('a') as f:print(json.dumps(d),file=f)
    record('start')
    folder=out/'bundle'
    runner.run_calibration(c,[8200,8201],force_benign=True).save(folder)
    record('calibrated')
    for seed in [9200,9201]:
        b=CalibrationBundle.load(folder)
        r=runner.run_test(c,[seed],b)[0]
        m=r.tad_vdf_metrics
        record('test',seed=seed,events=r.n_events,recall=m.recall,f1=m.f1,far_alert=m.far_alert,comparators=len(r.baseline_metrics))
if __name__=='__main__':
    if sys.argv[1]=='check':check()
    else:main(sys.argv[1])
