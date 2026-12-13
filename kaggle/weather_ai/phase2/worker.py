"""Isolated Kaggle subprocess entry point; no numerical imports in notebook.

Dependency imports and all experiment computation use the pinned venv, avoiding
already-loaded notebook NumPy/Pandas and unrelated preinstalled extensions.
"""
import argparse
import json
import os
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['verify','train','evaluate','package','restore'])
    parser.add_argument('--workspace',required=True,type=Path)
    parser.add_argument('--experiment-id',required=True)
    parser.add_argument('--checkpoint',type=Path)
    parser.add_argument('--max-new-heads',type=int)
    args=parser.parse_args()
    # Also protect direct CLI use, before experiment imports LightGBM.
    os.environ['MPLBACKEND']='Agg'
    from training.weather_ai_baseline.experiment import require_kaggle
    require_kaggle()
    from weather_ai.phase2 import pipeline
    root=args.workspace.resolve(); os.chdir(root)
    out=root/'reports/weather_ai/phase2'/args.experiment_id
    if args.command=='verify':
        result=pipeline.verify_dataset(root,allow_generated=True)
        from pipelines.weather.research_reporting import common_cohort
        import pandas as pd
        cohort=common_cohort(pd.read_parquet(root/f'data/weather/research/era5_state/{pipeline.DATASET}/windows.parquet'))
        for left,right in [('train','validation'),('validation','test')]:
            a=cohort.loc[cohort.split.eq(left),'origin_hour']; b=cohort.loc[cohort.split.eq(right),'origin_hour']
            if a.max()+360>=b.min()+6: raise ValueError('Cross-split target intervals overlap')
        result['common_origins']={str(k):int(v) for k,v in cohort.groupby('split').size().items()}
        result['cross_split_label_intervals_disjoint']=True
        pipeline.write(root/'kaggle_preflight_verification.json',result)
    elif args.command=='restore':
        if args.checkpoint and not out.exists(): pipeline.restore_checkpoint(args.checkpoint,out)
        result=dict(status='KAGGLE_EXPERIMENT_RUNNING',checkpoint_restored=out.exists())
    else:
        result=pipeline.run(root,args.experiment_id,stage=args.command,max_new_heads=args.max_new_heads,checkpoint_path=args.checkpoint)
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__': main()
