"""Reproduce the v1.3 vs v2.0 offline adversarial comparison.

Supply a clean/extracted v1.3 project directory. Copies only source needed for
this comparison into a temporary directory; never copies keys or databases.
This is a multi-change comparison, not an isolated causal ablation.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent


def run(label,source,root):
    work=root/label; work.mkdir()
    for folder in ('opsledger','policies','static','evals'):
        shutil.copytree(source/folder,work/folder,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache','*.pyc','.env*','*.db*'))
    shutil.copy2(source/'app.py',work/'app.py')
    shutil.copy2(ROOT/'evals'/'test_adversarial.py',work/'evals'/'test_adversarial.py')
    env={k:v for k,v in os.environ.items() if k not in ('EVAL_LIVE_LLM','PYTHONPATH','DATABASE_URL','LLM_API_KEY','BACKUP_LLM_API_KEY')}
    report=root/(label+'.xml')
    process=subprocess.run([sys.executable,'-m','pytest','-q','--tb=no','--junitxml='+str(report),'evals/test_adversarial.py'],cwd=work,env=env,check=False)
    if not report.exists(): raise RuntimeError(label+' did not produce a test report')
    cases=ET.parse(report).getroot().findall('.//testcase')
    passed=sum(not any(c.find(tag) is not None for tag in ('failure','error','skipped')) for c in cases)
    if len(cases)!=15: raise RuntimeError(label+' did not run all 15 cases')
    return passed,len(cases),process.returncode


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('baseline_dir',type=Path); args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='opsledger_compare_') as temp:
        root=Path(temp); before=run('v1.3',args.baseline_dir.resolve(),root); after=run('v2.0',ROOT,root)
    for label,result in (('v1.3',before),('v2.0',after)):
        print(f'{label}: {result[0]}/{result[1]} ({result[0]/result[1]:.1%})')
    print('Difference:',f'{(after[0]/after[1]-before[0]/before[1])*100:+.1f} percentage points')
    return int(bool(after[2]))

if __name__=='__main__': raise SystemExit(main())
