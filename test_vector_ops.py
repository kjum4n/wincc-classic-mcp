from vector_ops import vector,animation,expand
def parse(body):
 return vector(dict(op='svg',name='Test',svg='<svg width="100" height="100">'+body+'</svg>'))
a=parse('<g transform="translate(7,12)"><rect id="Box" width="35" height="40" fill="#ff0000"/></g>')[0]
assert a['name']=='Test_Box' and a['values']['Left']==7 and a['values']['BackColor']==255
for body in ['<script/>','<image href="file:///a"/>','<use/>','<foreignObject/>','<rect fill="url(#x)"/>','<path d="M1 2L5 6M3 3L6 7"/>','<rect width="3" height="2" opacity=".5"/>']:
 try:parse(body)
 except ValueError:pass
 else:raise AssertionError(body)
for mode in ('rotate','blink','moveX','moveY','width','height','fill'):
 a=animation(dict(mode=mode,name='Box',tag='Tag_1'))
 assert a[-1]['op']=='dynamicScript'
try:animation(dict(mode='rotate',name='X',tag='Bad"'))
except ValueError:pass
else:raise AssertionError('unsafe tag')
print('PASS SVG, styling, transforms, rejects, animation templates')
