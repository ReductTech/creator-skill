"""Locate, record review decisions, selectively export and replay existing PDF primitives.

This module never predicts semantic membership. It calls the existing extractor,
Inspector and exporter. Member lists come from explicit review decisions.
"""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    raise SystemExit(_checked_main(sys.argv[1:]))

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re,shutil
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from PIL import Image,ImageDraw,ImageFont

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    __package__="scripts.component_extraction"
from .component_exporter import export_components,validated_review
from .component_grouper import TYPES
from .run_extraction import write_inspector
from ..visual_evaluation.common import new_output,union_bounds,write_json

SVG="{http://www.w3.org/2000/svg}"
ET.register_namespace("",SVG[1:-1])


def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
def digest(path):return sha256(Path(path).read_bytes()).hexdigest()
def members(c,components):
    return c["primitive_ids"]+[p for child in components if child.get("parent_id")==c["component_id"] and child["status"]!="rejected" for p in members(child,components)]


def normalize_review(extraction,review):
    available={p["primitive_id"]:p for p in extraction["primitives"]}
    components=review["components"]
    used={p for c in components if c["status"]!="rejected" for p in c["primitive_ids"]}
    review["primitive_fingerprints"]={k:available[k]["fingerprint"] for k in sorted(used)}
    validated_review(extraction,review)
    for c in components:
        all_ids=members(c,components) if c["status"]!="rejected" else c["primitive_ids"]
        c["all_primitive_ids"]=sorted(set(all_ids))
        c["child_ids"]=sorted(x["component_id"] for x in components if x.get("parent_id")==c["component_id"] and x["status"]!="rejected")
        c["component_bbox"]=union_bounds(available[k]["figure_coordinates"]["bbox"] for k in all_ids) if all_ids else None
        c["source_object_ids"]=sorted({x for k in all_ids for x in available[k]["source"].get("object_xrefs",[])})
    return review


def locate(args):
    ex=read(args.primitives);groups=read(args.candidates)
    frame=ex["figure"]["normalization"]["reference_bbox_pt"]
    box=args.bbox
    if args.region:
        x0,y0,x1,y1=frame;cx=(x0+x1)/2;cy=(y0+y1)/2
        box={"upper-right":[cx,y0,x1,cy],"upper-left":[x0,y0,cx,cy],
             "lower-right":[cx,cy,x1,y1],"lower-left":[x0,cy,cx,y1]}[args.region]
    box=list(box or frame)
    selected=[]
    for p in ex["primitives"]:
        if not p["score_eligible"]:continue
        b=p["figure_coordinates"]["bbox"]
        overlap=b[2]>=box[0] and b[0]<=box[2] and b[3]>=box[1] and b[1]<=box[3]
        text_ok=not args.text or args.text.casefold() in p.get("text_content","").casefold()
        if overlap and text_ok:
            selected.append({"primitive_id":p["primitive_id"],"element_type":p["element_type"],"bbox":b,
                "fully_inside":b[0]>=box[0] and b[1]>=box[1] and b[2]<=box[2] and b[3]<=box[3],
                "text":p.get("text_content"),"paint_order":p.get("paint_order"),"style":{k:p.get(k) for k in ("fill","stroke","stroke_width","font_family","font_size","opacity")},
                "source":p["source"],"raw_drawing":p.get("raw_drawing"),"restorability":p["restorability"]})
    ids={p["primitive_id"] for p in selected}
    related=[c for c in groups["components"]+groups.get("alternatives",[]) if ids.intersection(c.get("all_primitive_ids",c["primitive_ids"]))]
    with new_output(args.output) as folder:
        write_json(folder/"objects.json",{"figure_id":ex["source"]["figure_id"],"source_sha256":ex["source"]["sha256"],
            "search_bbox_pt":box,"purpose":"Only an inspection window; never automatically a component boundary.",
            "primitives":selected,"related_candidates":related})
        with Image.open(args.primitives.parent/"original.png") as raw:
            im=raw.convert("RGB");sx,sy=im.width/frame[2],im.height/frame[3]
            crop=(max(0,int(box[0]*sx)),max(0,int(box[1]*sy)),min(im.width,int(box[2]*sx+1)),min(im.height,int(box[3]*sy+1)))
            image=im.crop(crop);draw=ImageDraw.Draw(image)
            for row in selected:
                b=row["bbox"];q=[b[0]*sx-crop[0],b[1]*sy-crop[1],b[2]*sx-crop[0],b[3]*sy-crop[1]]
                draw.rectangle(q,outline="#b44e19",width=1)
                draw.text((max(0,q[0]),max(0,q[1]-12)),row["primitive_id"].replace("primitive-","P"),fill="#a03411",stroke_width=1,stroke_fill="white")
            image.save(folder/"编号定位.png")
            im.crop(crop).save(folder/"原图定位参考.png")
        write_json(folder/"inspection.json",{"input_primitives_sha256":digest(args.primitives),
            "candidate_count":len(related),"primitive_count":len(selected),"rule":"BBox intersection for lookup only; no membership inference"})
    return {"primitive_count":len(selected),"candidate_count":len(related),"output":str(args.output)}


def make_review(args):
    ex=read(args.primitives);group=read(args.candidates);plan=read(args.decisions)
    if plan.get("source_sha256")!=ex["source"]["sha256"] or plan.get("figure_id")!=ex["source"]["figure_id"]:
        raise ValueError("决策文件的PDF哈希和Figure ID必须与本次提取一致")
    if args.existing_review:
        review=read(args.existing_review);validated_review(ex,review);review=deepcopy(review)
    else:
        review={"schema_version":1,"figure_id":ex["source"]["figure_id"],"components":deepcopy(group["components"])}
    original_members={c["component_id"]:set(members(c,review["components"])) for c in review["components"] if c["status"]!="rejected"}
    original_confirmed={c["component_id"] for c in review["components"] if c["status"]=="confirmed"}
    original_confirmed_owners={p:c["component_id"] for c in review["components"] if c["status"]=="confirmed" for p in c["primitive_ids"]}
    entries=plan.get("components",[]);component_map={c["component_id"]:c for c in review["components"]};keys={};decision_owners={}
    replacements=plan.get("replace_component_ids",[])
    if (not isinstance(replacements,list) or any(not isinstance(k,str) for k in replacements)
            or len(set(replacements))!=len(replacements) or not set(replacements).issubset(component_map)):
        raise ValueError("replace_component_ids必须是当前审核中存在且不重复的组件ID列表")
    replacements=set(replacements);resolved_ids=set()
    available={p["primitive_id"]:p for p in ex["primitives"] if p["score_eligible"]}
    for item in entries:
        key=item.get("key") or item.get("candidate_id")
        if not key or key in keys:raise ValueError("每项决策必须有不同key或candidate_id")
        if item.get("candidate_id") and item.get("component_id") and item["candidate_id"]!=item["component_id"]:
            raise ValueError("candidate_id与component_id不能指向不同组件")
        old=component_map.get(item.get("candidate_id") or item.get("component_id"))
        if item.get("candidate_id") and old is None:raise ValueError("candidate_id不存在于当前审核结构")
        parts=item.get("primitive_ids",old["primitive_ids"] if old else None)
        if not isinstance(parts,list) or len(set(parts))!=len(parts) or any(p not in available for p in parts):
            raise ValueError("直接成员必须是存在且可分组的图元ID，不允许字符/裁剪记录")
        if item.get("status","proposed")!="rejected":
            for primitive_id in parts:
                if primitive_id in decision_owners:raise ValueError("同一图元不能给两个活动决定；不同候选成员集合请放alternatives")
                decision_owners[primitive_id]=key
        ident=old["component_id"] if old else item.get("component_id") or "component-review-"+sha256((ex["source"]["figure_id"]+":"+key+":"+str(sorted(parts))).encode()).hexdigest()[:16]
        if not re.fullmatch(r"component-[a-z0-9-]{8,80}",ident):raise ValueError("组件ID格式无效")
        if ident in resolved_ids:raise ValueError("同一组件ID不能出现多个更新决定")
        resolved_ids.add(ident)
        if old and old["status"]=="confirmed" and set(parts)!=set(old["primitive_ids"]) and ident not in replacements:
            raise ValueError("不能隐式改写已有confirmed成员；需显式replace_component_ids并保留旧文件")
        if item.get("status","proposed")!="rejected" and any(
                original_confirmed_owners.get(pid) not in (None,ident) and original_confirmed_owners[pid] not in replacements for pid in parts):
            raise ValueError("不能通过降级或拒绝旧组件转走confirmed成员；需显式replace_component_ids")
        keys[key]=ident
    for item in entries:
        key=item.get("key") or item.get("candidate_id");ident=keys[key];old=component_map.get(ident)
        parts=item.get("primitive_ids",old["primitive_ids"] if old else [])
        status=item.get("status","proposed")
        if status=="confirmed" and (item.get("decision_method") not in {"agent_visual","agent_structured","human_explicit"} or not item.get("evidence")):
            raise ValueError("confirmed需明确agent_visual、agent_structured或human_explicit及具体证据；置信度不能代替核对")
        if item.get('decision_method')=='agent_structured' and item.get('visual_input_used') is not False:
            raise ValueError('agent_structured需明确visual_input_used=false，并保留人工语义复核事项')
        for other in review["components"]:
            overlap=set(parts)&set(other["primitive_ids"])
            if other["component_id"]!=ident and other["status"]!="rejected" and overlap:
                if other["component_id"] in original_confirmed and other["component_id"] not in replacements:
                    raise ValueError("不能隐式改写已有confirmed成员；需显式replace_component_ids并保留旧文件")
                other["primitive_ids"]=[p for p in other["primitive_ids"] if p not in overlap];other["status"]="proposed"
                other["grouping_evidence"]=[*other.get("grouping_evidence",[]),"review_member_transfer"]
        c=deepcopy(old) if old else {"component_id":ident,"parent_id":None,"grouping_confidence":None}
        c.update(primitive_ids=sorted(parts),name=item.get("name",c.get("name",key)),
            component_type=item.get("component_type",c.get("component_type","Other")),status=status,
            decision_method=item.get("decision_method","unconfirmed"),review_evidence=item.get("evidence",[]))
        if 'visual_input_used' in item:c['visual_input_used']=item['visual_input_used']
        if "parent_key" in item:c["parent_id"]=keys.get(item["parent_key"],item["parent_key"]) if item["parent_key"] else None
        if "parent_id" in item:c["parent_id"]=item["parent_id"]
        if old:review["components"][review["components"].index(old)]=c
        else:review["components"].append(c)
        component_map[ident]=c
    for c in list(review["components"]):
        if c["status"]=="rejected":
            for child in review["components"]:
                if child.get("parent_id")==c["component_id"]:child["parent_id"]=c.get("parent_id")
    while True:
        empty=next((c for c in review["components"] if c["status"]!="rejected" and not c["primitive_ids"] and
                    not any(x.get("parent_id")==c["component_id"] and x["status"]!="rejected" for x in review["components"])),None)
        if not empty:break
        review["components"].remove(empty)
    normalize_review(ex,review)
    explicitly_confirmed={keys[x.get("key") or x.get("candidate_id")] for x in entries if x.get("status")=="confirmed"}
    for c in review["components"]:
        ident=c["component_id"]
        if ident in original_members and set(c["all_primitive_ids"])!=original_members[ident]:
            if ident in original_confirmed and ident in explicitly_confirmed and ident not in replacements:
                raise ValueError("已确认父组件的下级成员变化后再次确认，需显式replace_component_ids")
            if ident not in explicitly_confirmed:
                c["status"]="proposed"
                c["review_evidence"]=[*c.get("review_evidence",[]),"直接或下级成员发生变化，父级需要重新审核"]
    with new_output(args.output) as folder:
        write_json(folder/"component-review.json",review)
        write_json(folder/"decisions-log.json",{"plan":plan,"resolved_component_ids":keys,
            "known_input_sha256":digest(args.primitives),"grouping_sha256":digest(args.candidates),
            "existing_review_sha256":digest(args.existing_review) if args.existing_review else None,
            "explicit_replace_component_ids":sorted(replacements)})
        shutil.copy2(args.primitives.parent/"original.png",folder/"original.png")
        used={p for c in review["components"] if c["status"]!="rejected" for p in c["primitive_ids"]}
        view={**group,"components":review["components"],"unassigned_primitive_ids":sorted(set(available)-used)}
        write_inspector(folder,ex,view)
    return {"output":str(args.output),"resolved_component_ids":keys,"statuses":dict(Counter(c["status"] for c in review["components"]))}


def export_selected(args):
    ex=read(args.primitives);review=read(args.review)
    _,components,children,_=validated_review(ex,review)
    requested=set(args.component_id)
    if not requested or not requested.issubset(components):raise ValueError("选择的组件不存在或已拒绝")
    def branch(key):
        return [key]+[x for child in children[key] for x in branch(child)]
    wanted={x for k in requested for x in branch(k)}
    if any(components[k]["status"]!="confirmed" for k in wanted):raise ValueError("所选组件及后代需逐一确认；不要为导出而盲目确认下级")
    selected=deepcopy(review);selected["components"]=[deepcopy(components[k]) for k in components if k in wanted]
    for c in selected["components"]:
        if c.get("parent_id") not in wanted:c["parent_id"]=None
    with new_output(args.output) as folder:
        library=export_components(ex,selected,args.primitives.parent,folder,getattr(args,"pdf",None),stroke_device_matrix=getattr(args,"stroke_device_matrix",None))
        write_json(folder/"selection.json",{"requested":sorted(requested),"exported":sorted(wanted),
            "original_parent_ids":{k:components[k].get("parent_id") for k in wanted},
            "source_review_sha256":digest(args.review),"source_primitives_sha256":digest(args.primitives)})
        integrity=[]
        for c in library["components"]:
            path=folder/c["svg"];root=ET.parse(path).getroot();ids={n.get("id") for n in root.iter() if n.get("id")};missing=[]
            for n in root.iter():
                for value in n.attrib.values():
                    missing.extend(ref for ref in re.findall(r"url\(\s*#([^\s)]+)\s*\)",value) if ref not in ids)
            if missing:raise ValueError("SVG存在缺失的内部资源引用："+str(missing))
            geo=read(folder/c["geometry"]);orders=sorted(p["paint_order"] for p in ex["primitives"] if p["primitive_id"] in
                {q["primitive_id"] for q in geo["primitives"]} and p.get("paint_order") is not None)
            member_ids={p["primitive_id"] for p in geo["primitives"]}
            interleaved=[p["primitive_id"] for p in ex["primitives"] if p["score_eligible"] and p["primitive_id"] not in member_ids and
                         p.get("paint_order") is not None and orders and min(orders)<p["paint_order"]<max(orders)]
            integrity.append({"component_id":c["component_id"],"missing_fragment_refs":missing,
                "primitive_ids":sorted(member_ids),"interleaved_external_primitive_ids":interleaved,
                "atomic_reinsertion_warning":bool(interleaved),"limitations":c["limitations"]})
        write_json(folder/"export-check.json",integrity)
    return {"output":str(args.output),"exported":len(library["components"])}


def replay(args):
    ex=read(args.primitives);review=read(args.review);validated_review(ex,review)
    eligible=[p for p in ex["primitives"] if p["score_eligible"]]
    aggregate={"component_id":"component-render-only-stream","component_type":"Diagram Group","name":"绘制流容器（非语义组件）",
        "primitive_ids":[p["primitive_id"] for p in eligible],"parent_id":None,"status":"confirmed"}
    render_review={"schema_version":1,"figure_id":ex["source"]["figure_id"],
        "primitive_fingerprints":{p["primitive_id"]:p["fingerprint"] for p in eligible},"components":[aggregate]}
    owners={p:c["component_id"] for c in review["components"] if c["status"]!="rejected" for p in c["primitive_ids"]}
    with new_output(args.output) as folder:
        with TemporaryDirectory(prefix="ordered-component-replay-") as tmp:
            result=export_components(ex,render_review,args.primitives.parent,Path(tmp),getattr(args,"pdf",None),stroke_device_matrix=getattr(args,"stroke_device_matrix",None))
            entry=result["components"][0];root=ET.parse(Path(tmp)/entry["svg"]).getroot()
            geom=read(Path(tmp)/entry["geometry"]);origin=geom["figure_bbox"][:2]
            write_json(folder/"geometry.json",geom)
            write_json(folder/"render-manifest.json",entry)
            font_report=Path(tmp)/"font-recovery.json"
            if font_report.is_file():shutil.copy2(font_report,folder/"font-recovery.json")
            assets=(Path(tmp)/entry["svg"]).parent/"assets"
            if assets.is_dir():shutil.copytree(assets,folder/"assets")
            nonpainting=[p["primitive_id"] for p in eligible if p["element_type"]=="span" and
                p["source"].get("text_record_kind")=="nonpainting_layout_whitespace"]
            original=[n.get("data-primitive-id") for n in root.iter() if n.get("data-primitive-id")]
            for n in root.iter():
                pid=n.get("data-primitive-id")
                if pid:
                    n.set("data-component-id",owners.get(pid,"unassigned"))
            g=root.find(SVG+"g")
            old=g.get("transform","");g.set("transform",f"translate({origin[0]} {origin[1]}) "+old)
            box=ex["figure"]["normalization"]["reference_bbox_pt"]
            root.set("viewBox"," ".join(map(str,box)));root.set("width",str(box[2])+"pt");root.set("height",str(box[3])+"pt")
            after=[n.get("data-primitive-id") for n in root.iter() if n.get("data-primitive-id")]
            assert after==original
            document=ET.tostring(root,encoding="unicode")
            (folder/"scene.svg").write_text(document,encoding="utf-8")
            (folder/"scene.html").write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>按原绘制顺序回放</title><style>body{margin:0;background:white}svg{display:block;width:100%;height:auto}</style><body>'+document+'</body></html>',encoding="utf-8")
            write_json(folder/"replay.json",{"render_only_container_not_a_semantic_component":True,"primitive_order":original,
                "owners":owners,"order_unchanged":True,"source_primitives_sha256":digest(args.primitives),
                "source_review_sha256":digest(args.review),"limitations":entry["limitations"],
                "nonpainting_span_ids":nonpainting,"nonpainting_layout_characters":ex.get("font_linkage",{}).get("nonpainting_layout_characters",[]),
                "geometry":"geometry.json","font_recovery":"font-recovery.json" if font_report.is_file() else None})
    return {"output":str(args.output),"paint_nodes":len(original),"order_unchanged":True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    p=sub.add_parser("locate");p.add_argument("--primitives",type=Path,required=True);p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--bbox",type=lambda s:list(map(float,s.split(","))));p.add_argument("--region",choices=("upper-right","upper-left","lower-right","lower-left"));p.add_argument("--text")
    p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("review");p.add_argument("--primitives",type=Path,required=True);p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--decisions",type=Path,required=True);p.add_argument("--existing-review",type=Path);p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("export");p.add_argument("--primitives",type=Path,required=True);p.add_argument("--review",type=Path,required=True)
    p.add_argument("--pdf",type=Path,help="源PDF搬家后的位置；哈希必须与提取记录一致")
    p.add_argument("--component-id",action="append",required=True);p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("replay");p.add_argument("--primitives",type=Path,required=True);p.add_argument("--review",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    try:
        result={"locate":locate,"review":make_review,"export":export_selected,"replay":replay}[args.action](args)
    except (OSError,ValueError,RuntimeError,KeyError) as e:parser.exit(2,str(e)+"\n")
    print(json.dumps(result,ensure_ascii=False))

if __name__=="__main__":
    import sys
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    main()

