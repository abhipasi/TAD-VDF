from campaign import verify,base
from full_pilot import Compact,runner,ExperimentConfig,CalibrationBundle
import pickle,json
verify()
runner.Simulator=Compact
if len(list((base/'primary').glob('*/COMPLETE')))!=15:raise SystemExit('Complete all primary runs first')
out=base/'sensitivity'
out.mkdir(exist_ok=False)
for name in ['A1_delayed_proposal','B0_normal']:
 c=ExperimentConfig.from_yaml(base/'configs'/(name+'.yaml'))
 c.output_dir=str(out)
 p=base/'primary'/name
 for seed in [5000,5001]:
  b=CalibrationBundle.load(p/'bundle')
  b.tad_vdf_baseline_profile=pickle.loads((p/'alternate_1008.pkl').read_bytes())
  current=runner.run_test(c,[seed],b)[0].tad_vdf_metrics.as_dict()
  original=json.loads((p/f'seed_{seed}'/'summary.json').read_text())['tad_vdf']
  print(name,seed,{k:(original[k],current[k]) for k in ('f1','recall','far_alert','fpr')})
