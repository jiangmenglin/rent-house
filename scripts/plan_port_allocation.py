#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按「点击 + 房态天数」给 40 个端口名额做取舍，输出 data/port_allocation_40.csv

规则（2026-11-17 更新）：
  1) 硬规则：端口房「房态天数 > 10」必须取消端口推广；
  2) 腾出的名额（含套餐空闲端口）从「非端口、且房态 ≤ 10 天」的推广中房源里补；
  3) 补位排序：累计点击高优先 → 房态天数小优先；
  4) 最终端口总数固定 40（普通推广消耗 1 个端口/条）。

输入 data/promotion_stats.tsv（fetch_promotion_stats.py 生成）
"""
import csv, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "promotion_stats.tsv")
DST = os.path.join(ROOT, "data", "port_allocation_40.csv")
TARGET = 40
MARGIN = 3


def f(x):
    return int(x or 0)


def score(r):
    d, c = f(r["fangtai_days"]), f(r["click_total"])
    fresh = 3 if d < 7 else (1 if d < 15 else 0)
    return c * 2 + fresh


def main():
    rows = list(csv.DictReader(open(SRC), delimiter="\t"))
    for r in rows:
        r["score"] = score(r)

    port = [r for r in rows if r["is_port"] == "1"]
    cand = [r for r in rows if r["is_port"] == "0"]
    # 1) 房态 > 10 天的端口房必须取消
    drop = [r for r in port if f(r["fangtai_days"]) > 10]
    keep = [r for r in port if f(r["fangtai_days"]) <= 10]
    # 2) 需要补的名额 = 40 - 剩余端口房
    need = TARGET - len(keep)
    # 3) 优先从未推广（核验成功、标题已 30 字）里补
    un = []
    up = os.path.join(ROOT, "data", "unspread_stats.tsv")
    if os.path.exists(up):
        un = list(csv.DictReader(open(up), delimiter="\t"))
    pool_un = [r for r in un
               if r.get("verify") == "核验成功"
               and f(r.get("fangtai_days")) <= 10
               and (r.get("title") or "").startswith("无中介月付可短租")
               and len(r.get("title") or "") == 30]
    pool_un.sort(key=lambda r: (f(r["fangtai_days"]), r["hid"]))
    add_un = pool_un[:max(0, need)]
    # 4) 不够再从推广中（非端口、房态≤10，含精选）里按点击补
    pool = [r for r in cand if f(r["fangtai_days"]) <= 10]
    pool.sort(key=lambda r: (-f(r["click_total"]), f(r["fangtai_days"])))
    add_sp = pool[:max(0, need - len(add_un))]
    add = add_un + add_sp

    plan = []
    for r in rows:
        if r in drop:
            act = "取消"
        elif r in add_sp:
            act = "加推"
        elif r["is_port"] == "1":
            act = "保留"
        else:
            act = ""
        plan.append((act, r, "推广中"))

    for r in add_un:
        plan.append(("加推", r, "未推广"))

    order = {"取消": 0, "加推": 1, "保留": 2, "": 3}
    plan.sort(key=lambda x: (order[x[0]], x[2] != "未推广", -f(x[1].get("score") or 0), f(x[1]["fangtai_days"])))

    with open(DST, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["建议", "房源编号", "小区", "商圈", "标题", "累计点击", "今日点击",
                    "房态天数", "质量分", "综合分", "当前端口", "来源"])
        for act, r, src in plan:
            if act == "":
                continue
            w.writerow([act, r["hid"], r["comm"], r["sq"], r["title"], r.get("click_total", 0),
                        r.get("click_today", 0), r["fangtai_days"], r.get("quality", ""), r.get("score", 0),
                        "是" if r.get("is_port") == "1" else "否", src])

    keep_n = sum(1 for a, _, _ in plan if a == "保留")
    print("端口分布：保留 %d + 加推 %d = %d（取消 %d）｜加推中未推广 %d、推广中 %d"
          % (keep_n, len(add), keep_n + len(add), len(drop), len(add_un), len(add_sp)))
    for label, group in (("取消", [(r, "推广中") for r in drop]),
                         ("加推", [(r, s) for r, s in [(x[1], x[2]) for x in plan if x[0] == "加推"]])):
        print("--", label)
        for r, src in group:
            print("   [%s] 房态%2s天  %s | %s" % (src, r["fangtai_days"], r["comm"], (r.get("title") or "")[:30]))
    print("saved", DST)


if __name__ == "__main__":
    main()
