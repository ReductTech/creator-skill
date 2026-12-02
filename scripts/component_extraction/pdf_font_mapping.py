"""Recover observed Unicode mappings from PDF evidence, without changing glyph IDs.

No paper names, font names, xrefs, text or page numbers are built into this module.
Unknown/ambiguous mappings fail explicitly instead of selecting a system font.
"""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import re
from pathlib import Path

import pymupdf
from fontTools.pens.recordingPen import RecordingPen
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from pypdf import PdfReader
from pypdf.generic import IndirectObject
import pypdf._cmap as pdf_cmap
from .pdf_font_linkage import resolved_runs, link_fonts, needs_text_linkage


ORIGIN_EPS_PT = 0.001


def digest(data):
    return sha256(data).hexdigest()


def face_name(name):
    return re.sub(r'^[A-Z]{6}\+', '', str(name).lstrip('/'))


def sfnt_geometry(data):
    """Compare by GID, not glyph names (post format 3 may synthesize new names)."""
    font=TTFont(BytesIO(data),recalcTimestamp=False)
    order=font.getGlyphOrder();ids={name:i for i,name in enumerate(order)}
    glyphset=font.getGlyphSet();outlines=[]
    for name in order:
        pen=RecordingPen();glyphset[name].draw(pen)
        outline=[]
        for op,args in pen.value:
            if op=='addComponent':args=(ids[args[0]],args[1])
            outline.append((op,args))
        outlines.append(outline)
    vertical=[font['vmtx'][name] for name in order] if 'vmtx' in font else None
    matrix=list(font['CFF '].cff[0].FontMatrix) if 'CFF ' in font else None
    return {'glyph_count':len(order),'units_per_em':font['head'].unitsPerEm,
            'outlines_by_gid':outlines,'hmtx_by_gid':[font['hmtx'][name] for name in order],
            'vmtx_by_gid':vertical,'cff_font_matrix':matrix,
            'hhea_metrics':[getattr(font['hhea'],k) for k in ('ascent','descent','lineGap')],
            'hint_tables':{tag:digest(font.getTableData(tag)) for tag in ('fpgm','prep','cvt ') if tag in font}}


def compare_sfnt_geometry(original,derived):
    a,b=sfnt_geometry(original),sfnt_geometry(derived)
    return {key:a[key]==b[key] for key in a}


def add_unicode_cmap(original,mapping):
    """Add only proven codepoint -> actual GID entries, retaining all glyphs/metrics."""
    font=TTFont(BytesIO(original),recalcTimestamp=False)
    order=font.getGlyphOrder();cmap=dict(font.getBestCmap() or {}) if 'cmap' in font else {}
    for code,gid in sorted(mapping.items()):
        if (not isinstance(code,int) or not 0<=code<=0x10ffff or 0xd800<=code<=0xdfff
                or code==0xfffd or not isinstance(gid,int) or not 0<gid<len(order)):
            raise ValueError('Invalid Unicode or out-of-range/notdef glyph ID in PDF mapping')
        if code in cmap and font.getGlyphID(cmap[code])!=gid:
            raise ValueError(f'Existing Unicode cmap conflicts with PDF evidence: U+{code:04X}')
        cmap[code]=order[gid]
    if 'cmap' not in font:font['cmap']=newTable('cmap');font['cmap'].tableVersion=0;font['cmap'].tables=[]
    # Preserve original non-Unicode encodings. Do not relabel their integer keys as Unicode.
    font['cmap'].tables=[t for t in font['cmap'].tables if not t.isUnicode()]
    for fmt,platform,encoding,subset in (
            (4,3,1,{c:g for c,g in cmap.items() if c<0xffff}),
            (12,3,10,cmap)):
        table=CmapSubtable.newSubtable(fmt);table.platformID=platform;table.platEncID=encoding
        table.language=0;table.cmap=subset;font['cmap'].tables.append(table)
    # PDF font streams may legitimately omit webfont-required metadata. OTS rejects
    # these subsets even after cmap recovery. Add compatibility headers explicitly,
    # deriving baseline/scale values from existing hhea/head, never another font.
    builder=FontBuilder(font=font)
    if 'OS/2' not in font:
        hhea,head=font['hhea'],font['head'];bold=bool(head.macStyle&1);italic=bool(head.macStyle&2)
        builder.setupOS2(sTypoAscender=hhea.ascent,sTypoDescender=hhea.descent,sTypoLineGap=hhea.lineGap,
            usWinAscent=max(0,head.yMax),usWinDescent=max(0,-head.yMin),
            usWeightClass=700 if bold else 400,fsSelection=(32 if bold else 0)|(1 if italic else 0)|(64 if not bold and not italic else 0))
    if 'post' not in font:builder.setupPost(keepGlyphNames=False)
    if 'DSIG' in font:del font['DSIG']  # Any original digital signature would be invalid now.
    font.recalcTimestamp=False
    stream=BytesIO();font.save(stream);derived=stream.getvalue()
    checks=compare_sfnt_geometry(original,derived)
    if not all(checks.values()):raise ValueError('Unicode repair changed original glyph geometry or metrics')
    reopened=TTFont(BytesIO(derived));newmap=reopened.getBestCmap() or {}
    if any(code not in newmap or reopened.getGlyphID(newmap[code])!=gid for code,gid in mapping.items()):
        raise ValueError('Saved derived cmap did not retain the proven glyph IDs')
    return derived,checks


def encoding_gid_evidence(font_object,font):
    """Independent PDF code -> Unicode and original encoded cmap -> GID cross-check.

    Supports pypdf's existing encoding/CMap parser, and original legacy cmap tables.
    Complex encodings without that independent evidence remain unsupported.
    """
    parse_unicode=getattr(pdf_cmap,'_parse_to_unicode',None) or getattr(pdf_cmap,'parse_to_unicode',None)
    parse_encoding=getattr(pdf_cmap,'_parse_encoding',None) or getattr(pdf_cmap,'parse_encoding',None)
    if not parse_unicode or not parse_encoding:
        raise ValueError('Installed pypdf has no compatible PDF encoding parser')
    unicode_map=parse_unicode(font_object)[0]
    encoding=parse_encoding(font_object)
    if isinstance(encoding,tuple):encoding=encoding[0]
    decoded={}
    if '/ToUnicode' in font_object:
        for code,text in unicode_map.items():
            if code==-1 or not isinstance(text,str) or len(text)!=1:continue
            if isinstance(code,str):
                if str(font_object.get('/Encoding')) in ('/Identity-H','/Identity-V') and len(code)==1:code=ord(code)
                else:
                    try:code=int.from_bytes(code.encode('latin-1'),'big')
                    except UnicodeEncodeError:continue
            if isinstance(code,int):decoded[code]=text
        method='PDF ToUnicode + original encoded font cmap'
    elif '/Encoding' in font_object and isinstance(encoding,dict):
        decoded={code:text for code,text in encoding.items() if isinstance(code,int) and isinstance(text,str) and len(text)==1}
        method='PDF declared Encoding + original encoded font cmap'
    else:
        raise ValueError('No explicit usable PDF Encoding/ToUnicode evidence')
    result=defaultdict(set);codes=defaultdict(list)
    if 'cmap' not in font:
        descendants=font_object.get('/DescendantFonts',[])
        if str(font_object.get('/Subtype'))!='/Type0' or str(font_object.get('/Encoding')) not in ('/Identity-H','/Identity-V') or len(descendants)!=1:
            raise ValueError('Font has no cmap and no supported original CID encoding evidence')
        descendant=descendants[0].get_object()
        if str(descendant.get('/Subtype'))!='/CIDFontType2':raise ValueError('Missing cmap requires original CIDFontType2 GID evidence')
        cidmap=descendant.get('/CIDToGIDMap','/Identity')
        identity=str(cidmap)=='/Identity';data=None
        if not identity:
            if not hasattr(cidmap,'get_data'):raise ValueError('Unsupported CIDToGIDMap resource')
            data=cidmap.get_data()
            if len(data)%2:raise ValueError('Malformed CIDToGIDMap byte length')
        size=len(font.getGlyphOrder())
        for cid,text in decoded.items():
            if not 0<=cid<=0xffff:raise ValueError('Identity CID outside two-byte code space')
            gid=cid if identity else (int.from_bytes(data[2*cid:2*cid+2],'big') if 2*cid+2<=len(data) else 0)
            if not 0<gid<size:continue
            code=ord(text);result[code].add(gid)
            codes[code].append({'pdf_character_code':cid,'cid':cid,'glyph_id':gid,'unicode':code,
                'encoding':str(font_object['/Encoding']),'cid_to_gid':'Identity' if identity else 'original_stream',
                'cid_to_gid_sha256':None if identity else digest(data)})
        return result,codes,'PDF ToUnicode + Identity CID encoding + original CIDToGIDMap (no font cmap required)'
    for table in font['cmap'].tables:
        if table.isUnicode():continue
        for code,text in decoded.items():
            if code in table.cmap:
                gid=font.getGlyphID(table.cmap[code]);result[ord(text)].add(gid)
                codes[ord(text)].append({'pdf_character_code':code,'platform_id':table.platformID,
                    'encoding_id':table.platEncID,'glyph_id':gid,'unicode':ord(text)})
    return result,codes,method


def character_code_transport(font_object,font,operation,text,gid):
    """Prove a rendering code -> original GID without inventing semantic Unicode.

    Only a simple TrueType font with an explicitly empty ToUnicode, no Encoding,
    and a single byte in this actual text-show is supported. Other cases fail.
    """
    if (str(font_object.get('/Subtype'))!='/TrueType' or '/Encoding' in font_object or
            '/ToUnicode' not in font_object or not operation):return None
    parse_unicode=getattr(pdf_cmap,'_parse_to_unicode',None) or getattr(pdf_cmap,'parse_to_unicode',None)
    mapping=parse_unicode(font_object)[0]
    if any(k!=-1 and isinstance(v,str) and v for k,v in mapping.items()):return None
    chunks=[]
    def visit(value):
        if isinstance(value,dict):
            encoded=value.get('original_hex',value.get('hex'))
            if encoded is not None:chunks.append(bytes.fromhex(encoded))
        elif isinstance(value,list):
            for item in value:visit(item)
    visit(operation['operands']);encoded=b''.join(chunks)
    if len(encoded)!=1 or len(text)!=1 or ord(text)!=encoded[0]:return None
    code=encoded[0]
    if not int(font_object.get('/FirstChar',0))<=code<=int(font_object.get('/LastChar',255)):return None
    evidence=[];gids=set()
    for table in font['cmap'].tables:
        if not table.isUnicode() and code in table.cmap:
            actual=font.getGlyphID(table.cmap[code]);gids.add(actual)
            evidence.append({'platform_id':table.platformID,'encoding_id':table.platEncID,'glyph_id':actual})
    if gids!={gid}:return None
    return {'purpose':'render_original_pdf_character_code_not_semantic_unicode','semantic_unicode_recovered':False,
        'pdf_character_code':code,'original_text_operand_hex':encoded.hex(),'text_show_operation_id':operation['operation_id'],
        'text_show_operator':operation['operator'],'stream_ordinal':operation['stream_ordinal'],
        'decoded_content_stream_sha256':operation['decoded_content_stream_sha256'],'original_encoded_cmap':evidence}


def collect_pdf_mapping(extraction,source_root,font_id,required_span_ids,original,source_pdf=None,
                        encoded_cross_check=True,glyph_container=None):
    if needs_text_linkage(extraction):
        extraction,_,_=link_fonts(extraction,source_pdf)
    source=Path(source_pdf or extraction['source']['file'])
    if not source.is_file() or digest(source.read_bytes())!=extraction['source']['sha256']:
        raise ValueError('Unicode repair needs the original PDF with matching SHA-256; pass --pdf if it moved')
    font_record=extraction['fonts'][str(font_id)]
    font=TTFont(BytesIO(glyph_container or original));order=font.getGlyphOrder()
    independent,codes,method={}, {}, 'Original rendered PDF Unicode/GID'
    if encoded_cross_check:
        reader=PdfReader(source);font_object=reader.get_object(IndirectObject(int(font_id),0,reader))
        independent,codes,method=encoding_gid_evidence(font_object,font)
    code_operations=None;used_transport=False
    with pymupdf.open(source) as doc:
        page=doc[extraction['source']['page']-1]
        if doc.extract_font(int(font_id))[3]!=original:
            raise ValueError('Archived font differs from the current PDF font stream')
        traced=[]
        for span in page.get_texttrace():
            for code,gid,origin,_ in span['chars']:
                traced.append((code,gid,origin,span['seqno']))
        mapping={};evidence=[]
        chars=[p for p in extraction['primitives'] if p['element_type']=='character' and p.get('parent_id') in required_span_ids]
        for char in chars:
            refs=char['source'].get('font_xrefs',[])
            if int(font_id) not in refs:continue
            if refs!=[int(font_id)]:raise ValueError('Ambiguous source font reference on a character')
            text=char['text_content']
            if len(text)!=1 or ord(text)==0xfffd:raise ValueError('Character Unicode is unavailable or replacement text')
            code=ord(text);origin=char['origin_point']
            hits=[t for t in traced if t[0]==code and max(abs(t[2][i]-origin[i]) for i in (0,1))<=ORIGIN_EPS_PT]
            linkage=char['source'].get('font_linkage')
            if not linkage or linkage['font_xref']!=int(font_id):
                raise ValueError('Character has no proven scoped PDF font linkage')
            if linkage:
                hits=[t for t in hits if t[1]==linkage['glyph_id'] and t[3]==linkage['original_trace_seqno']]
            origin_association='same_original_character_origin'
            gids={t[1] for t in hits}
            if len(gids)!=1:raise ValueError(f'Missing/ambiguous PDF glyph trace for {char["primitive_id"]}')
            gid=next(iter(gids))
            if not 0<gid<len(order):raise ValueError('PDF glyph ID outside original font or .notdef')
            transport=None
            if encoded_cross_check and independent.get(code)!={gid}:
                if code_operations is None:
                    from .pdf_operations import inventory
                    raw=inventory(source,extraction['source']['page'],extraction['coordinate_space']['pdf_to_unrotated_matrix'],
                        extraction['figure']['normalization']['raw_to_figure_matrix'])
                    code_operations={op['operation_id']:op for op in raw['operations']}
                operation=code_operations.get(linkage['operation_id'])
                if operation and operation.get('font_binding',{}).get('font_xref')==int(font_id):
                    transport=character_code_transport(font_object,font,operation,text,gid)
                if not transport:
                    raise ValueError(f'PDF trace and encoded font mapping lack agreement for U+{code:04X}')
                used_transport=True
            if code in mapping and mapping[code]!=gid:raise ValueError(f'Conflicting glyphs for U+{code:04X}')
            mapping[code]=gid
            evidence.append({'character_primitive_id':char['primitive_id'],'span_primitive_id':char['parent_id'],
                'unicode':code,'character':text,'glyph_id':gid,'glyph_name':order[gid],
                'page_origin_pt':origin,'trace_seqnos':sorted({t[3] for t in hits}),
                'origin_association':origin_association,
                **({'scoped_font_linkage':linkage} if linkage else {}),
                **({'character_code_transport':transport} if transport else {}),
                'encoding_evidence':codes.get(code,[])})
        descriptor=doc.xref_get_key(int(font_id),'FontDescriptor')
        to_unicode=doc.xref_get_key(int(font_id),'ToUnicode')
        unicode_stream_hash=None
        if to_unicode[0]=='xref':unicode_stream_hash=digest(doc.xref_stream(int(to_unicode[1].split()[0])))
        provenance={'method':method+' + PyMuPDF get_texttrace Unicode/GID/origin',
            'pdf_sha256':extraction['source']['sha256'],'page':extraction['source']['page'],'font_xref':int(font_id),
            'font_object_sha256':digest(doc.xref_object(int(font_id)).encode()),
            'pdf_encoding':doc.xref_get_key(int(font_id),'Encoding'),
            'font_descriptor':descriptor,'to_unicode':to_unicode,'to_unicode_stream_sha256':unicode_stream_hash,
            'origin_tolerance_pt':ORIGIN_EPS_PT,'evidence':evidence,
            'mapping':[{'unicode':code,'character':chr(code),'glyph_id':gid,'glyph_name':order[gid]} for code,gid in sorted(mapping.items())]}
        if used_transport:
            provenance.update(method='Original PDF single-byte text-show + original encoded cmap + actual font/trace GID/origin',
                mapping_purpose='pdf_character_code_rendering_transport',semantic_unicode_recovered=False)
    return mapping,provenance


def prepare_browser_fonts(extraction,source_root,spans,source_pdf=None):
    """Return derived bytes only when the required original Unicode cmap is incomplete."""
    if needs_text_linkage(extraction) and extraction.get('source'):
        extraction,_,_=link_fonts(extraction,source_pdf)
        lookup={p['primitive_id']:p for p in extraction['primitives']}
        spans=[lookup[p['primitive_id']] for p in spans]
    from .runtime_contract import require_environment,require_record
    require_environment()
    if extraction.get("source"):require_record(extraction,source_root)
    root=Path(source_root);groups=defaultdict(list);prepared={};report={}
    for span in spans:
        for run in resolved_runs(span):
            groups[run['font_xref']].append({**span,'text_content':run['text']})
    for font_id,parts in sorted(groups.items()):
        record=extraction['fonts'].get(str(font_id),{})
        if record.get('format') not in ('ttf','otf') or not record.get('asset'):continue
        path=(root/record['asset']).resolve()
        if not path.is_relative_to(root.resolve()):raise ValueError('Font asset leaves extraction directory')
        original=path.read_bytes();font=TTFont(BytesIO(original));cmap=(font.getBestCmap() or {}) if 'cmap' in font else {}
        required={ord(c) for p in parts for c in p['text_content']}
        row={'font_xref':font_id,'pdf_name':record['pdf_name'],'source_asset':record['asset'],
             'source_font_sha256':digest(original),'required_codepoints':sorted(required),
             'original_unicode_mapping_count':len(cmap),'glyph_count':len(font.getGlyphOrder())}
        if required.issubset(cmap):
            prepared[font_id]={'data':original,'format':record['format'],'derived_asset':None}
            row.update(status='original_unicode_font',browser_font_sha256=digest(original),mapping_source='original Unicode cmap')
        else:
            try:
                mapping,provenance=collect_pdf_mapping(extraction,root,font_id,{p['primitive_id'] for p in parts},original,source_pdf)
                if set(mapping)!=required:raise ValueError('Not all required characters have proven mappings')
                derived,checks=add_unicode_cmap(original,mapping)
            except (ValueError,KeyError,IndexError,RuntimeError) as e:
                raise ValueError(f'Font {font_id}: reliable Unicode recovery failed; no system substitution used: {e}') from e
            asset=f'pdf_fonts/derived/xref-{font_id}-unicode.{record["format"]}'
            prepared[font_id]={'data':derived,'format':record['format'],'derived_asset':asset}
            row.update(status='unicode_mapping_recovered',derived_asset=asset,browser_font_sha256=digest(derived),
                verified_mapping=provenance,glyph_and_metric_checks=checks,
                added_browser_tables=sorted(set(TTFont(BytesIO(derived)).keys())-set(font.keys())),
                browser_metadata_source='Added missing OS/2 baseline fields from original hhea/head; weight from head style flags; missing post uses format 3. Other compatibility fields use FontTools defaults, not recovered original metadata.',
                subset_editing_limit='Only mapped existing glyphs are guaranteed. New characters require a proven PDF mapping and a real glyph; no system substitution is a recovery.')
            if provenance.get('mapping_purpose')=='pdf_character_code_rendering_transport':
                row.update(status='pdf_character_code_rendering_map',mapping_source=provenance['mapping_purpose'],
                    semantic_unicode_recovered=False)
        report[str(font_id)]=row
    return prepared,report
