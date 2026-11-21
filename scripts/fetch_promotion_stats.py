#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读拉取房源数据（Chrome 当前登录的安居客经纪人后台）：

  - 推广中：点击 / 房态天数 / 质量分 / 是否占普通端口  -> data/promotion_stats.tsv
  - 未推广：房态天数 / 质量分 / 核验状态              -> data/unspread_stats.tsv

数据来源：
  /rentbroker/separation/houselist/search?searchAction=spreading|unSpread
  /rentbroker/separation/houselist/search?...&tg=taocanputong   只取普通端口
  /rentbroker/separation/houselist/zfclick?houseIds=...          choice_today / choice_total
  /rentbroker/separation/houselist/zfinfo?houseIds=...           主动房态 passdays / 质量分 / 政府核验
"""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_promo_eval.js"


def js(code):
    with open(JS, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS], capture_output=True, text=True)
    return r.stdout.strip()


def list_houses(action="spreading", tg=""):
    extra = "&tg=" + tg if tg else ""
    code = '''(function(){
 function get(u){var x=new XMLHttpRequest();x.open("GET",u,false);x.send();try{return JSON.parse(x.responseText).data||{};}catch(e){return {};}}
 var rows=[],p=1,stop=false;
 while(!stop&&p<=30){
   var d=get("/rentbroker/separation/houselist/search?pageIndex="+p+"&pageSize=20&px=updatedesc&searchAction=%s%s");
   var I=d.infos||[];
   for(var i=0;i<I.length;i++){var it=I[i];rows.push([it.unityInfoId,it.title,it.communityName,it.districtName,it.shangQuanName,it.price,it.area,(it.extend||{}).lastEditTime||""]);}
   stop=(I.length<20);p++;
 }
 return JSON.stringify(rows);})()''' % (action, extra)
    raw = js(code)
    if not raw.startswith("["):
        print("FAILED:", raw[:300], file=sys.stderr)
        sys.exit(1)
    return json.loads(raw)


def batch(ids, path):
    out = {}
    for i in range(0, len(ids), 20):
        chunk = ids[i:i + 20]
        code = ('(function(){var x=new XMLHttpRequest();x.open("GET","%s?houseIds=%s",false);x.send();'
                'try{return JSON.stringify(JSON.parse(x.responseText).data||{});}catch(e){return "{}";}})()') % (path, ",".join(chunk))
        try:
            out.update(json.loads(js(code)))
        except Exception as e:
            print("batch failed", path, e, file=sys.stderr)
    return out


def main():
    rows = list_houses("spreading")               # 全部推广中
    if not rows:
        print("FAILED: 推广中列表为空（Chrome 是否在 vip.anjuke.com？），未覆盖数据文件", file=sys.stderr)
        sys.exit(1)
    port_rows = list_houses("spreading", "taocanputong")   # 其中占用普通端口
    port_ids = {str(r[0]) for r in port_rows}
    ids = [str(r[0]) for r in rows]
    clicks = batch(ids, "/rentbroker/separation/houselist/zfclick")
    info = batch(ids, "/rentbroker/separation/houselist/zfinfo")

    out = os.path.join(ROOT, "data", "promotion_stats.tsv")
    with open(out, "w") as f:
        f.write("is_port\thid\ttitle\tcomm\tdis\tsq\tprice\tarea\tlast_edit\tclick_today\tclick_total\tfangtai_days\tquality\tverify\n")
        for r in rows:
            hid = str(r[0])
            c = clicks.get(hid, {})
            d = info.get(hid, {})
            days = ((d.get("zhuDongFangTai") or {}).get("extend") or {}).get("passdays", "")
            quality = ((d.get("houseScore") or {}).get("extend") or {}).get("score_house", "")
            verify = (d.get("zhengFuHeYan") or {}).get("stateName", "")
            f.write("\t".join([str(int(hid in port_ids)), hid] + [str(x) for x in r[1:]] +
                              [str(c.get("choice_today", "")), str(c.get("choice_total", "")),
                               str(days), str(quality), str(verify)]) + "\n")
    print("saved", out, "rows:", len(rows), "| 端口推广:", len(port_ids))

    # 未推广房源：房态/核验，供端口加推优先选房
    un = list_houses("unSpread")
    un_ids = [str(r[0]) for r in un]
    un_info = batch(un_ids, "/rentbroker/separation/houselist/zfinfo")
    out2 = os.path.join(ROOT, "data", "unspread_stats.tsv")
    with open(out2, "w") as f:
        f.write("hid\ttitle\tcomm\tdis\tsq\tprice\tarea\tlast_edit\tfangtai_days\tquality\tverify\n")
        for r in un:
            hid = str(r[0])
            d = un_info.get(hid, {})
            days = ((d.get("zhuDongFangTai") or {}).get("extend") or {}).get("passdays", "")
            quality = ((d.get("houseScore") or {}).get("extend") or {}).get("score_house", "")
            verify = (d.get("zhengFuHeYan") or {}).get("stateName", "")
            f.write("\t".join([hid] + [str(x) for x in r[1:]] +
                              [str(days), str(quality), str(verify)]) + "\n")
    print("saved", out2, "rows:", len(un))


if __name__ == "__main__":
    main()
