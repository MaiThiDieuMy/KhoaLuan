"""Repair the external Phase5B v2 launcher without changing its sealed worker.

The original input ZIP, source snapshot and scientific protocol remain immutable.
This is the active notebook entry point; pipeline.py notebook is the historical
generator pinned by the accepted v2 input and trusted result importer.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase2 import pipeline as bootstrap

REVISION='phase5b_v2_bootstrap_fix2'
INPUT_MANIFEST_SHA256='4f594458b33c6a24eccd4b6ffbead8219e662b87622dbfb1c891b6fc9954e21a'
ORIGINAL_NOTEBOOK_SHA256='2d5604dcbbfe64e64187fdefad90da45c430675a252d3b95709e7f7768761118'
UPLOAD=Path('.runtime/weather_ai_kaggle/phase5b_upload_v2_20261123')
FOLDER=Path('kaggle/weather_ai/phase5b')


def bootstrap_contract(notebook,module=bootstrap):
    """Bind every bootstrap call to the actual shipped API before publishing."""
    calls=[]
    for cell in notebook['cells']:
        if cell['cell_type']!='code':continue
        tree=ast.parse(''.join(cell['source']))
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='bootstrap':
                name=node.func.attr;method=getattr(module,name,None)
                if not callable(method):raise ValueError('Notebook calls unavailable bootstrap API: '+name)
                # Named arguments must exist; bind placeholder values without any
                # package installation, inference, worker or scientific fitting.
                import inspect
                inspect.signature(method).bind(*[None for _ in node.args],**{kw.arg:None for kw in node.keywords})
                calls.append(name)
    if not {'prepare_runtime','install','worker_environment'}.issubset(calls):raise ValueError('Incomplete launcher bootstrap contract')
    return sorted(set(calls))


def corrected(original):
    result=copy.deepcopy(original);changes=0
    for cell in result['cells']:
        if cell['cell_type']!='code':continue
        text=''.join(cell['source']);bad='bootstrap.materialize_input(INPUT_PATH,WORKSPACE,verify=False)'
        changes+=text.count(bad)
        cell['source']=text.replace(bad,'bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)').splitlines(keepends=True)
    if changes!=1:raise ValueError('Expected exactly one original invalid bootstrap call')
    injections=0
    for cell in result['cells']:
        if cell['cell_type']!='code':continue
        text=''.join(cell['source'])
        old='runpy.run_module("weather_ai.phase5b.pipeline",run_name="__main__")'
        new='runpy.run_module("weather_ai.phase5b.pipeline",run_name="__main__",init_globals={"np":__import__("numpy")})'
        injections+=text.count(old);cell['source']=text.replace(old,new).splitlines(keepends=True)
    if injections!=1:raise ValueError('Expected exactly one sealed worker invocation')
    for cell in result['cells']:
        if cell['cell_type']!='code':continue
        text=''.join(cell['source'])
        text=text.replace("def worker(stage):\n",'''def worker(stage):
    run_folder=WORKSPACE/'runs'/RUN_ID
    if run_folder.is_dir() and not (run_folder/'experiment_manifest.json').exists():
        marker=run_folder/'launcher_compatibility.json'
        marker.write_text(json.dumps(dict(revision='phase5b_v2_bootstrap_fix2',input_manifest_sha256='4f594458b33c6a24eccd4b6ffbead8219e662b87622dbfb1c891b6fc9954e21a',worker_bytes_changed=False,namespace_fix='runpy init_globals NumPy np; missing fixtures import',scientific_protocol_changed=False),indent=2))
''')
        cell['source']=text.splitlines(keepends=True)
    result['metadata']['weather_ai_launcher']=dict(revision=REVISION,compatible_handoff_version=2,
        input_manifest_sha256=INPUT_MANIFEST_SHA256,original_notebook_sha256=ORIGINAL_NOTEBOOK_SHA256,
        scientific_protocol_changed=False,worker_code_changed=False,
        runtime_namespace_fix='init_globals supplies NumPy as np to fixtures(); original sealed worker bytes unchanged')
    bootstrap_contract(result)
    return result


def build(root=ROOT):
    root=Path(root);payload=root/UPLOAD/'payload'
    if bootstrap.sha(payload/'dataset_upload_manifest.json')!=INPUT_MANIFEST_SHA256:raise ValueError('Wrong sealed v2 input')
    path=payload/FOLDER/'weather_ai_phase5b.ipynb'
    if bootstrap.sha(path)!=ORIGINAL_NOTEBOOK_SHA256:raise ValueError('Original notebook snapshot changed')
    manifest=bootstrap.read(payload/'dataset_upload_manifest.json')
    if bootstrap.sha(root/'kaggle/weather_ai/phase2/pipeline.py')!=manifest['files']['kaggle/weather_ai/phase2/pipeline.py']['sha256']:
        raise ValueError('Bootstrap differs from original v2 worker')
    result=corrected(bootstrap.read(path));target=root/FOLDER/'weather_ai_phase5b.ipynb'
    bootstrap.write(target,result)
    return dict(status='NOTEBOOK_BOOTSTRAP_FIXED',revision=REVISION,path=str(target),bytes=target.stat().st_size,
        sha256=bootstrap.sha(target),compatible_input_manifest_sha256=INPUT_MANIFEST_SHA256,
        input_reupload_required=False,bootstrap_API=bootstrap_contract(result))


if __name__=='__main__':print(json.dumps(build(),ensure_ascii=False))
