#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读「58推广 → 精选推广」的还可推广数量，并从未推广房源里挑出候选，输出 data/coin_candidates.csv

候选条件（同时满足）：
  1) status = unSpread
  2) verify = 核验成功
  3) 线上标题 == data/titles.csv 里的目标标题（已编辑过）

只读，不下单。下单参数固定：单房源独立预算、每日 30 房产币、投放 2 天、最多 20 套/次。
"""
import csv, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS_TMP = "/tmp/dsh_coins_eval.js"
URL = "https://vip.anjuke.com/threenets/mix/business/new-choice/zf/58/manage-list__sl"
MAX_PER_BATCH = 20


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


def exceptions():
    p = os.path.join(ROOT, "data", "coin_exceptions.txt")
    out = set()
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#"):
                out.add(line.split()[0])
    return out


def candidates():
    exc = exceptions()
    targets = {}
    for r in csv.DictReader(open(os.path.join(ROOT, "data", "titles.csv"), encoding="utf-8-sig")):
        targets[r["房源编号"]] = r["新标题"]
    out = []
    for r in csv.DictReader(open(os.path.join(ROOT, "data", "listings.tsv")), delimiter="\t"):
        if r["status"] != "unSpread" or r["verify"] != "核验成功" or r["hid"] in exc:
            continue
        if targets.get(r["hid"]) and (r["title"] or "").strip() == targets[r["hid"]].strip():
            out.append(r)
    out.sort(key=lambda r: r["hid"], reverse=True)
    return out


def main():
    try:
        q = quota()
    except Exception as e:
        print("READ_FAIL:", e)
        return 1
    if q is None:
        print("READ_FAIL: 页面上没有找到「还可推广」")
        return 1

    cand = candidates()[:max(0, q)]
    path = os.path.join(ROOT, "data", "coin_candidates.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["建议", "房源编号", "小区", "标题", "核验状态"])
        for i, r in enumerate(cand):
            w.writerow(["建议" if i < MAX_PER_BATCH else "备选", r["hid"], r["comm"], r["title"], r["verify"]])
    print("还可推广: %s | 候选: %s | 本次建议: %s（单批上限 %d）"
          % (q, len(cand), min(len(cand), MAX_PER_BATCH), MAX_PER_BATCH))
    print("saved", path)
    for r in cand[:MAX_PER_BATCH]:
        print("  ", r["hid"], r["comm"], "|", r["title"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
