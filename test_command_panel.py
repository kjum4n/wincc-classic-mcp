from vector_ops import expand
op=dict(op='commandPanel',name='Unit',stateTag='McpState',permitTag='McpPermit21',requestTag='McpRequest21')
ops=expand([op])
assert len(ops)==14
for name,bit in [('Start',1),('Stop',2),('Reset',4)]:
    events=[x for x in ops if x['name']=='Unit_'+name]
    button,dynamic,event=events
    assert not button['values']['Visible']
    assert event['event']=='OnClick' and event['code'].endswith('If ok Then req.Write '+str(bit))
    assert dynamic['code'].rsplit('\r\n',1)[0]==event['code'].rsplit('\r\n',1)[0]
    assert event['code'].count('QualityCode')==3 and event['code'].count('.Write')==1
    assert 'CLng(req.Value) = 0' in event['code'] and '(s And 8)' in event['code']
for bad in [dict(stateTag='x"'),dict(requestTag='MCPSTATE'),dict(permitTag=''),dict(x=True),dict(action=1)]:
    try:expand([dict(op,**bad)])
    except ValueError:pass
    else:raise AssertionError(bad)
print('PASS command guards and tag validation')
