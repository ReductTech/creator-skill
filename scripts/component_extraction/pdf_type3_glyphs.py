"""Pass original Type3 filled vector CharProcs through without approximating glyphs.

Only the declared vector subset is accepted. Images, recursive resources, clips,
strokes and unsupported graphics operators fail explicitly; no font substitution
or bitmap fallback is used. Character code and invocation come from the original
encoded text show, not a guessed Unicode name or a paper-specific metric.
"""
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as ET
from pypdf import PdfReader
from pypdf.generic import ContentStream

from .pdf_operations import inventory
from .pdf_text_rendering import text_states
from ..visual_evaluation.coordinate_normalizer import compose


def encoded_bytes(value):
    if isinstance(value,dict):
        data=value.get('original_hex',value.get('hex'))
        return bytes.fromhex(data) if data is not None else b''
    if isinstance(value,list):return b''.join(encoded_bytes(v) for v in value)
    return b''


def vector_paths(stream,reader,fill):
    paths=[];commands=[];point=None;start=None;matrix=[1,0,0,1,0,0];stack=[]
    for args,raw_code in ContentStream(stream,reader).operations:
        code=raw_code.decode('ascii')
        if code not in ('d0','d1','q','Q','cm','g','rg','m','l','c','v','y','re','h','f','F','f*','n'):
            raise ValueError('TYPE3_CHARPROC_OPERATOR_UNSUPPORTED: '+code)
        if commands and code in ('q','Q','cm'):raise ValueError('TYPE3_PATH_TRANSFORM_UNSUPPORTED')
        a=[float(v) for v in args]
        number=lambda v:format(v,'.12g')
        values=lambda v:' '.join(number(x) for x in v)
        if code in ('d0','d1'):continue
        if code=='q':stack.append((matrix[:],fill));continue
        if code=='Q':
            if not stack:raise ValueError('TYPE3_GRAPHICS_STACK_INVALID')
            matrix,fill=stack.pop();continue
        if code=='cm':matrix=compose(matrix,a);continue
        if code in ('g','rg'):
            rgb=a*3 if code=='g' else a
            if len(rgb)!=3 or any(not 0<=x<=1 for x in rgb):raise ValueError('TYPE3_COLOR_INVALID')
            fill='rgb('+','.join(number(x*100)+'%' for x in rgb)+')';continue
        if code in ('m','l'):
            commands.append(('M' if code=='m' else 'L')+values(a));point=a
            if code=='m':start=a
        elif code=='c':commands.append('C'+values(a));point=a[-2:]
        elif code=='v':
            if point is None:raise ValueError('TYPE3_PATH_INVALID')
            commands.append('C'+values(point+a));point=a[-2:]
        elif code=='y':commands.append('C'+values(a+a[-2:]));point=a[-2:]
        elif code=='re':
            x,y,w,h=a;commands.append(f'M{number(x)} {number(y)}h{number(w)}v{number(h)}h{number(-w)}Z');point=[x,y];start=point
        elif code=='h':commands.append('Z');point=start
        elif code in ('f','F','f*'):
            paths.append({'d':' '.join(commands),'transform':matrix[:],'fill':fill,'fill-rule':'evenodd' if code=='f*' else 'nonzero'})
            commands=[];point=None;start=None
        elif code=='n':commands=[];point=None;start=None
        else:raise ValueError('TYPE3_CHARPROC_OPERATOR_UNSUPPORTED: '+code)
    if commands or stack:raise ValueError('TYPE3_CHARPROC_INCOMPLETE')
    return paths


class Type3Glyphs:
    def __init__(self,extraction,source_pdf=None):
        self.source=extraction['source'];self.path=Path(source_pdf or self.source['file'])
        if sha256(self.path.read_bytes()).hexdigest()!=self.source['sha256']:raise ValueError('TYPE3_SOURCE_HASH_MISMATCH')
        self.reader=PdfReader(self.path)
        self.page_matrix=extraction['coordinate_space']['pdf_to_unrotated_matrix']
        report=inventory(self.path,self.source['page'],self.page_matrix,extraction['figure']['normalization']['raw_to_figure_matrix'])
        self.operations={r['operation_id']:r for r in report['operations']}
        self.states=text_states(report,self.path)

    def append(self,parent,characters,page_to_component,fill):
        for char in characters:
            binding=char['source']['font_linkage'];operation=self.operations[binding['operation_id']]
            state=self.states[binding['operation_id']];font=self.reader.get_object(binding['font_xref'])
            if str(font.get('/Subtype'))!='/Type3' or state['mode']!=0:raise ValueError('TYPE3_TEXT_PAINT_UNSUPPORTED')
            data=encoded_bytes(operation['operands']);ordinal=binding['glyph_ordinal']
            if not 0<=ordinal<len(data) or data[ordinal]!=binding['glyph_id']:raise ValueError('TYPE3_ORIGINAL_CHARACTER_CODE_UNVERIFIED')
            names={};position=0
            encoding=font.get('/Encoding',{}).get_object()
            for entry in encoding.get('/Differences',[]):
                if isinstance(entry,int):position=int(entry)
                else:names[position]=str(entry);position+=1
            name=names.get(data[ordinal]);procedures=font['/CharProcs'].get_object()
            if not name or name not in procedures:raise ValueError('TYPE3_CHARPROC_MISSING')
            procedure=procedures[name].get_object()
            fm=list(map(float,font['/FontMatrix']))
            linear=compose([*self.page_matrix[:4],0,0],compose([*state['native_ctm'][:4],0,0],
                compose([*state['text_matrix_linear'],0,0],compose([state['font_size']*state['scale'],0,0,state['font_size'],0,0],fm))))
            origin=char['origin_point']
            glyph_matrix=compose(page_to_component,[*linear[:4],linear[4]+origin[0],linear[5]+origin[1]])
            group=ET.SubElement(parent,'g',{'data-original-type3-char':char['primitive_id'],
                'data-paint-instance-id':binding['paint_instance_id'],'data-original-character-code':str(data[ordinal]),
                'data-charproc-sha256':sha256(procedure.get_data()).hexdigest(),
                'transform':'matrix('+' '.join(format(v,'.12g') for v in glyph_matrix)+')'})
            for attributes in vector_paths(procedure,self.reader,fill):
                attributes['transform']='matrix('+' '.join(format(v,'.12g') for v in attributes['transform'])+')'
                ET.SubElement(group,'path',attributes)
