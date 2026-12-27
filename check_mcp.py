"""Check the extracted package without touching a WinCC project."""
import json
import subprocess
import sys
from pathlib import Path

import asyncua, defusedxml, olefile, openpyxl, pythoncom, serial, snap7
import svgelements, win32com.client
from PIL import Image

root = Path(__file__).resolve().parent
if not Path((root / 'python-path.txt').read_text('utf-8')).samefile(sys.executable):
    sys.exit('Run install.cmd again in this folder')
for name in ['wincc80', 'wincc81', 'global80', 'global81', 'logging80',
             'logging81', 'ProjectGdo', 'RuntimeRead', 'OpcDa32', 'OpcDa64']:
    if not (root / (name + '.exe')).is_file():
        sys.exit('Missing helper: ' + name)
requests = [
    dict(id=1, method='initialize', params=dict(protocolVersion='2025-06-18',
         capabilities={}, clientInfo=dict(name='package-check', version='1'))),
    dict(method='notifications/initialized'),
    dict(id=2, method='tools/list', params={}),
]
import threading

with subprocess.Popen([str(root / 'WinCC.Mcp.exe')], text=True, encoding='utf-8',
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
    timer = threading.Timer(30, server.kill)
    timer.start()
    answers = {}
    try:
        for request in requests:
            print(json.dumps(dict(jsonrpc='2.0', **request)), file=server.stdin, flush=True)
            if 'id' not in request:
                continue
            for line in server.stdout:
                reply = json.loads(line)
                if reply.get('id') == request['id']:
                    if 'error' in reply:
                        sys.exit(str(reply['error']))
                    answers[request['id']] = reply['result']
                    break
            else:
                sys.exit('MCP closed stdout or timed out')
        server.stdin.close()
        if server.wait(10):
            sys.exit('MCP shutdown failed')
    finally:
        timer.cancel()
        if server.poll() is None:
            server.kill()
info = answers[1]['serverInfo']
names = {t['name'] for t in answers[2]['tools']}
if info['version'] != '0.30.0' or info['name'] != 'wincc-classic' or len(names) != 94 or 'wincc_environment' not in names:
    sys.exit('Unexpected MCP response')
print(info['name'], info['version'], '-', len(names), 'tools (stdio OK)')
