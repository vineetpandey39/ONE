"""Scheduled hidden entry; the OS clock invokes ONE, never a Codex chat."""
import json
import os
import sys
from pathlib import Path
repo=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(repo/'src'))
os.environ['OPENJARVIS_HOME']='E:/ONE-Suite/data'
os.environ.pop('SSLKEYLOGFILE',None)
from openjarvis.one_agents.divya.mobile_service import tick
from openjarvis.one_agents.divya.core import write
try:
    tick(seconds=900)
except Exception as exc:
    write(Path(os.environ['OPENJARVIS_HOME'])/'shloka-crosspost/service-failure.json',
          {'status':'FAILED','reason':type(exc).__name__,'chat_session_required':False})
    raise SystemExit(1)
