#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「精选推广」候选 data/coin_candidates.csv

选房顺序：
  1) 未推广 + 核验成功 + 标题已是 30 字标准格式（优先）
  2) 若未推广候选为 0：从「推广中 · 普通推广（占端口）」里挑核验成功、标题达标、
     且当前不在精选推广中的房源

只读，不下单。下单参数：单房源独立预算、每日 30 房产币、投放 2 天、单批 ≤20 套。
"""
import csv, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS_TMP = "/tmp/dsh_coins_eval.js"
URL = "https://vip.anjuke.com/threenets/mix/business/new-choice/zf/58/manage-list__sl"
MAX_PER_BATCH = 20
PRE = "无中介月付可短租"


def js(code, timeout=25):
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


def quota():
    navigate(URL)
    time.sleep(8)
    txt = js('(function(){return (document.body.innerText||"").replace(/\\s+/g," ");})()')
    m = re.search(r"还可推广\s*(\d+)", txt)
    return int(m.group(1)) if m else None


def featured_ids():
    """抓「进行中」精选列表里的房源编号（分页）"""
    ids, seen = [], set()
    for page in range(1, 9):
        if page > 1:
            ok = js("""(function(){
  var lis=[].slice.call(document.querySelectorAll('.ant-pagination li'));
  for(var i=0;i<lis.length;i++){ if((lis[i].innerText||'').trim()==='%d'){ lis[i].click(); return 'ok'; } }
  return 'no';})()""" % page)
            if ok != "ok":
                break
            time.sleep(3)
        txt = js('(function(){return document.body.innerText||"";})()')
        found = re.findall(r"房源编号[:：]\s*(\d+)", txt)
        new = [h for h in found if h not in seen]
        if not new:
            break
        ids.extend(new)
        seen.update(new)
    return seen


def exceptions():
    p = os.path.join(ROOT, "data", "coin_exceptions.txt")
    out = set()
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#"):
                out.add(line.split()[0])
    return out


def targets():
    return {r["房源编号"]: r["新标题"]
            for r in csv.DictReader(open(os.path.join(ROOT, "data", "titles.csv"), encoding="utf-8-sig"))}


def main():
    try:
        q = quota()
    except Exception as e:
        print("READ_FAIL:", e)
        return 1
    if q is None:
        print("READ_FAIL: 页面上没有找到「还可推广」")
        return 1

    exc = exceptions()
    tgt = targets()

    def titled(r):
        t = (r.get("title") or "").strip()
        return t.startswith(PRE) and len(t) == 30 and t == (tgt.get(r["hid"]) or "").strip()

    # 1) 未推广优先
    primary = []
    for r in csv.DictReader(open(os.path.join(ROOT, "data", "listings.tsv")), delimiter="\t"):
        if r["status"] == "unSpread" and r["verify"] == "核验成功" and r["hid"] not in exc and titled(r):
            primary.append(r)
    primary.sort(key=lambda r: r["hid"], reverse=True)

    source = "未推广"
    cand = primary
    if not cand:
        # 2) 回退：推广中的普通推广（占端口），且不在精选推广中
        fids = featured_ids()
        stats = list(csv.DictReader(open(os.path.join(ROOT, "data", "promotion_stats.tsv")),
                                    delimiter="\t"))
        cand = [r for r in stats
                if r["is_port"] == "1" and r["verify"] == "核验成功"
                and r["hid"] not in fids and r["hid"] not in exc and titled(r)]
        cand.sort(key=lambda r: (-int(r["click_total"] or 0), int(r["fangtai_days"] or 999)))
        source = "推广中普通推广"

    cand = cand[:max(0, q)]
    path = os.path.join(ROOT, "data", "coin_candidates.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["建议", "房源编号", "小区", "标题", "核验状态", "来源"])
        for i, r in enumerate(cand):
            w.writerow(["建议" if i < MAX_PER_BATCH else "备选", r["hid"], r["comm"],
                        r["title"], r["verify"], source])
    print("还可推广: %s | 候选: %s（来源：%s）| 本次建议: %s（单批上限 %d）"
          % (q, len(cand), source, min(len(cand), MAX_PER_BATCH), MAX_PER_BATCH))
    print("saved", path)
    for r in cand[:MAX_PER_BATCH]:
        print("  ", r["hid"], r["comm"], "|", r["title"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
