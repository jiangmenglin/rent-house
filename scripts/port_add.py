#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量「加推端口」：把指定房源上架到 58+安居客，普通推广占 1 个端口
用法: python3 scripts/port_add.py 4837...,4803...
"""
import json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_port_add.js"
LIST_URL = "https://vip.anjuke.com/zufang/main/zufang/subpages/allHouse"


def js(code):
    with open(JS, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS], capture_output=True, text=True)
    return r.stdout.strip()


def nav(url=LIST_URL):
    subprocess.run(["osascript", "-e",
                    'tell application "Google Chrome" to set URL of active tab of window 1 to "%s"' % url],
                   capture_output=True, text=True)


def search(hid):
    return js('''(function(){
 var e=[].slice.call(document.querySelectorAll('input')).filter(function(x){return x.placeholder==='完整编号';})[0];
 if(!e) return 'noinput';
 var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
 s.call(e,'%s'); e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true}));
 var b=[].slice.call(document.querySelectorAll('button,a,span')).filter(function(x){var t=(x.innerText||'').trim();return t==='查 询'||t==='查询';})[0];
 if(b) b.click(); return 'ok';})()''' % hid)


def open_port():
    return js('''(function(){
 var tr=[].slice.call(document.querySelectorAll('tr')).filter(function(t){return /编号:\\d+/.test(t.innerText||'');})[0];
 if(!tr) return 'norow';
 var cell=tr.querySelectorAll('td')[5];
 var sp=[].slice.call(cell.querySelectorAll('span')).filter(function(e){return (e.innerText||'').trim()==='端口';})[0];
 if(sp){sp.click();return 'clicked';}
 var jt=[].slice.call(tr.querySelectorAll('li,span')).filter(function(e){
   var t=(e.innerText||'').trim(); return t==='加推端口'||t==='加推';})[0];
 if(jt){jt.click();return 'clicked_jt';}
 return 'noport:'+cell.innerText.replace(/\\s+/g,' ').slice(0,40);})()''')


def select_and_check():
    """勾选房源行 + 核对推广方式为普通推广、平台 58+安居客"""
    js("(function(){var c=[].slice.call(document.querySelectorAll('input.ant-checkbox-input'));if(c.length)c[c.length-1].click();})()")
    time.sleep(1.5)
    return json.loads(js('''(function(){
 var t=document.body.innerText.replace(/\\s+/g,' ');
 var i=t.indexOf('您已选择');
 var b=[].slice.call(document.querySelectorAll('button')).filter(function(x){return x.innerText.trim()==='确认上架';})[0];
 var radios=[].slice.call(document.querySelectorAll('input.ant-radio-input')).map(function(e){return {v:e.value,checked:e.checked};});
 return JSON.stringify({sel:i>0?t.slice(i,i+22):'',disabled:b?b.disabled:true,radios:radios,platform:/58\\+安居客/.test(t)});})()'''))


def confirm():
    return js("(function(){var b=[].slice.call(document.querySelectorAll('button')).filter(function(x){return x.innerText.trim()==='确认上架';})[0];if(!b)return 'nobtn';b.click();return 'clicked';})()")


def result_text():
    return js("(function(){var t=document.body.innerText.replace(/\\s+/g,' ');return t;})()")



def switch_tab(name):
    return js('''(function(){
 var els=[].slice.call(document.querySelectorAll('div,span,a,li')).filter(function(e){
   var t=(e.innerText||'').trim();
   return t.indexOf(%s)===0 && e.children.length<=1;});
 if(!els.length) return 'no';
 els[0].click(); return 'ok';})()''' % repr(name))


def row_state(hid):
    return js("(function(){var tr=[].slice.call(document.querySelectorAll('tr')).filter(function(t){return (t.innerText||'').indexOf('%s')>-1;})[0];return tr?(/普通推广/.test(tr.innerText)?'alreadyspread':'ok'):'norow';})()" % hid)


def main():
    hids = [h for h in sys.argv[1:] if h]
    log = open(os.path.join(ROOT, "logs", "port_add_%s.tsv" % time.strftime("%Y%m%d_%H%M%S")), "a")
    ok = fail = 0
    for hid in hids:
        nav(); time.sleep(4.5)
        search(hid); time.sleep(2.5)
        st = row_state(hid)
        if st == "norow":
            if switch_tab("未推广") == "ok":
                time.sleep(3)
                search(hid); time.sleep(2.5)
                st = row_state(hid)
        if st != "ok":
            print(hid, "SKIP", st, flush=True)
            log.write("\t".join([time.strftime("%H:%M:%S"), hid, "SKIP", st]) + "\n")
            fail += 1
            continue
        r = open_port(); time.sleep(2.5)
        if r not in ("clicked", "clicked_jt"):
            print(hid, "FAIL open", r, flush=True)
            log.write("\t".join([time.strftime("%H:%M:%S"), hid, "OPEN_FAIL", r]) + "\n")
            fail += 1
            continue
        info = select_and_check()
        if info.get("disabled") or info.get("sel", "").count("1 个端口") == 0 or not info.get("platform"):
            print(hid, "FAIL check", info, flush=True)
            log.write("\t".join([time.strftime("%H:%M:%S"), hid, "CHECK_FAIL", json.dumps(info, ensure_ascii=False)]) + "\n")
            fail += 1
            continue
        c = confirm(); time.sleep(4.5)
        res = result_text()
        good = ("操作成功" in res or "上架成功" in res) and ("失败" not in res)
        print(hid, "OK" if good else "UNKNOWN", res[-80:], flush=True)
        log.write("\t".join([time.strftime("%H:%M:%S"), hid, "OK" if good else "UNKNOWN", res[-80:]]) + "\n")
        log.flush()
        ok += good
        fail += (not good)
        time.sleep(2)
    print("加推完成: OK %d / 失败 %d" % (ok, fail))
    log.close()


if __name__ == "__main__":
    main()
