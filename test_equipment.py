from vector_ops import expand
def parse(body):
 return expand([dict(op='svg',name='Test',svg='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'+body+'</svg>')])
r=parse('<defs><rect width="10" height="5" id="foot"/></defs><use id="left" href="#foot" x="12" y="23"/><use id="right" href="#foot" x="80"/>')
assert [o['name'] for o in r]==['Test_left_foot','Test_right_foot']
assert r[0]['values']['Left']==12 and r[1]['values']['Left']==80
assert len(parse('<path d="M1 1 L8 1 L8 9 Z M15 1 L25 1 L25 9 Z"/>'))==4
for bad in ['<use href="http://example.com"/>','<use id="self" href="#self"/>','<path d="M0 0 L30 0 L30 30Z M1 1 L9 1 L9 9Z"/>']:
 try:parse(bad)
 except ValueError:pass
 else:raise AssertionError(bad)
for k,n in zip(['pump','fan','valve','conveyor','pipe'],[1,1,1,3,6]):
 ops=expand([dict(op='equipment',kind=k,name='Machine',tag='McpRead',runTag='McpPulse')])
 scripts=[op['code'] for op in ops if op['op']=='dynamicScript']
 assert len(scripts)==n and all('McpPulse' in code and 'McpRead' in code for code in scripts)
 assert not any('.Write' in code for code in scripts)
print('PASS equipment templates, SVG references and paths')
