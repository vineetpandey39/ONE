"""Dedicated Shloka task entrypoint; no other brand or browser is restarted."""
import os,sys,runpy
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
os.environ.pop('SSLKEYLOGFILE',None)
os.environ.setdefault('OPENJARVIS_HOME',str(repo.parent/'data'))
os.environ['PYTHONPATH']=str(repo/'src')
sys.path.insert(0,str(repo/'src'))
runpy.run_module('openjarvis.one_agents.divya.live_worker',run_name='__main__')
