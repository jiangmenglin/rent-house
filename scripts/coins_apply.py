#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 data/coin_candidates.csv 批量下单「精选推广」：单房源独立预算、30 房产币/天、投放 2 天。

用法：
  python3 scripts/coins_apply.py --dry-run   # 打开设置页、填好参数，但不点「立即推广」
  python3 scripts/coins_apply.py             # 正式下单（会消耗房产币）

前置：先跑 coins_plan.py 生成候选；Chrome 已登录后台。
"""
import csv, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS_TMP = "/tmp/dsh_coins_apply.js"
MANAGE = "https://vip.anjuke.com/threenets/mix/business/new-choice/zf/58/manage-list__sl"
SET = ("https://vip.anjuke.com/threenets/mix/business/new-choice/all-set/zf/allSet__sl?houseIds=%s")
BUDGET, DAYS = 30, 2
BATCH = 20


def js(code, timeout=30):
    with open(JS_TMP, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS_TMP], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200])
    return r.stdout.strip()


def navigate(url):
    subprocess.run(["osascript", "-e",
                    'tell application "Google Chrome" to set URL of active tab of window 1 to "%s"' % url],
                   capture_output=True, text=True)


def wait_until(expr, timeout=45):
    """轮询等待页面条件成立（expr 为 JS 布尔表达式）"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if js("(function(){try{return !!(" + expr + ");}catch(e){return false;}})()") == "true":
                return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def body_text():
    return js('(function(){return (document.body.innerText||"").replace(/\\s+/g," ");})()')


def promo_counts():
    """返回 (推广中, 还可推广)"""
    t = body_text()
    a = re.search(r"推广中\s*(\d+)", t)
    b = re.search(r"还可推广\s*(\d+)", t)
    return (int(a.group(1)) if a else None, int(b.group(1)) if b else None)


def set_input(selector_js, value):
    return js('''(function(){
  var e=%s;
  if(!e) return 'noinput';
  var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
  s.call(e, %s);
  e.dispatchEvent(new Event('input',{bubbles:true}));
  e.dispatchEvent(new Event('change',{bubbles:true}));
  e.dispatchEvent(new Event('blur',{bubbles:true}));
  return e.value;})()''' % (selector_js, json.dumps(str(value))))


def fill_form():
    out = {}
    out["radio"] = js('''(function(){
  var rs=[].slice.call(document.querySelectorAll('input[type=radio]'));
  for(var i=0;i<rs.length;i++){var l=rs[i].closest('label');
    if(l&&/单房源独立预算/.test(l.innerText||'')){if(!rs[i].checked)rs[i].click();return rs[i].checked;}}
  return 'notfound';})()''')
    time.sleep(1.2)
    out["budget"] = set_input('document.querySelector(\'input[placeholder^="可设置"]\')', BUDGET)
    time.sleep(0.8)
    out["days"] = set_input("document.querySelector('input.ant-input-number-input')", DAYS)
    time.sleep(0.8)
    total = 0
    for _ in range(3):                      # 勾选后页面会重渲染，多轮补勾
        n = js('''(function(){
  var n=0,boxes=[].slice.call(document.querySelectorAll('input[type=checkbox]'));
  boxes.forEach(function(cb){var l=cb.closest('label');
    var t=l?(l.innerText||''):'';
    if(/安居客|58平台/.test(t) && !/协议|承诺/.test(t) && !cb.checked){cb.click();n++;}});
  return n;})()''')
        total += int(n or 0)
        time.sleep(1.0)
        if not n:
            break
    out["platforms"] = total
    time.sleep(0.8)
    out["agree"] = js('''(function(){
  var boxes=[].slice.call(document.querySelectorAll('input[type=checkbox]'));
  for(var i=0;i<boxes.length;i++){var l=boxes[i].closest('label');
    var p=boxes[i].parentElement;
    var t=((l&&l.innerText)||(p&&p.innerText)||'');
    if(/精选推广服务协议|我承诺/.test(t)){if(!boxes[i].checked){boxes[i].click();}return boxes[i].checked;}}
  return 'notfound';})()''')
    time.sleep(0.8)
    return out


def submit():
    r = js('''(function(){
  var b=[].slice.call(document.querySelectorAll('button')).filter(function(x){
    return (x.innerText||'').trim()==='立即推广';})[0];
  if(!b) return 'nobtn'; b.click(); return 'clicked';})()''')
    time.sleep(4)
    # 可能的确认弹窗
    js('''(function(){
  var b=[].slice.call(document.querySelectorAll('.ant-modal button, .ant-modal-footer button')).filter(function(x){
    var t=(x.innerText||'').trim(); return t==='确认'||t==='确定'||t==='立即推广';})[0];
  if(b) b.click(); return 1;})()''')
    time.sleep(4)
    return r



def detect_unpromotable():
    """页面上标「不可推广」的房源（其平台勾选框为 disabled）"""
    raw = js("""(function(){
  var out=[];
  [].slice.call(document.querySelectorAll('input[type=checkbox]')).forEach(function(cb){
    var l=cb.closest('label'); var t=l?(l.innerText||''):'';
    if(!/安居客|58平台/.test(t)) return;
    if(!cb.disabled) return;
    var n=cb, hops=0;
    while(n && hops<10 && !/编号[:：]\\d+/.test(n.innerText||'')){n=n.parentElement;hops++;}
    var m=n && (n.innerText||'').match(/编号[:：](\\d+)/);
    if(m) out.push(m[1]);
  });
  var uniq={}; out.forEach(function(h){uniq[h]=1;});
  return JSON.stringify(Object.keys(uniq));})()""")
    try:
        return json.loads(raw)
    except Exception:
        return []


def add_exceptions(hids):
    if not hids:
        return
    p = os.path.join(ROOT, "data", "coin_exceptions.txt")
    old = set()
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#"):
                old.add(line.split()[0])
    with open(p, "a") as f:
        for h in hids:
            if h not in old:
                f.write("%s\t不可推广\n" % h)
                old.add(h)


def main():
    dry = "--dry-run" in sys.argv
    src = os.path.join(ROOT, "data", "coin_candidates.csv")
    if not os.path.exists(src):
        print("没有候选文件，先跑 coins_plan.py"); return 1
    rows = [r for r in csv.DictReader(open(src, encoding="utf-8-sig")) if r["建议"] == "建议"][:BATCH]
    if not rows:
        print("候选为空，无需下单"); return 0
    ids = ",".join(r["房源编号"] for r in rows)

    navigate(MANAGE)
    wait_until("document.body.innerText.indexOf('还可推广')>=0")
    time.sleep(1)
    before = promo_counts()

    navigate(SET % ids)
    ok = wait_until("document.querySelector('input[placeholder^=\"可设置\"]')")
    time.sleep(2)
    if not ok:
        print("设置页未加载出表单，放弃本次下单"); return 1

    bal = js("(function(){var t=(document.body.innerText||'').replace(/\\s+/g,' ');var m=t.match(/账户可用余额\\s*([\\d.]+)/);return m?m[1]:'';})()")
    try:
        affordable = int(float(bal) // (BUDGET * DAYS)) if bal else None
    except Exception:
        affordable = None
    if affordable is not None:
        print("账户余额:", bal, "| 可负担:", affordable, "条")
        if affordable <= 0:
            print("余额不足，跳过精选推广"); return 1
        if affordable < len(rows):
            ids_list = ids.split(",")[:affordable]
            rows = rows[:affordable]
            ids = ",".join(ids_list)
            navigate(SET % ids)
            wait_until("document.querySelector('input[placeholder^=\"可设置\"]')")
            time.sleep(2)
            print("按余额裁剪为", len(rows), "条")

    bad = detect_unpromotable()
    if bad:
        add_exceptions(bad)
        keep = [h for h in ids.split(",") if h not in bad]
        print("发现不可推广 %d 条，已记入 data/coin_exceptions.txt 并从本批移除：%s"
              % (len(bad), ",".join(bad)))
        if not keep:
            print("本批全部不可推广，跳过下单"); return 1
        ids = ",".join(keep)
        navigate(SET % ids)
        wait_until("document.querySelector('input[placeholder^=\"可设置\"]')")
        time.sleep(2)
        rows = [r for r in rows if r["房源编号"] in set(keep)]

    filled = fill_form()
    chk = js('''(function(){
  var boxes=[].slice.call(document.querySelectorAll('input[type=checkbox]'));
  var pf=boxes.filter(function(cb){var l=cb.closest('label');
    return l && /安居客|58平台/.test(l.innerText||'');});
  var agree=boxes.filter(function(cb){var l=cb.closest('label');
    return l && /精选推广服务协议|我承诺/.test(l.innerText||'');});
  var budget=document.querySelector('input[placeholder^="可设置"]');
  var days=document.querySelector('input.ant-input-number-input');
  return JSON.stringify({platforms:pf.length, checked:pf.filter(function(c){return c.checked;}).length,
    agree:agree.length?agree[0].checked:null, budget:budget?budget.value:null, days:days?days.value:null});})()''')
    info = json.loads(chk)
    promotable = info["checked"] // 2
    print("参数:", filled, "| 回读:", chk, "| 房源数:", len(rows),
          "| 可推广:", promotable, "| 下单前(推广中,还可推广):", before)
    if promotable == 0:
        print("没有可推广的房源（可能有房源显示「不可推广」），本次不下单"); return 1
    if dry:
        txt = body_text()
        print("dry-run：已填好未提交 | 页面提示:", txt[:80])
        return 0

    submit()
    wait_until("document.body.innerText.indexOf('成功')>=0 || document.body.innerText.indexOf('推广中')>=0", timeout=30)
    time.sleep(2)
    txt = body_text()
    ok = bool(re.search(r"成功|已提交|推广中", txt))
    navigate(MANAGE)
    wait_until("document.body.innerText.indexOf('还可推广')>=0")
    time.sleep(1)
    after = promo_counts()
    print("下单后(推广中,还可推广):", after, "| 页面:", txt[:120])
    if before[0] is not None and after[0] is not None:
        print("推广中变化:", after[0] - before[0], "| 预期:", promotable)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
