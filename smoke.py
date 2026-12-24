from pathlib import Path
import json, subprocess, tempfile
p=subprocess.Popen([str(Path(__file__).resolve().parent.parent/'server06'/'WinCC.Mcp.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8')
def rpc(method,params={},i=1):
    msg=dict(jsonrpc='2.0',method=method,params=params)
    if i: msg['id']=i
    print(json.dumps(msg),file=p.stdin,flush=True)
    if i:
        r=json.loads(p.stdout.readline())
        assert 'result' in r,r
        return r['result']
def call(name,err=False,**kw):
    r=rpc('tools/call',dict(name='wincc_'+name,arguments=kw))
    assert bool(r.get('isError'))==err,r
    if not err:return json.loads(r['content'][0]['text'])
try:
    print(rpc('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1')))['serverInfo'])
    rpc('notifications/initialized',i=None)
    print([t['name'] for t in rpc('tools/list')['tools']])
    assert len(call('environment'))==2
    api=call('designer_api',filter='PDLCSEnumObjList')
    print('designer',api.get('total'),api.get('types'),api.get('errors'),api.get('items',[])[:2])
    assert api['ok'] and api['total']>0
    status=call('odk_status')
    print(status['probe'],status['connection'])
    assert status['probe']['ok'] and status['probe']['bits']==32
    assert status['probe']['sdk']==status['selectedSdk'] in (80,81)
    assert 'ok' in call('open_projects')
    snapshot=call('designer_reference')
    if snapshot.get('stage') != 'missing_reference':
        assert snapshot['total']==1541
        assert len(call('designer_reference',offset=1500)['items'])==41
        comparison=call('designer_reference',compare=True)
        print('compare',str(comparison)[:320])
        assert comparison['ok']
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        project=str(d/'Тест.mcp')
        Path(project).touch()
        assert not call('project_tags',project=project)['ok']
        assert not call('picture_objects',project=project,picture='demo.pdl')['ok']
        call('picture_objects',True,project=project,picture='../bad.pdl')
        (d/'Графика').mkdir()
        (d/'Графика'/'1.PDL').touch()
        (d/'a.vbs').write_text('HMIRuntime.Tags("Насос").Read',encoding='cp1251')
        (d/'b.fct').write_text('SetTagBit("Пуск",1);',encoding='utf8')
        (d/'c.bmo').write_bytes(bytes([0,1,0]))
        assert call('inventory',project=project,extension='.pdl')['total']==1
        assert 'Насос' in call('read_script',project=project,path='a.vbs')['lines'][0]
        tags=call('find_tags',project=project)
        assert [h['tag'] for h in tags['hits']]==['Насос','Пуск'] and tags['skippedCount']==1,tags
        call('read_script',True,project=project,path='../bad.c')
        call('inventory',True,project='no.mcp')
        import zipfile, shutil, hashlib
        (d/'a.vbs').write_bytes(('Rem Tags("x")\r\n'+'HMIRuntime.Tags("Насос").Read \' Tags("foo")\r\n'+'s="1.pdl": t="missing.pdl"\r\n').encode('cp1251'))
        (d/'b.fct').write_bytes(('/* GetTagBit("fake") */\nSetTagBit("Пуск",1); // GetTagBit("x")\nGetTagBit("a"+b);').encode('utf-8-sig'))
        (d/'wide.bas').write_bytes('Tags.Item("Насос").Write 1'.encode('utf-16'))
        (d/'tags.csv').write_text('Name;Desc\nНасос;"тест;1"\nНасос;2\n',encoding='utf-8-sig')
        refs=call('find_tags',project=project)
        assert refs['total']==3,refs
        assert call('find_tags',project=project,offset=2)['hits'][0]['line']==1
        assert call('screen_refs',project=project,missingOnly=True)['hits'][0]['screen']=='missing.pdl'
        assert call('screen_refs',project=project)['total']==2
        issues=call('check_tags',project=project,csv='tags.csv',column='Name')['issues']
        assert [h['status'] for h in issues['hits']]==['duplicate','not_in_csv'],issues
        call('check_tags',True,project=project,csv='../tags.csv',column='Name')
        with tempfile.TemporaryDirectory() as tmp:
            copy=Path(tmp)/'other'
            shutil.copytree(d,copy)
            other=str(copy/'Тест.mcp')
            assert call('compare',project=project,otherProject=other)['total']==0
            (copy/'Графика'/'1.PDL').write_bytes(b'1')
            (copy/'new.c').touch()
            (copy/'a.vbs').write_bytes(b"inserted\r\n"+(d/'a.vbs').read_bytes())
            delta=call('script_diff',project=project,otherProject=other,path='a.vbs')['changes']
            assert delta['total']==1 and delta['hits'][0]['text']=='inserted',delta
            (copy/'a.vbs').unlink()
            assert sorted(h['status'] for h in call('compare',project=project,otherProject=other)['hits'])==['added','modified','removed']
        args=dict(project=project,oldTag='Насос',newTag='Насос_2')
        plan=call('plan_rename',**args)
        assert plan['files']==2 and plan['replacements']==2,plan
        (d/'wide.bas').write_bytes((d/'wide.bas').read_bytes()+' '.encode('utf-16-le'))
        call('export_rename',True,**args,planId=plan['planId'])
        def snapshot():return {f:f.read_bytes() for f in d.rglob('*') if f.is_file()}
        before=snapshot()
        plan=call('plan_rename',**args)
        archive=Path(call('export_rename',**args,planId=plan['planId'])['archive'])
        try:
            with zipfile.ZipFile(archive) as z:
                assert z.testzip() is None
                for change in json.loads(z.read('manifest.json'))['changes']:
                    name=change['path']
                    enc='utf-16' if name=='wide.bas' else 'cp1251'
                    out=z.read('scripts/'+name)
                    assert out==before[d/name].decode(enc).replace('Насос','Насос_2').encode(enc)
                    assert hashlib.sha256(out).hexdigest().upper()==change['after']
        finally: archive.unlink()
        assert before==snapshot()
        print('PASS')
finally:
    p.stdin.close()
    p.wait(timeout=5)
