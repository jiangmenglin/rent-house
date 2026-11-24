#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「推广中」且今天没编辑过的房源，打开编辑页 → 不改内容直接保存，刷新为「今日编辑」

用法：
  python3 scripts/touch_edit.py --dry-run --limit 3
  python3 scripts/touch_edit.py --apply --limit 30

数据源：data/promotion_stats.tsv（fetch_promotion_stats.py 生成，含 last_edit / title）
"""
import argparse, csv, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_touch_eval.js"
TODAY = time.strftime("%Y-%m-%d")


def js(code):
    with open(JS, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS], capture_output=True, text=True)
    return r.stdout.strip()


def load_exceptions():
    p = os.path.join(ROOT, "data", "touch_exceptions.txt")
    out = set()
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#"):
                out.add(line.split()[0])
    return out


def nav(hid):
    url = ("https://vip.anjuke.com/zufang/main/zufang/rent/rent-house?houseId=%s&from=hugList" % hid)
    subprocess.run(["osascript", "-e",
                    'tell application "Google Chrome" to set URL of active tab of window 1 to "%s"' % url],
                   capture_output=True, text=True)


def state(hid):
    s = js('(function(){var e=document.querySelector(\'input[maxlength]\');'
           'return JSON.stringify({h:location.href.indexOf("%s")>-1,'
           'v:e&&e.maxLength===30?e.value.trim():null});})()' % hid)
    try:
        return json.loads(s)
    except Exception:
        return {}


def wait_loaded(hid, title, timeout=35):
    ok = 0
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = state(hid)
        if d.get("h") and d.get("v") == title:
            ok += 1
            if ok >= 2:
                return True
        else:
            ok = 0
        time.sleep(1.0)
    return False


def ensure_rules():
    js('''(function(){
 var boxes=[].slice.call(document.querySelectorAll('input[type=checkbox]'));var hit=null;
 boxes.forEach(function(cb){var n=cb,txt='';for(var k=0;k<4&&n;k++){n=n.parentElement;if(n&&n.innerText&&n.innerText.length<200)txt=n.innerText;}
   if(/发布规则|承诺发布真实房源/.test(txt||''))hit=cb;});
 if(!hit)return 'notfound';if(!hit.checked)hit.click();return hit.checked?'checked':'unchecked';})()''')
    time.sleep(0.8)


def save():
    """点保存 -> 确认标价 -> 面积偏差则「使用系统面积」再存一次"""
    for attempt in range(2):
        js('(function(){var b=[].slice.call(document.querySelectorAll("button")).filter(function(x){return (x.innerText||"").trim()==="保存房源";})[0];if(b)b.click();return 1;})()')
        time.sleep(2)
        js('(function(){var b=[].slice.call(document.querySelectorAll("button")).filter(function(x){return (x.innerText||"").trim()==="继续保存";})[0];if(b)b.click();return 1;})()')
        t0 = time.time()
        while time.time() - t0 < 20:
            r = js('(function(){var t=document.body.innerText;return t.indexOf("保存成功")>-1?"OK":(t.indexOf("保存失败")>-1?"FAIL":"wait");})()')
            if r == "OK":
                return "OK"
            if r == "FAIL":
                return "FAIL"
            m = js('(function(){var m=document.querySelector(".ant-modal-body");return m?m.innerText.slice(0,160):"";})()')
            if "偏差较大" in m or "纠偏" in m:
                use = js('(function(){var b=[].slice.call(document.querySelectorAll(".ant-modal button")).filter(function(x){return (x.innerText||"").trim()==="使用系统面积";})[0];if(!b)return "nobtn";b.click();return "clicked";})()')
                if use == "clicked":
                    time.sleep(2.5)
                    break
                return "BLOCKED_AREA"
            time.sleep(1)
        else:
            return "UNKNOWN"
    return "UNKNOWN"



def ensure_property_type():
    """物业类型为空时选「普通住宅」，否则平台保存不生效"""
    return js('''(function(){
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--include-today", action="store_true")
    args = ap.parse_args()

    src = os.path.join(ROOT, "data", "promotion_stats.tsv")
    rows = list(csv.DictReader(open(src), delimiter="\t"))
    if not args.include_today:
        rows = [r for r in rows if not (r["last_edit"] or "").startswith(TODAY)]
    exc = load_exceptions()
    before = len(rows)
    rows = [r for r in rows if r["hid"] not in exc]
    if before != len(rows):
        print("跳过企业库/异常房源：%d 条" % (before - len(rows)))
    if args.only:
        keep = set(args.only.split(","))
        rows = [r for r in rows if r["hid"] in keep]
    if args.limit:
        rows = rows[:args.limit]
    print("待处理:", len(rows), "| 今天:", TODAY, "| 模式:", "APPLY" if args.apply else "DRY-RUN")

    log_path = os.path.join(ROOT, "logs", "touch_edit_%s.tsv" % time.strftime("%Y%m%d_%H%M%S"))
    ok = fail = skip = 0
    for r in rows:
        hid, title, comm = r["hid"], r["title"], r["comm"]
        nav(hid)
        if not wait_loaded(hid, title):
            line = "LOAD_FAIL"
            fail += 1
        elif not args.apply:
            line = "DRY_OK"
            ok += 1
        else:
            pt = ensure_property_type()
            if pt in ("set", "ok"):
                time.sleep(0.6)
            ensure_rules()
            res = save()
            line = res
            if res == "OK":
                ok += 1
            else:
                fail += 1
        rec = "\t".join([time.strftime("%H:%M:%S"), hid, comm, line, r["last_edit"], title])
        print(rec, flush=True)
        with open(log_path, "a") as f:
            f.write(rec + "\n")
        time.sleep(2)
    print("完成: OK %d / 失败 %d / 共 %d" % (ok, fail, len(rows)))
    print("log:", log_path)


if __name__ == "__main__":
    main()
