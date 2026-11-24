#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 data/titles.csv 里的新标题批量写入安居客后台（方案 B：模拟人工编辑，走正常保存流程）

用法：
  python3 scripts/apply_titles.py --dry-run            # 只检查页面加载与标题是否匹配，不写入
  python3 scripts/apply_titles.py --apply              # 正式写入（全部）
  python3 scripts/apply_titles.py --apply --only 483...,483... --limit 20 --tab unSpread
  python3 scripts/apply_titles.py --audit              # 只读核对：接口里的标题 vs 目标标题

前置：
  1) Chrome 已登录 vip.anjuke.com，任意后台页在前台；
  2) Chrome 菜单 视图 → 开发者 → 勾选 “允许 Apple Events 中的 JavaScript”；
  3) 运行期间不要操作该后台页面。
"""
import argparse, csv, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_apply_eval.js"
LOG_DIR = os.path.join(ROOT, "logs")

def js(code):
    with open(JS, "w") as f: f.write(code)
    r = subprocess.run(["osascript", EVAL, JS], capture_output=True, text=True)
    return r.stdout.strip()

def nav(hid):
    url = ("https://vip.anjuke.com/zufang/main/zufang/rent/rent-house?houseId=%s&from=hugList" % hid)
    subprocess.run(["osascript", "-e",
        'tell application "Google Chrome" to set URL of active tab of window 1 to "%s"' % url],
        capture_output=True, text=True)

def state(hid):
    s = js('(function(){var e=document.querySelector(\'input[maxlength]\');'
           'return JSON.stringify({h:location.href.indexOf("%s")>-1,'
           'v:e&&e.maxLength===30?e.value.trim():null});})()' % hid)
    try: return json.loads(s)
    except Exception: return {}

def wait_loaded(hid, old, new, timeout=35):
    ok = 0; t0 = time.time()
    while time.time() - t0 < timeout:
        d = state(hid)
        if d.get("h") and d.get("v") == new: return "SKIP"
        if d.get("h") and d.get("v") == old:
            ok += 1
            if ok >= 2: return "READY"
        else:
            ok = 0
        time.sleep(1.0)
    return "FAIL"

def ensure_rules():
    js('''(function(){
 var boxes=[].slice.call(document.querySelectorAll('input[type=checkbox]'));var hit=null;
 boxes.forEach(function(cb){var n=cb,txt='';for(var k=0;k<4&&n;k++){n=n.parentElement;if(n&&n.innerText&&n.innerText.length<200)txt=n.innerText;}
   if(/发布规则|承诺发布真实房源/.test(txt||''))hit=cb;});
 if(!hit)return 'notfound';if(!hit.checked)hit.click();return hit.checked?'checked':'unchecked';})()''')
    time.sleep(0.8)

def set_title(new, tries=3):
    for _ in range(tries):
        js('(function(){var e=document.querySelector(\'input[maxlength]\');'
           'var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;'
           's.call(e,%s);e.dispatchEvent(new Event("input",{bubbles:true}));'
           'e.dispatchEvent(new Event("change",{bubbles:true}));return 1;})()' % json.dumps(new, ensure_ascii=False))
        time.sleep(1.5)
        v = js('(function(){var e=document.querySelector(\'input[maxlength]\');return e?e.value:"";})()')
        if v.strip() == new.strip(): return True
    return False

def save():
    """点保存 -> 确认标价 -> 若面积校验拦截则点“使用系统面积”再保存一次"""
    for attempt in range(2):
        js('(function(){var b=[].slice.call(document.querySelectorAll("button")).filter(function(x){return (x.innerText||"").trim()==="保存房源";})[0];if(b)b.click();return 1;})()')
        time.sleep(2)
        js('(function(){var b=[].slice.call(document.querySelectorAll("button")).filter(function(x){return (x.innerText||"").trim()==="继续保存";})[0];if(b)b.click();return 1;})()')
        t0 = time.time()
        while time.time() - t0 < 18:
            r = js('(function(){var t=document.body.innerText;return t.indexOf("保存成功")>-1?"OK":(t.indexOf("保存失败")>-1?"FAIL":"wait");})()')
            if r == "OK":
                js('(function(){var b=[].slice.call(document.querySelectorAll(".ant-modal button")).filter(function(x){return (x.innerText||"").trim()==="知道了";})[0];if(b)b.click();return 1;})()')
                return "OK"
            if r == "FAIL": return "FAIL"
            m = js('(function(){var m=document.querySelector(".ant-modal-body");return m?m.innerText.slice(0,160):"";})()')
            if "偏差较大" in m or "纠偏" in m:
                use = js('(function(){var b=[].slice.call(document.querySelectorAll(".ant-modal button")).filter(function(x){return (x.innerText||"").trim()==="使用系统面积";})[0];if(!b)return "nobtn";b.click();return "clicked";})()')
                if use == "clicked":
                    time.sleep(2.5)
                    break  # 重新走一次保存
                return "BLOCKED_AREA"
            time.sleep(1)
        else:
            return "UNKNOWN"
    return "UNKNOWN"

def audit():
    code = r'''(function(){
 function get(u){var x=new XMLHttpRequest();x.open("GET",u,false);x.send();try{return JSON.parse(x.responseText).data||{};}catch(e){return {};}}
 var out={};
 ["spreading","unSpread"].forEach(function(a){
  for(var p=1;p<=12;p++){
   var d=get("/rentbroker/separation/houselist/search?pageIndex="+p+"&pageSize=20&px=updatedesc&searchAction="+a);
   var I=d.infos||[];
   for(var i=0;i<I.length;i++){out[I[i].unityInfoId]=I[i].title;}
   if(I.length<20)break;
  }});
 return JSON.stringify(out);})()'''
    raw = js(code)
    return json.loads(raw) if raw.startswith("{") else {}




def ensure_property_type():
    """物业类型为空时选「普通住宅」，否则平台保存不生效"""
    r = js('''(function(){
  function leafs(txt){return [].slice.call(document.querySelectorAll('*')).filter(function(e){
    return (e.innerText||'').trim()===txt && e.children.length===0;});}
  var lab=leafs('物业类型')[0];
  if(!lab) return 'nolabel';
  var box=lab.parentElement.parentElement;
  var radios=[].slice.call(box.querySelectorAll('input[type=radio]'));
  if(!radios.length) return 'noradio';
  if(radios.some(function(x){return x.checked;})) return 'ok';
  var opt=[].slice.call(box.querySelectorAll('*')).filter(function(e){
    return (e.innerText||'').trim()==='普通住宅' && e.children.length===0;})[0];
  if(!opt) return 'noopt';
  opt.click(); return 'set';})()''')
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="正式写入")
    ap.add_argument("--dry-run", action="store_true", help="只检查，不写入")
    ap.add_argument("--audit", action="store_true", help="只读核对")
    ap.add_argument("--only", default="", help="逗号分隔的房源编号")
    ap.add_argument("--plan", default="", help="指定标题清单文件（默认 data/titles.csv）")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tab", default="", help="只处理 推广中 / 未推广")
    ap.add_argument("--include-done", action="store_true", help="包含已改好的房源（默认跳过）")
    ap.add_argument("--all-verify", action="store_true", help="未推广默认只改“政府核验成功”的房源，加此项可放开")
    args = ap.parse_args()

    plan = args.plan or os.path.join(ROOT, "data", "titles.csv")
    rows = list(csv.DictReader(open(plan, encoding="utf-8-sig")))
    alias = {"未推广": "unSpread", "推广中": "spreading"}
    if args.tab:
        tgt = {args.tab, alias.get(args.tab, "")}
        rows = [r for r in rows if r["状态"] in tgt]
    # 规则：未推广只编辑“政府核验成功”的房源
    if args.tab in ("未推广", "unSpread") and not args.all_verify:
        before = len(rows)
        rows = [r for r in rows if (r.get("核验状态") or "") == "核验成功"]
        print("未推广按核验状态过滤：%d -> %d（只保留核验成功）" % (before, len(rows)))
    if args.only: rows = [r for r in rows if r["房源编号"] in set(args.only.split(","))]
    # 正式写入时，先剔除“标题已等于目标值”的房源，保证 --limit 是真实改动条数
    if args.apply and not args.include_done:
        cur0 = audit()
        before = len(rows)
        rows = [r for r in rows if cur0.get(r["房源编号"]) != r["新标题"]]
        if before != len(rows):
            print("剔除已完成：%d -> %d" % (before, len(rows)))
    if args.limit: rows = rows[:args.limit]
    if not rows:
        print("没有可处理的房源（先跑 fetch_listings.py / gen_titles.py）"); return

    if args.audit:
        cur = audit(); ok = bad = 0
        for r in rows:
            if cur.get(r["房源编号"]) == r["新标题"]: ok += 1
            else:
                bad += 1; print("未生效", r["房源编号"], r["小区"], "|", (cur.get(r["房源编号"]) or "")[:30])
        print("audit: 生效 %d / 共 %d" % (ok, len(rows))); return

    log_path = os.path.join(LOG_DIR, "apply_%s.tsv" % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(LOG_DIR, exist_ok=True)
    print("log:", log_path, "| mode:", "APPLY" if args.apply else "DRY-RUN")
    for r in rows:
        hid, old, new, comm = r["房源编号"], r["原标题"], r["新标题"], r["小区"]
        nav(hid)
        st = wait_loaded(hid, old, new)
        if st == "SKIP":
            line = "SKIP_DONE"; detail = "标题已是目标值"
        elif st != "READY":
            line = "LOAD_FAIL"; detail = "页面未加载到预期标题，跳过（未写入）"
        elif not args.apply:
            line = "DRY_OK"; detail = "校验通过，未写入"
        else:
            pt = ensure_property_type()
            if pt in ("set", "ok"):
                time.sleep(0.6)
            ensure_rules()
            if not set_title(new):
                line = "SET_FAIL"; detail = "写入后回读不一致"
            else:
                line = save(); detail = ""
        rec = "\t".join([time.strftime("%H:%M:%S"), hid, comm, line, detail, new])
        print(rec, flush=True)
        with open(log_path, "a") as f: f.write(rec + "\n")
        time.sleep(2)

if __name__ == "__main__":
    main()
