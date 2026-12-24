"""Bounded local reuse and non-overlapping compound paths. No resource loader."""
from copy import deepcopy
from xml.etree import ElementTree as ET
import re

def normalize(root,svg,check):
    refs={}
    for node in root.iter():
        node.tag=node.tag.removeprefix('{http://www.w3.org/2000/svg}')
        key=node.get('id')
        if key:
            check(key not in refs,'Duplicate SVG id '+key)
            refs[key]=node
    budget=[0,0]
    def walk(node,prefix='',depth=0,seen=()):
        budget[0]+=1
        budget[1]+=sum(len(v) for v in node.attrib.values())
        check(depth<=20 and budget[0]<=512 and budget[1]<=262144,'SVG expansion limit')
        if node.tag=='defs':return []
        attrs=dict(node.attrib)
        key=attrs.get('id','')
        if key:attrs['id']=prefix+key
        if node.tag=='use':
            href=attrs.pop('href',None) or attrs.pop('{http://www.w3.org/1999/xlink}href','')
            check(href.startswith('#') and href[1:] in refs and href not in seen and not len(node),'Invalid or recursive use')
            ref=refs[href[1:]]
            check(ref.tag not in ('svg','defs'),'Unsupported reference')
            x=float(attrs.pop('x',0));y=float(attrs.pop('y',0))
            attrs['transform']=attrs.get('transform','')+f' translate({x},{y})'
            group=ET.Element('g',attrs)
            group.extend(walk(ref,prefix+(key or 'copy'+str(budget[0]))+'_',depth+1,seen+(href,)))
            return [group]
        if node.tag=='path' and len(re.findall('[Mm]',attrs.get('d','')))>1:
            path=svg.Path(attrs['d'])
            parts=list(path.as_subpaths())
            check(len(parts)<=40,'Too many path components')
            boxes=[];result=[]
            for i,part in enumerate(parts,1):
                p=svg.Path(part)
                x,y,r,b=p.bbox()
                for l,t,u,v in boxes:
                    check(r<=l or x>=u or b<=t or y>=v,'Overlapping SVG components / holes unsupported')
                boxes.append((x,y,r,b))
                result.append(ET.Element('path',dict(attrs,id=attrs.get('id',prefix+'path'+str(budget[0]))+'_'+str(i),d=p.d())))
            return result
        el=ET.Element(node.tag,attrs)
        for child in node:el.extend(walk(child,prefix,depth+1,seen))
        return [el]
    return ET.tostring(walk(root)[0],encoding='unicode')
