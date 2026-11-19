#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量「取消端口推广」（= 从 58+安居客 下架，释放 1 个端口）
用法: python3 scripts/port_cancel.py 4834...,4825...
只操作页面上搜到的指定房源，逐个核对后执行，每步留日志。
"""
import json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS = "/tmp/dsh_port_cancel.js"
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
    code = '''(function(){
 var e=[].slice.call(document.querySelectorAll('input')).filter(function(x){return x.placeholder==='完整编号';})[0];
 if(!e) return 'noinput';
 var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
 s.call(e,'%s'); e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true}));
 var b=[].slice.call(document.querySelectorAll('button,a,span')).filter(function(x){var t=(x.innerText||'').trim();return t==='查 询'||t==='查询';})[0];
 if(b) b.click(); return 'ok';})()''' % hid
    return js(code)


def row_state(hid):
    code = '''(function(){
 var rows=[].slice.call(document.querySelectorAll('tr')).filter(function(t){return (t.innerText||'').indexOf('%s')>-1;});
 var t=rows.length?rows[0].innerText.replace(/\\s+/g,' '):'';
 return JSON.stringify({n:rows.length,port:/普通推广/.test(t),cancelBtn:(rows.length?[].slice.call(rows[0].querySelectorAll('span')).filter(function(e){return (e.innerText||'').trim()==='取消端口推广';}).length:0)});})()''' % hid
    try:
        return json.loads(js(code))
    except Exception:
        return {}


def click_cancel():
    code = '''(function(){
 var tr=[].slice.call(document.querySelectorAll('tr')).filter(function(t){return /编号:\\d+/.test(t.innerText||'');})[0];
 if(!tr) return 'norow';
 var sp=[].slice.call(tr.querySelectorAll('span')).filter(function(e){return (e.innerText||'').trim()==='取消端口推广';})[0];
 if(!sp) return 'nobtn';
 sp.click(); return 'clicked';})()'''
    return js(code)


def click_continue():
    code = '''(function(){
 var b=[].slice.call(document.querySelectorAll('button')).filter(function(x){return (x.innerText||'').trim()==='继续下架';})[0];
 if(!b) return 'nobtn'; b.click(); return 'clicked';})()'''
    return js(code)


def has_toast():
    code = '''(function(){var t=document.body.innerText;return t.indexOf('操作成功')>-1?'ok':(document.querySelector('.ant-modal-body')?'modal':'no');})()'''
    return js(code)


def main():
    hids = [h for h in sys.argv[1:] if h]
    log = open(os.path.join(ROOT, "logs", "port_cancel_%s.tsv" % time.strftime("%Y%m%d_%H%M%S")), "a")
    nav(); time.sleep(4)
    ok = fail = 0
    for hid in hids:
        if js("(function(){return document.querySelector('input[placeholder=\"完整编号\"]')?'list':'other';})()") != "list":
            nav(); time.sleep(4)
        search(hid); time.sleep(2.5)
        st = row_state(hid)
        if st.get("n", 0) != 1 or not st.get("port"):
            print(hid, "SKIP 未找到/已不是端口推广", st, flush=True)
            log.write("\t".join([time.strftime("%H:%M:%S"), hid, "SKIP", str(st)]) + "\n")
            fail += 1
            continue
        if not st.get("cancelBtn"):
            print(hid, "SKIP 无取消按钮", flush=True)
            log.write("\t".join([time.strftime("%H:%M:%S"), hid, "NOBTN", str(st)]) + "\n")
            fail += 1
            continue
        click_cancel(); time.sleep(1.5)
        r = click_continue()
        res, state = "UNKNOWN", ""
        for _ in range(10):                     # 最多等 10s：出现「操作成功」或该房源已从推广中列表消失
            time.sleep(1.0)
            state = has_toast()
            if state == "ok" or row_state(hid).get("n", 1) == 0:
                res = "OK"
                break
        if res == "OK":
            ok += 1
        else:
            fail += 1
        nav(); time.sleep(4)          # 下架后是「下架结果」页，回列表再继续
        print(hid, res, state, flush=True)
        log.write("\t".join([time.strftime("%H:%M:%S"), hid, res, state]) + "\n")
        log.flush()
        time.sleep(2)
    print("取消完成: OK %d / 失败 %d" % (ok, fail))
    log.close()


if __name__ == "__main__":
    main()
