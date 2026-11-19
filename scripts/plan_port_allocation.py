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
    pool = [r for r in cand if f(r["fangtai_days"]) <= 10]
    pool.sort(key=lambda r: (-f(r["click_total"]), f(r["fangtai_days"])))
    add = pool[:max(0, need)]

    plan = []
    for r in rows:
        if r in drop:
            act = "取消"
        elif r in add:
            act = "加推"
        elif r["is_port"] == "1":
            act = "保留"
        else:
            act = ""
        plan.append((act, r))

    order = {"取消": 0, "加推": 1, "保留": 2, "": 3}
    plan.sort(key=lambda x: (order[x[0]], -x[1]["score"], f(x[1]["fangtai_days"])))

    with open(DST, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["建议", "房源编号", "小区", "商圈", "标题", "累计点击", "今日点击", "房态天数", "质量分", "综合分", "当前端口"])
        for act, r in plan:
            if act == "":
                continue
            w.writerow([act, r["hid"], r["comm"], r["sq"], r["title"], r["click_total"],
                        r["click_today"], r["fangtai_days"], r["quality"], r["score"],
                        "是" if r["is_port"] == "1" else "否"])

    keep = sum(1 for a, _ in plan if a == "保留")
    print("端口分布：保留 %d + 加推 %d = %d（取消 %d）" % (keep, len(add), keep + len(add), len(drop)))
    for label, group in (("取消", drop), ("加推", add)):
        print("--", label)
        for r in group:
            print("   %2s次 房态%2s天 分%2s  %s | %s" % (r["click_total"], r["fangtai_days"], r["score"], r["comm"], r["title"][:30]))
    print("saved", DST)


if __name__ == "__main__":
    main()
