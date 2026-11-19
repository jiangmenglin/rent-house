#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从已登录的安居客经纪人后台（Chrome 当前标签页）只读拉取房源列表 -> data/listings.tsv
前置：Chrome 打开 vip.anjuke.com 全部房源页，并在 视图-开发者 勾选 Allow JavaScript from Apple Events
"""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_eval.js"

def js(code):
    with open(JS, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS], capture_output=True, text=True)
    return r.stdout.strip()

def main():
    code = r'''(function(){
 function get(u){var x=new XMLHttpRequest();x.open("GET",u,false);x.send();try{return JSON.parse(x.responseText).data||{};}catch(e){return {};}}
 function page(action){var rows=[],p=1,stop=false;while(!stop&&p<=30){
   var d=get("/rentbroker/separation/houselist/search?pageIndex="+p+"&pageSize=20&px=updatedesc&searchAction="+action);
   var I=d.infos||[];
   for(var i=0;i<I.length;i++){var it=I[i];rows.push([action,it.unityInfoId,it.title,it.communityName,it.districtName,it.shangQuanName,it.area,it.shi,it.ting,it.wei,it.floor,it.price,it.ajkInfoId,it.wubaInfoId,it.allPicNums]);}
   stop=(I.length<20);p++;}
  return rows;}
 return JSON.stringify(page("spreading").concat(page("unSpread")));
})()'''
    raw = js(code)
    if not raw.startswith("["):
        print("FAILED:", raw[:200]); sys.exit(1)
    rows = json.loads(raw)

    # 补充政府核验状态（zfinfo 接口）
    ids = [str(r[1]) for r in rows]
    verify = {}
    for i in range(0, len(ids), 20):
        chunk = ids[i:i+20]
        c = ('(function(){var x=new XMLHttpRequest();x.open("GET",'
             '"/rentbroker/separation/houselist/zfinfo?houseIds=%s",false);x.send();return x.responseText;})()') % ",".join(chunk)
        try:
            for hid, v in json.loads(js(c))["data"].items():
                verify[hid] = (v.get("zhengFuHeYan") or {}).get("stateName") or ""
        except Exception as e:
            print("verify fetch failed:", e, file=sys.stderr)

    out = os.path.join(ROOT, "data", "listings.tsv")
    with open(out, "w") as f:
        f.write("status\thid\ttitle\tcomm\tdis\tsq\tarea\tshi\tting\twei\tfloor\tprice\tajk\twuba\tpics\tverify\n")
        for r in rows:
            f.write("\t".join(["" if x is None else str(x) for x in r] + [verify.get(str(r[1]), "")]) + "\n")
    print("saved", out, len(rows), "rows; verify:", {v: list(verify.values()).count(v) for v in set(verify.values())})

if __name__ == "__main__":
    main()
