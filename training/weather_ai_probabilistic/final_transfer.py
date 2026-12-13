"""Kaggle-only frozen transfer evaluation. No fit or selection stages exist."""
from pathlib import Path
import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
import time

import numpy as np

from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_l8_transfer as t


class Data:
    def __init__(self,root):self.root=Path(root)
    def load(self,role):
        if role not in t.ROLES:raise ValueError('Transfer evaluation roles only')
        folder=self.root/'inputs'/role
        return tuple(np.load(folder/name,allow_pickle=False) for name in ['origin_hour.npy','point.npy','reference.npy'])


def software_tests(root):return subprocess.run([sys.executable,'-m','pytest','-q','tests/test_surface_l8_transfer.py'],cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)


def worker(root,run_id,stage,checkpoint=None):
    from pipelines.weather import surface_artifacts as transport
    root=Path(root).resolve();s.require_kaggle(root);s.a.verify_files(root);cfg=s.read(root/'config.json')
    if not run_id.startswith(t.ID+'_') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):raise ValueError('Run identity')
    if stage not in ['preflight','evaluate','seal','package','checkpoint','restore']:raise ValueError('No training,selection or retuning in frozen transfer')
    out=root/'runs'/run_id
    if stage=='restore':return transport.restore_checkpoint(checkpoint,out,input_manifest=root/'input_manifest.json',config=root/'config.json')
    out.mkdir(parents=True,exist_ok=True)
    if stage=='checkpoint':return transport.checkpoint(out,checkpoint,input_manifest=root/'input_manifest.json',config=root/'config.json')
    if stage=='package':
        s.a.verify_files(out,'experiment_manifest.json')
        from training.weather_ai_surface.ai_mos_oof import archive_tree
        return archive_tree(out,root.parent/'weather_ai_surface_l8_transfer_results.zip')
    if (out/'experiment_manifest.json').exists():s.a.verify_files(out,'experiment_manifest.json');print('Completed sealed result verified; use package');return
    if s.a.check_commit(out,stage):return
    previous={'evaluate':'preflight','seal':'evaluate'}
    if stage in previous and not s.a.check_commit(out,previous[stage]):raise ValueError('Missing preceding commit')
    started=time.perf_counter()
    try:
        s.budget(root)
        if stage=='preflight':
            import psutil
            resources=dict(ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(root).free,required_ram=8*1024**3,required_disk=5*1024**3,actual_peak=None)
            print(json.dumps(resources),flush=True);s.write(out/'resources.json',resources)
            if resources['ram']<resources['required_ram'] or resources['free_disk']<resources['required_disk']:raise s.a.e.Pause('Insufficient resources; no scope reduction')
            tests=software_tests(root);(out/'test_log.txt').write_text(tests.stdout,encoding='utf-8');print(tests.stdout,flush=True)
            if tests.returncode:raise RuntimeError('Transfer fixture tests failed')
            # Hard-link immutable input arrays where possible; these stages never write them.
            for name in ['inputs','predictions','models']:
                shutil.copytree(root/name,out/name,dirs_exist_ok=True,copy_function=_link_or_copy)
            for name in ['config.json','binding.json','selection_lock.json','forward_receipt.json','forward_contract_checks.csv','PROTOCOL.md','input_manifest.json']:
                shutil.copy2(root/name,out/name)
            if (root/'local_environment.json').exists():shutil.copy2(root/'local_environment.json',out/'local_forward_environment.json')
            for name in t.SOURCE+['requirements.txt']:
                dest=out/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
            s.write(out/'preflight.json',dict(run_id=run_id,input_sha256=s.sha(root/'input_manifest.json'),config_sha256=s.sha(root/'config.json')))
            s.write(out/'environment.json',dict(python=sys.version,platform=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','matplotlib']},execution='Kaggle evaluation only,cached forward,no fitting'))
        elif stage=='evaluate':s.evaluate(Data(out),out,cfg,roles=t.ROLES,bootstrap_roles=t.ROLES)
        elif stage=='seal':
            s.write(out/'scientific_receipt.json',dict(status='FROZEN_FINAL_TRANSFER_EVALUATED_PENDING_TRUSTED_IMPORT',run_id=run_id,
                input_manifest_sha256=s.sha(root/'input_manifest.json'),target_model=t.FINAL_M0,cohorts={r:len(Data(out).load(r)[0]) for r in t.ROLES},
                fitting=False,selection_changed=False,base_inference=False,operational_approval=False,CRPS=None))
            (out/'methods_report.md').write_text(t.PROTOCOL,encoding='utf-8')
            (out/'results_report.md').write_text('EXPERIMENTAL: full frozen transfer tables keep diagnostic2024 and historical2025-26separate.\n'
                'Check proper scores,calibration,coverage,regressions andabstentions separately;no post-hoc reselection.\n'
                'GO post-run scientific acceptance only;NO-GO operational/prospective claims without independent gates.\n',encoding='utf-8')
        s.write(out/'runtime'/f'{stage}.json',dict(seconds=time.perf_counter()-started));s.a.commit(out,stage)
        if stage=='seal':s.write(out/'experiment_manifest.json',dict(id=t.ID,files={p.relative_to(out).as_posix():s.sha(p) for p in out.rglob('*') if p.is_file()}))
    except BaseException as ex:
        s.write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,error=type(ex).__name__,message=str(ex)));raise


def _link_or_copy(source,dest):
    import os
    try:os.link(source,dest)
    except OSError:shutil.copy2(source,dest)
    return dest


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--run-id',required=True)
    parser.add_argument('--stage',required=True);parser.add_argument('--checkpoint',type=Path);a=parser.parse_args()
    try:worker(a.root,a.run_id,a.stage,a.checkpoint)
    except s.a.e.Pause as ex:print(str(ex),flush=True);raise SystemExit(75)


if __name__=='__main__':main()
