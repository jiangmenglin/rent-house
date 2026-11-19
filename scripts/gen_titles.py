#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按既定规则生成 58/安居客 标题：
   无中介月付可短租(8字) + 空格 + 4~6 个地标词，整条正好 30 字
   - 不写小区名、房型、面积、楼层、价格
   - 地标 = 地铁站 / 商圈 / 火车站客运站 / 高校 / 写字楼产业园 / 医院
   - 同一小区的房源**共用一条标题**；不同小区之间尽量不重复（不强制）
   - 地标来源：优先「地图周边 POI」（scripts/map_poi.py，高德），没有 key 或取不到时
     退回「原标题词 + 商圈 + 手写词表」的老逻辑
   输入 data/listings.tsv，输出 data/titles.csv
"""
import argparse, csv, itertools, os, re, sys
from collections import Counter, defaultdict

import map_poi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = "无中介月付可短租"

# 明显不是地标的词（房源描述、卖点、联系人话术等）
JUNK = re.compile(r"押|元|平|室|厅|中介|月付|短租|看房|实图|实价|随时|修改|大家|赶快|绝佳|拉瑟|出租|主卧|次卧|独卫|带卫|小卧|阳台|电梯|精装|单间|合租|房|价|拎包|卫浴|环境|咨询|入住|家电|采光|超市|商场|套|直租|小姐姐|欢迎|贸易|看|租|医院|保健院|卫生|诊所|门诊|妇幼|^[0-9.]+$")
BAD = {"星耀","星河","一架","西部","来就租","价格合适","单身房","直租无中","小区环境优美","欢迎咨询","小姐姐带看","拎包入住","独立卫浴","家电齐全","采光好","套二","地铁商场超市医院","贸易学","近地铁","国际","物业管理规范","锦西润园全都有","超线公园","双水","物流园","桃溪","医学院","东立国际","金府国际","首创光合成","商人大厦","融锦城","花牌坊都有","融锦城昭觉寺南路","人民北路金牛万达","龙湖撒谎高层","任命开发考虑","龙骨商城","龙湖商城","人们北路","高层","名创优品"}
NORM = {"伊藤华洋堂":"伊藤洋华堂","龙湖西晟天街":"龙湖西宸天街","九里提":"九里堤","机头桥":"机投桥","富森美家":"富森美","茶店子站":"茶店子","火车北":"火车北站","地铁九里提站":"九里堤地铁"}
# 可用于补 "地铁" 后缀的站点
STATIONS = set("""犀浦 天河路 百草路 白果林 蜀汉路东 一品天下 茶店子客运站 羊犀立交 中医大省医院 通惠门 宽窄巷子 人民公园
天府广场 春熙路 骡马市 文殊院 太升南路 市二医院 玉双路 双桥路 万年场 槐树店 来龙 十陵 西河
动物园 昭觉寺南路 驷马桥 李家沱 前锋路 红星桥 建设北路 电子科大 八里庄 二仙桥 理工大学 崔家店 双店路 迎晖路 成都东客站
大观 狮子山 四川师大 琉璃场 三瓦窑 火车南站 神仙树 高朋大道 太平园 武侯大道 龙爪堰 东坡路 文化宫 金沙博物馆 花照壁
西南交大 九里堤 北站西二路 火车北站 升仙湖 韦家碾 五块石 洞子口 王贾桥 沙河源 赛云台 高升桥 红牌楼 衣冠庙 省体育馆 倪家桥
桐梓林 高新 金融城 孵化园 锦城广场 世纪城 中坝 蔡桥 成都西站 清江西路 西南财大 草堂北路 青羊宫""".split())

# 商圈 -> 该片区真实地标（用于补足字数与搜索覆盖）
SUP = {
 "草堂":["杜甫草堂","青羊宫","浣花溪","送仙桥","青华路","草堂北路","青羊上街","省骨科医院"],
 "草市街":["文殊院","骡马市","太升南路","北大街","城隍庙","天府广场","春熙路","盐市口"],
 "静居寺":["塔子山公园","狮子山","川师大","东湖公园","东光小区","沙河","成龙路"],
 "沙河源":["沙河源","洞子口","王贾桥","五块石","九里堤","韦家碾","火车北站"],
 "梁家巷":["火车北站","荷花池","人民北路","文殊院","城隍庙","金牛万达"],
 "府南新区":["一品天下","蜀汉路东","金沙遗址","金沙","蜀汉路"],
 "高升桥":["高升桥","武侯祠","锦里","双楠","红牌楼","少陵路"],
 "顺城街":["顺城街","天府广场","春熙路","盐市口","骡马市","太升南路"],
 "簇桥":["簇桥","武侯大道","太平园","双楠","金花","川藏立交"],
 "建设路":["建设路","电子科大","东郊记忆","二仙桥","建设北路","SM广场","印象城"],
 "天府长城":["高新","世纪城","南延线","环球中心","锦城湖"],
 "海椒市":["海椒市","牛市口","东大路","攀成钢","东大街","火车东站","沙河","东湖公园","锦华路"],
 "一品天下":["一品天下","羊犀立交","茶店子","金沙遗址","蜀汉路东","金牛宾馆","金沙"],
 "东光小区":["东湖公园","成仁路","三官堂","锦华路"],
 "宝光寺":["桂湖","新都","宝光寺","成都医学院","新都老城","石油大学","桂湖公园"],
 "三河":["植物园","保利198","熊猫基地","三河场","五龙山"],
 "三圣乡":["三圣乡","幸福梅林","白鹭湾湿地","成龙大道","川师大","洪河","绿地468"],
 "高家庄":["高家庄","茶店子","迎宾大道","金牛宾馆","华侨城","欢乐谷"],
 "动物园":["昭觉寺","熊猫大道","驷马桥","青龙场","富森美","宜家","青龙广场","韦家碾"],
 "内双楠":["少陵路","双楠","红牌楼","高升桥","伊藤洋华堂","清水河"],
 "外双楠":["双楠","武侯大道","太平园","清水河","机投桥"],
 "五大花园":["龙爪堰","东坡路","光华村","清水河","省妇幼","龙湖金楠天街","金雁大厦","青羊万达","光华大道","苏坡","西单","武侯大道"],
 "石油大学":["成都医学院","三河场","新都","马超西路","七一国际广场","宝光寺"],
 "五块石":["火车北站","荷花池","洞子口","王贾桥","九里堤"],
 "蜀汉路":["蜀汉路东","白果林","一品天下","茶店子","中医附院"],
 "金沙":["金沙遗址","金沙博物馆","一品天下","羊犀立交"],
 "茶店子":["羊犀立交","一品天下","金沙","迎宾大道"],
 "贝森":["清江西路","光华村","西单","培风","苏坡","优品道","光华大道","贝森路","西南财大"],
 "营门口":["茶店子","抚琴","蜀汉路","沙湾","茶店子客运站","西区医院"],
 "草金立交":["武侯大道","太平园","机投桥","草金路"],
 "驷马桥":["火车北站","昭觉寺","动物园","府青路","荷花池"],
 "红牌楼":["太平园","高升桥","双楠","武侯大道"],
 "川音":["四川音乐学院","九眼桥","磨子桥","新南门","川大","合江亭","水井坊","东门大桥","望江楼","四川大学"],
 "望江路":["四川大学","望江楼","九眼桥","磨子桥"],
 "国宾":["茶店子","迎宾大道","金牛宾馆","欢乐谷","华侨城","高家庄"],
 "新都新城区":["石油大学","成都医学院","新都","马超西路","七一国际广场","三河场"],
 "新都老城区":["宝光寺","桂湖","新都","石油大学"],
 "中医附院":["中医大省医院","抚琴","白果林","通惠门","宽窄巷子"],
 "抚琴小区":["抚琴","白果林","蜀汉路东","中医附院","抚琴西路","青羊小区","金琴路","西安南路"],
 "二仙桥":["八里庄","理工大学","东郊记忆","建设路"],
 "八里小区":["八里庄","二仙桥","建设路","东郊记忆"],
 "青龙场":["昭觉寺","动物园","熊猫大道","龙潭","北湖公园","青龙广场"],
 "犀浦":["犀浦","天河路","百草路","西南交大犀浦校区","西华大学"],
 "九里堤":["西南交大","交大路","沙湾","花照壁"],
 "交大路":["西南交大","九里堤","沙湾","花照壁"],
 "外光华":["光华村","西南财大","清江西路","贝森"],
 "万家湾":["光华大道","蔡桥","非遗博览园","苏坡"],
 "石人":["石人小区","白果林","抚琴","石人南路"],
 "火车东站":["成都东站","迎晖路","塔子山公园"],
 "金牛万达":["火车北站","人民北路","梁家巷"],
 "崔家店":["理工大学","二仙桥","建设路"],
 "荷花池":["火车北站","梁家巷","人民北路"],
 "府青路":["驷马桥","建设路","八里庄"],
 "清水河":["清水河","光华村","龙爪堰","东坡路","双楠","清水河公园","机投桥"],
 "武侯祠大街":["武侯祠","锦里","衣冠庙","省体育馆","华西坝","浆洗街","洗面桥","高升桥","武侯祠大街"],
}

def load_overrides():
    """data/title_overrides.csv：小区,标题；用于地图取不到词/取词不准时的人工兜底"""
    p = os.path.join(ROOT, "data", "title_overrides.csv")
    out = {}
    if os.path.exists(p):
        for row in csv.DictReader(open(p, encoding="utf-8-sig")):
            c = (row.get("小区") or "").strip()
            t = (row.get("标题") or "").strip()
            if c and t:
                if len(t) != 30:
                    print("OVERRIDE_LEN", c, len(t), file=sys.stderr)
                out[c] = t
    return out


def clean(t):
    t = t.strip("。，,、|:：;； .").replace("地铁站","地铁").replace("地铁口","地铁")
    return NORM.get(t, t)

def comm_short(c):
    return re.sub(r"[（(].*?[)）]", "", c).replace("成都市","").strip()

def toks(title, comm):
    out = []
    for raw in re.split(r"[\s。，,、|]+", title):
        t = clean(raw)
        if not (2 <= len(t) <= 9) or JUNK.search(t) or t == comm or t in out or t in BAD:
            continue
        out.append(t)
    return out

def base(t):
    return t.replace("地铁","").replace("号线","").replace("站","")

def _compose(row, pois):
    """给一组候选 POI，组合出所有 30 字方案（按分数降序）"""
    C = comm_short(row["comm"]); cands = []
    for p in pois:
        w, cat, dist = p.get("word"), p.get("cat"), p.get("dist") or 9999
        if not w or len(w) < 2 or w in BAD or w == C or not cat:
            continue
        if any(x[0] == w for x in cands):
            continue
        wgt = map_poi.poi_weight(cat, p.get("type") or "", w, dist)
        cands.append((w, wgt, base(w), cat))
    sq = row["sq"]
    if sq and sq != C and not any(x[0] == sq or x[2] == base(sq) for x in cands):
        cands.append((sq, 2.5, base(sq), "sq"))
    cands.sort(key=lambda x: -x[1])
    cands = cands[:16]

    order = {t: i for i, (t, _, _, _) in enumerate(cands)}
    res = []
    for k in range(3, 8):
        for comb in itertools.combinations(cands, k):
            if len({b for _, _, b, _ in comb}) < k: continue
            if sum(len(t) for t, _, _, _ in comb) + k != 22: continue
            cats = Counter(c for _, _, _, c in comb)
            if cats.get("subway", 0) > 2 or cats.get("hospital", 0) > 1 or any(v > 2 for v in cats.values()): continue
            words = sorted([t for t, _, _, _ in comb], key=lambda x: order[x])
            score = sum(w for _, w, _, _ in comb) + 0.3 * k
            res.append((score, " ".join([PRE] + words)))
    res.sort(key=lambda x: -x[0])
    return [t for _, t in res]


def build_map(row, data):
    """1 公里内优先；凑不满再用 1.5 公里内的词"""
    pois = map_poi.prepare(data or {})
    near = [p for p in pois if (p.get("dist") or 9999) <= map_poi.TIER_NEAR]
    sols = _compose(row, near)
    if sols:
        return sols
    return _compose(row, pois)


def build(row):
    C = comm_short(row["comm"]); cands = []
    def add(t, w):
        if not t or t == C or t in BAD: return
        if re.search(r"医院|妇幼|卫生院|诊所|门诊", t): return
        if any(x == t for x, _, _ in cands): return
        cands.append((t, w, base(t)))
        if t in STATIONS and "地铁" not in t:
            v = t + "地铁"
            if not any(x == v for x, _, _ in cands): cands.append((v, w - 0.5, base(t)))
    for t in toks(row["title"], C):
        add(t, 6 if ("地铁" in t or "号线" in t) else 3)
    add(row["sq"], 2)
    for t in SUP.get(row["sq"], []): add(t, 1)
    order = {t: i for i, (t, _, _) in enumerate(cands)}
    res = []
    for k in range(3, 8):
        for comb in itertools.combinations(cands, k):
            if len({b for _, _, b in comb}) < k: continue
            if sum(len(t) for t, _, _ in comb) + k != 22: continue
            words = sorted([t for t, _, _ in comb], key=lambda x: order[x])
            score = sum(w for _, w, _ in comb) + 0.2 * k
            res.append((score, " ".join([PRE] + words)))
    res.sort(key=lambda x: -x[0])
    return [t for _, t in res]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-map", action="store_true", help="不用地图，走旧的地标词表逻辑")
    ap.add_argument("--refresh-map", action="store_true", help="忽略缓存，重新请求地图 POI")
    ap.add_argument("--limit", type=int, default=0, help="最多处理多少个小区（调试/控配额）")
    args = ap.parse_args()

    src = os.path.join(ROOT, "data", "listings.tsv")
    rows = list(csv.DictReader(open(src), delimiter="\t"))
    overrides = load_overrides()
    use_map = (not args.no_map) and map_poi.available()
    if not args.no_map and not use_map:
        print("未配置高德 key（AMAP_KEY / data/amap_key.txt），本次退回旧词表逻辑", file=sys.stderr)
    print("标题地标来源:", "地图 POI" if use_map else "旧地标词表")
    # 同一小区复用同一条标题；used 记录“标题 -> 小区”，只用于跨小区尽量避开重复
    used, by_comm, out = {}, {}, []
    map_ok = map_fallback = 0
    # 第一遍：每个小区定一条标题（同小区共用）
    for r in rows:
        C = r["comm"]
        if C in by_comm:
            continue
        if C in overrides:
            by_comm[C] = overrides[C]
            used[overrides[C]] = C
            continue
        if args.limit and len(by_comm) >= args.limit:
            break
        sols = []
        tried_map = False
        if use_map:
            tried_map = True
            try:
                data = map_poi.collect(C, district=r["dis"], refresh=args.refresh_map)
                sols = build_map(r, data)
                map_ok += bool(sols)
            except Exception as e:
                print("MAP_FAIL", C, str(e)[:80], file=sys.stderr)
        if not sols:
            sols = build(r)
            if tried_map:
                map_fallback += 1
        if not sols:
            continue
        t = next((x for x in sols if x not in used), sols[0])   # 跨小区重复只是降级容忍
        by_comm[C] = t
        used[t] = C
    # 第二遍：按原顺序输出；小区没解的行跳过
    for r in rows:
        t = by_comm.get(r["comm"])
        if not t:
            print("NO_SOLUTION", r["hid"], r["comm"], file=sys.stderr)
            continue
        out.append([r["status"], r["hid"], r["comm"], r["dis"], r["sq"], r["price"], r["title"], t, r.get("verify","")])

    dst = os.path.join(ROOT, "data", "titles.csv")
    with open(dst, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["状态","房源编号","小区","区域","商圈","月租","原标题","新标题","核验状态","新标题字数"])
        for o in out: w.writerow(o + [len(o[-2])])
    print("saved", dst, len(out), "rows", "| 人工覆盖:", len(overrides))
    bad = [o for o in out if len(o[7]) != 30]
    print("非30字:", len(bad), "| 小区数:", len(by_comm), "不同标题数:", len(used),
          "| 同小区共用标题的房源:", len(out) - len(by_comm),
          "| 未推广核验成功:", sum(1 for o in out if o[0]=="unSpread" and o[8]=="核验成功"),
          "| 地图模式小区:", map_ok, "回退:", map_fallback)

if __name__ == "__main__":
    main()
