#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按地图取周边地标（高德 Web 服务），供 gen_titles.py 生成「纯地标」标题。

- 地理编码：小区名 / 小区地址 -> lng,lat
- 周边检索：地铁站、火车站、医院、高校、商场、写字楼
- 所有结果按「小区」落盘缓存到 data/map_cache/<小区>.json，重复跑不再请求

Key 读取顺序：环境变量 AMAP_KEY > data/amap_key.txt
没有 key 时 available() 返回 False，gen_titles.py 自动退回旧的地标词表逻辑。
"""
import json, os, re, socket, time, urllib.parse, urllib.request

# 本机 IPv6 不通时，urllib 会先连 IPv6 并挂到超时；这里强制走 IPv4
_orig_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_ipv4(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _getaddrinfo_ipv4

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data", "map_cache")
AMAP = "https://restapi.amap.com/v3"

# 类别 -> (高德 POI 类型码, 搜索半径, 权重)
# 先取 1 公里内，凑不满再放宽到 1.5 公里；医院一律不进标题
CATS = {
    "subway":   ("150500", 1500, 5.0),   # 地铁站
    "railway":  ("150200", 1500, 3.0),   # 火车站
    "college":  ("141200", 1500, 3.0),   # 学校（按名称只留大学/学院）
    "mall":     ("060100", 1500, 2.5),   # 商场
}
TIER_NEAR = 1000                          # 第一档半径；不够再用 1500

ABBR = {
    "西南交通大学": "西南交大", "电子科技大学": "电子科大", "西南财经大学": "西南财大",
    "四川大学": "川大", "四川师范大学": "川师大", "成都理工大学": "成都理工",
    "西南石油大学": "西南石油大学", "成都医学院": "成都医学院", "四川音乐学院": "四川音乐学院",
}
# 高校名称里没有这些词的，多半是中小学/培训机构，丢掉
COLLEGE_HINT = re.compile(r"大学|学院|学校")
HOSPITAL_TRIM = re.compile(r"^(成都市|四川省|成都|四川)")
HOSPITAL_SUFFIX = re.compile(r"[-－]?(分院|分院区|门诊部|门急诊|门诊楼|急诊科|住院部|住院楼|综合楼|医疗楼|体检部|行政楼|办公区|药房|外科|内科|妇科|儿科|口腔科?|眼科|骨科|耳鼻喉科?|皮肤科|中医科|康复科|理疗科|检验科|放射科|手术室|发热门诊|[0-9一二]期)$")
RAILWAY_NOISE = re.compile(r"站台|候车|出口|入口|广场|公交")
RAILWAY_MAIN = re.compile(r"^成都(东|南|西|北)?站$")
# 大医院 / 弱医院 判定（高德 type 里带「三级甲等医院/综合医院/卫生院」，名称也能辅助）
BIG_HOSP = re.compile(r"三级|三甲|人民医院|中心医院|附属|妇幼|总医院|军区|省立")
WEAK_HOSP = re.compile(r"卫生院|社区卫生|卫生服务|诊所|门诊部")
# 商场只留真正能当地标的：购物中心类型，或名字里带这些字样
MALL_OK = re.compile(r"广场|天街|百货|奥特莱斯|奥莱")
MALL_BAD = re.compile(r"(店|门店|专柜|超市)$")
MALL_TRIM = re.compile(r"(购物中心|商城|[A-Za-z]?馆|\d+座|\d+栋|\d+号楼|[A-Za-z]区|\d+期)$")
OFFICE_TRIM = re.compile(r"(写字楼|\d+座|\d+栋|\d+号楼)$")


def _key():
    k = os.environ.get("AMAP_KEY", "").strip()
    if k:
        return k
    for fn in ("amap_key.txt", "amap.txt"):
        p = os.path.join(ROOT, "data", fn)
        if os.path.exists(p):
            return open(p).read().strip()
    return ""


def available():
    return bool(_key())


_LAST = [0.0]


def _throttle():
    gap = 0.25                      # 免费 key QPS 较低，逐个请求留间隔
    wait = gap - (time.time() - _LAST[0])
    if wait > 0:
        time.sleep(wait)
    _LAST[0] = time.time()


def _get(path, params):
    _throttle()
    params = dict(params, key=_key())
    url = "%s/%s?%s" % (AMAP, path, urllib.parse.urlencode(params))
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if attempt == 2:
                raise RuntimeError("amap request failed: %s" % e)
            time.sleep(1.5)


def _cache_path(name):
    safe = re.sub(r"[^\w\u4e00-\u9fa5-]", "_", name)
    return os.path.join(CACHE_DIR, safe + ".json")


def geocode(name, address="", district=""):
    """按「成都+区+小区名」→「成都+小区名」→「成都+地址」依次尝试，并校验区县。

    返回 (lng, lat, 命中方式) 或 None。区县不匹配的结果直接丢弃（防止同名小区串到别的区）。
    """
    tries = []
    if district:
        tries.append(("成都市" + district + name, district))
    tries.append(("成都市" + name, district))
    if address:
        tries.append(("成都市" + address, district))
    for q, want in tries:
        d = _get("geocode/geo", {"address": q, "city": "成都"})
        if d.get("status") != "1" or not d.get("geocodes"):
            continue
        g = d["geocodes"][0]
        loc = g.get("location", "")
        if "," not in loc:
            continue
        got = (g.get("district") or "").strip()
        if want and got and want not in got:
            continue                       # 区县对不上，换下一个写法
        lng, lat = loc.split(",")
        return float(lng), float(lat), q
    return None


def around(lng, lat, cat):
    typ, radius, _ = CATS[cat]
    d = _get("place/around", {"location": "%s,%s" % (lng, lat), "radius": radius,
                              "types": typ, "offset": 25, "page": 1, "extensions": "all"})
    out = []
    for p in d.get("pois", []) or []:
        dist = p.get("distance") or "99999"
        try:
            dist = float(dist)
        except ValueError:
            dist = 99999.0
        out.append({"name": (p.get("name") or "").strip(), "type": p.get("type", ""),
                    "dist": dist, "address": p.get("address") or "",
                    "tag": p.get("tag") or "", "biz": p.get("biz_ext") or {}})
    return sorted(out, key=lambda x: x["dist"])


HOSP_BAD = re.compile(r"建设中|在建|规划|停业|未开业")
MALL_BADWORD = re.compile(r"日用品|建材|批发|农贸|菜市|五金|家居|家具|市场")


HOSP_WORD = re.compile(r"医院|保健院|卫生院|诊所|门诊|妇幼")


def accept(cat, name, typ):
    """这条 POI 能不能进标题"""
    if cat in ("office", "hospital"):
        return False
    if HOSP_WORD.search(name):
        return False
    if cat == "hospital":
        if HOSP_BAD.search(name):
            return False
        if WEAK_HOSP.search(typ) or WEAK_HOSP.search(name):
            return False
        return bool(BIG_HOSP.search(typ) or BIG_HOSP.search(name))
    if cat == "mall":
        if MALL_BAD.search(name) or MALL_BADWORD.search(name):
            return False
        return ("购物中心" in typ) or bool(MALL_OK.search(name))
    return True


def prepare(data):
    """把缓存里的 POI 过滤 + 规范成标题词（改规则后不用重新请求地图）"""
    out, seen = [], set()
    for p in data.get("pois", []):
        if p.get("error"):
            continue
        cat, name, typ = p.get("cat"), p.get("name") or "", p.get("type") or ""
        if not cat or not accept(cat, name, typ):
            continue
        w = normalize(cat, name)
        if not w or w == data.get("community"):
            continue
        if (cat, w) in seen:
            continue
        seen.add((cat, w))
        out.append({"cat": cat, "name": name, "type": typ, "dist": p.get("dist"),
                    "word": w})
    out.sort(key=lambda x: x.get("dist") or 9999)
    return out


def poi_weight(cat, typ, name, dist):
    """地标打分：类型基础分 - 距离；医院额外「2km 内优先大医院」"""
    w = CATS[cat][2] - min(dist, 5000) / 1000.0
    if cat == "hospital":
        if BIG_HOSP.search(typ) or BIG_HOSP.search(name):
            w += 3.0                       # 三甲/人民医院/附属医院 优先
        if WEAK_HOSP.search(typ) or WEAK_HOSP.search(name):
            w -= 1.2                       # 卫生院/门诊部 降级
    elif cat == "mall" and "购物中心" in typ:
        w += 0.3
    return w


def normalize(cat, name):
    """把 POI 名称变成标题里能用的短词；返回 None 表示不适合"""
    n = name.strip()
    n = re.sub(r"\(.*?\)|（.*?）", "", n)
    n = n.replace("·", "").replace("•", "").replace("・", "")   # 平台保存会吃掉这类分隔符
    n = n.strip()
    if cat == "subway":
        n = re.sub(r"站$", "", n)
        return n + "地铁" if 2 <= len(n) <= 5 else None
    if cat == "railway":
        if RAILWAY_NOISE.search(n) or not RAILWAY_MAIN.match(n):
            return None
        return n
    if cat == "hospital":
        if not re.search(r"医院|保健院|卫生院", n):
            return None
        # 「四川省人民医院成华医院」这类分院：保留「省/市」前缀更好认
        m = re.match(r"^(四川省|成都市)(.+)$", n)
        n = HOSPITAL_SUFFIX.sub("", m.group(2) if m else HOSPITAL_TRIM.sub("", n))
        if m and n.startswith("人民医院"):
            n = ("省" if m.group(1) == "四川省" else "市") + n
        return n if 2 <= len(n) <= 9 else None
    if cat == "college":
        if re.search(r"小学|中学|初中|高中|幼儿园|托育|培训|老年大学|党校|学校|专修|自修|进修|成人|职业|技师|技工|职校|继续教育|网络教育|函授|夜大|职工大学|广播电视大学|开放大学", n):
            return None
        if not re.search(r"大学|学院", n):
            return None
        n = ABBR.get(n, n)
        return n if 2 <= len(n) <= 8 else None
    if cat == "mall":
        n = re.sub(r"(?<=.)成都(?=.)", "", n)        # 龙湖成都金楠天街 → 龙湖金楠天街（首字保留，如成都339）
        n2 = MALL_TRIM.sub("", n)
        return n2 if 2 <= len(n2) <= 8 else None
    if cat == "office":
        if re.search(r"小区|公寓|花园|苑|宿舍|住宅", n):
            return None
        n = OFFICE_TRIM.sub("", n)
        return n if 2 <= len(n) <= 8 else None
    return None


def collect(community, address="", district="", refresh=False):
    """取一个小区的地图地标，带缓存。返回 {"lng","lat","pois":[{cat,name,dist,word}]}"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = _cache_path(community)
    if os.path.exists(path) and not refresh:
        try:
            return json.load(open(path))
        except Exception:
            pass
    if not available():
        raise RuntimeError("未配置高德 key：设置环境变量 AMAP_KEY 或写入 data/amap_key.txt")

    loc = geocode(community, address, district)
    if not loc:
        # 失败不落缓存，避免 key 配好后被错误结果卡住
        return {"community": community, "lng": None, "lat": None, "pois": [], "error": "geocode_failed"}

    lng, lat, hit = loc
    pois = []
    for cat in CATS:
        try:
            for p in around(lng, lat, cat):
                w = normalize(cat, p["name"])
                if not w or w == community:
                    continue
                typ = p.get("type", "")
                if cat == "office":
                    continue                                  # 写字楼不进标题
                if cat == "hospital":
                    if WEAK_HOSP.search(typ) or WEAK_HOSP.search(p["name"]):
                        continue                              # 卫生院/社区/诊所/门诊 一律不要
                    if not (BIG_HOSP.search(typ) or BIG_HOSP.search(p["name"])):
                        continue                              # 只保留知名大医院
                if cat == "mall":
                    if MALL_BAD.search(p["name"]):
                        continue
                    if "购物中心" not in typ and not MALL_OK.search(p["name"]):
                        continue
                pois.append({"cat": cat, "name": p["name"], "type": p.get("type", ""),
                             "dist": round(p["dist"]), "word": w})
        except Exception as e:
            pois.append({"cat": cat, "error": str(e)[:80]})

    seen, uniq = set(), []
    for p in pois:                       # 同一地标只留最近的一条
        if p.get("error"):
            continue
        k = (p["cat"], p["word"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(p)
    data = {"community": community, "lng": lng, "lat": lat, "hit": hit, "pois": uniq}
    json.dump(data, open(path, "w"), ensure_ascii=False, indent=1)
    return data


if __name__ == "__main__":
    import sys
    if not available():
        print("未配置高德 key：设置 AMAP_KEY 或写入 data/amap_key.txt", file=sys.stderr)
        sys.exit(1)
    for c in sys.argv[1:]:
        d = collect(c)
        print(c, d.get("lng"), d.get("lat"), len(d.get("pois", [])))
        for p in d.get("pois", [])[:20]:
            print("   ", p.get("cat"), p.get("word"), p.get("dist"))
