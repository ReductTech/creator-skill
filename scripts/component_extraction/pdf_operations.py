"""Inventory PDF content-stream operators and resource invocations."""

from io import BytesIO
from hashlib import sha256
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ContentStream, IndirectObject, TextStringObject,
    DictionaryObject, NameObject, FloatObject, DecodedStreamObject)

from ..visual_evaluation.coordinate_normalizer import IDENTITY, affine, compose, map_box


PATH_PAINT = {"S", "s", "f", "F", "f*", "B", "B*", "b", "b*"}
TEXT_PAINT = {"Tj", "TJ", "'", '"'}


def operand(value):
    if isinstance(value, IndirectObject):
        return {"xref": value.idnum, "generation": value.generation}
    if isinstance(value, TextStringObject):
        try:
            return {"decoded_text": str(value), "original_hex": value.original_bytes.hex()}
        except Exception:
            return {"decoded_text": str(value)}
    if isinstance(value, bytes):
        return {"hex": value.hex()}
    if isinstance(value, dict):
        return {str(key): operand(item) for key, item in sorted(value.items())}
    if isinstance(value, (tuple, list)):
        return [operand(item) for item in value]
    if isinstance(value, float):
        return float(value)
    if isinstance(value, int):
        return int(value)
    return str(value)


def inventory(pdf, page_number, pdf_user_to_page, page_to_figure, diagnostic=False):
    reader = PdfReader(pdf)
    page = reader.pages[page_number - 1]
    operations, forms, issues = [], [], []
    writer = PdfWriter(clone_from=reader) if diagnostic else None
    text_tokens = {}

    def reference(value):
        return {"xref": value.idnum, "generation": value.generation} if isinstance(value, IndirectObject) else None

    def scope_for(owner, resources, inherited=None):
        return {"owner": owner, "resources_reference": reference(resources),
                "inherited_from": inherited}

    def walk(content, resources, initial, parent, active, scope, font_state=None):
        if content is None:
            return
        stream = content if isinstance(content, ContentStream) else ContentStream(content, reader)
        matrix, stack = initial, []
        font_state = dict(font_state) if font_state else None
        fonts = resources.get('/Font', DictionaryObject())
        fonts = fonts.get_object()
        font_dictionary_reference = reference(resources.raw_get('/Font')) if '/Font' in resources else None
        out = []
        diag_resources = DictionaryObject({k: v.clone(writer) for k,v in resources.items()}) if diagnostic else None
        diag_xobjects = DictionaryObject(diag_resources.get('/XObject', {}).get_object()) if diagnostic and '/XObject' in diag_resources else DictionaryObject()
        if diagnostic: diag_resources[NameObject('/XObject')] = diag_xobjects
        stream_refs = [reference(x) for x in content] if isinstance(content,list) else [reference(getattr(content,'indirect_reference',None) or content)]
        stream_hash = sha256(stream.get_data()).hexdigest()
        resource_map = resources.get("/XObject")
        resource_map = resource_map.get_object() if resource_map is not None else {}
        for position, (operands, operator) in enumerate(stream.operations, 1):
            code = operator.decode("latin-1")
            operation_id = f"op-{len(operations)+1:06d}"
            row = {"operation_id": operation_id, "operator": code, "operands": operand(operands),
                   "stream_ordinal": position, "form_instance_id": parent,
                   "native_ctm": matrix}
            row.update(resource_scope=scope, content_stream_references=stream_refs,
                       decoded_content_stream_sha256=stream_hash)
            operations.append(row)
            out.append((operands, operator))
            if code == "q":
                stack.append((matrix, font_state))
            elif code == "Q" and stack:
                matrix, font_state = stack.pop()
            elif code == "cm" and len(operands) == 6:
                matrix = compose(matrix, list(map(float, operands)))
            elif code == 'Tf' and len(operands) == 2:
                name = operands[0]
                ref = fonts.raw_get(name) if name in fonts else None
                font_state = {'resource_name':str(name), 'resource_scope':scope,
                    'font_reference':reference(ref), 'font_xref':getattr(ref,'idnum',None),
                    'font_dictionary_reference':font_dictionary_reference,
                    'tf_operation_id':operation_id, 'selection_operation_id':operation_id,
                    'selection_operator':'Tf', 'font_size':float(operands[1])}
                row['font_selection'] = font_state
            elif code == 'gs' and operands:
                states=resources.get('/ExtGState', DictionaryObject()).get_object()
                state=states.get(operands[0])
                state=state.get_object() if state is not None else {}
                if '/Font' in state:
                    ref,size=state['/Font']
                    font_state={'resource_name':str(operands[0])+'/Font','resource_scope':scope,
                        'font_reference':reference(ref),'font_xref':getattr(ref,'idnum',None),
                        'tf_operation_id':None,'selection_operation_id':operation_id,
                        'selection_operator':'gs','font_size':float(size)}
                    row['font_selection']=font_state
            elif code in TEXT_PAINT:
                row['font_binding'] = font_state
                if not font_state or font_state['font_xref'] is None:
                    issues.append({'operation_id':operation_id,'reason':'No indirect font object resolved from active Tf'})
                if diagnostic:
                    token = len(text_tokens)+1
                    if token >= 0xffffff: raise ValueError('Too many text operations for diagnostic tokens')
                    text_tokens[token] = row
                    rgb = [FloatObject(((token >> shift)&255)/255) for shift in (16,8,0)]
                    # Diagnostic copy only: mark both paint colors. q/Q preserve all
                    # graphics state; text matrix advances from the original show.
                    out[-1:] = [([],b'q'),(rgb,b'rg'),(rgb,b'RG'),(operands,operator),([],b'Q')]
            elif code == "Do" and operands and operands[0] in resource_map:
                name = operands[0]
                ref = resource_map.raw_get(name)
                xref = getattr(ref, "idnum", None)
                obj = ref.get_object()
                subtype = str(obj.get("/Subtype", ""))
                row["resource"] = {"name": str(name), "xref": xref, "subtype": subtype}
                if subtype != "/Form":
                    continue
                instance = f"form-{len(forms)+1:05d}"
                combined = compose(matrix, list(map(float, obj.get("/Matrix", IDENTITY))))
                to_page = compose(pdf_user_to_page, combined)
                to_figure = compose(page_to_figure, to_page)
                box = list(map(float, obj["/BBox"])) if "/BBox" in obj else None
                form = {"instance_id": instance, "parent_id": parent, "xref": xref,
                        "name": str(name), "invocation_operation_id": operation_id,
                        "native_bbox": box, "form_to_page_matrix": to_page,
                        "form_to_figure_matrix": to_figure,
                        "page_bbox": map_box(box, lambda p: affine(p, to_page)) if box else None,
                        "figure_bbox": map_box(box, lambda p: affine(p, to_figure)) if box else None}
                row["form_child_id"] = instance
                forms.append(form)
                identity = xref if xref is not None else id(obj)
                if identity in active or len(active) >= 64:
                    issues.append({"form_instance_id": instance, "reason": "recursive or deeply nested Form"})
                    continue
                next_resources = obj.get("/Resources")
                child_scope = scope_for({'kind':'Form','xref':xref,'instance_id':instance}, next_resources) if next_resources is not None else scope
                child = walk(obj, next_resources.get_object() if next_resources is not None else resources,
                     combined, instance, active | {identity}, child_scope, font_state)
                if diagnostic:
                    child_stream, child_resources = child
                    form_copy = DecodedStreamObject()
                    form_copy.update({k:v.clone(writer) for k,v in obj.items() if k not in ('/Length','/Filter','/DecodeParms','/Resources')})
                    form_copy.set_data(child_stream)
                    form_copy[NameObject('/Resources')] = child_resources
                    # Clone each invocation, including reused Forms. Tokens therefore
                    # identify an actual invocation rather than a page-global name.
                    unique_name = NameObject('/PFLinkForm'+str(len(forms)))
                    while unique_name in diag_xobjects: unique_name = NameObject(str(unique_name)+'X')
                    diag_xobjects[unique_name] = writer._add_object(form_copy)
                    out[-1] = ([unique_name],b'Do')
        if diagnostic:
            result_stream = ContentStream(None,writer); result_stream.operations = out
            return result_stream.get_data(), diag_resources

    resources = page.raw_get('/Resources') if '/Resources' in page else DictionaryObject()
    page_ref = reference(page.indirect_reference)
    result = walk(page.raw_get('/Contents') if '/Contents' in page else None, resources.get_object(), IDENTITY, None, set(),
        scope_for({'kind':'Page',**(page_ref or {})},resources))
    report = {"operations": operations, "forms": forms, "issues": issues,
            "counts": {"all_operators": len(operations),
                       "path_paint_operators": sum(r["operator"] in PATH_PAINT for r in operations),
                       "text_show_operators": sum(r["operator"] in TEXT_PAINT for r in operations),
                       "image_invocations": sum(r.get("resource", {}).get("subtype") == "/Image"
                                                or r["operator"] == "INLINE IMAGE" for r in operations)}}
    if diagnostic:
        data, res = result if result is not None else (b'',resources.get_object().clone(writer))
        stream = DecodedStreamObject();stream.set_data(data)
        writer.pages[page_number-1][NameObject('/Contents')] = writer._add_object(stream)
        writer.pages[page_number-1][NameObject('/Resources')] = res
        buffer=BytesIO();writer.write(buffer)
        return report, buffer.getvalue(), text_tokens
    return report
