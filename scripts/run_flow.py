#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键跑完移动经纪人租房流程：登录 → 标题 → 端口取舍 → 精选推广 → 刷新今日编辑。

用法：
  python3 scripts/run_flow.py               # 全自动执行（有写入）
  python3 scripts/run_flow.py --dry-run     # 只算方案 / 只抽查，不写入
  python3 scripts/run_flow.py --skip coins  # 跳过某步，可多次：--skip touch --skip ports

退出码：
  0 全部通过
  2 登录失败（需人工介入）
  3 标题核对未通过
  4 端口复核失败（未到 40 / 房态>10 未清 / 加推未生效）
  5 今日编辑未达标
（精选推广异常只记录，不阻断流程）
"""
import csv, json, os, re, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = os.path.join(ROOT, "scripts", "eval_file.applescript")
JS_TMP = "/tmp/dsh_run_flow.js"
LOGIN_URL = "https://vip.anjuke.com/portal/login_mobile"
TARGET_PORTS = 40
TODAY = time.strftime("%Y-%m-%d")
LOGF = None


def log(msg):
    print(msg, flush=True)
    if LOGF:
        LOGF.write(msg + "\n")
        LOGF.flush()


def run(args, timeout=3600):
    """跑子脚本，逐行回显并写日志；返回 (退出码, 输出)"""
    cmd = [sys.executable] + args
    log("$ " + " ".join(["python3"] + args))
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines = []
    for line in p.stdout:
        line = line.rstrip("\n")
        print("  " + line, flush=True)
        if LOGF:
            LOGF.write("  " + line + "\n")
            LOGF.flush()
        lines.append(line)
    return p.wait(timeout=timeout), "\n".join(lines)


def js(code, timeout=20):
    with open(JS_TMP, "w") as f:
        f.write(code)
    r = subprocess.run(["osascript", EVAL, JS_TMP], capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200])
    return r.stdout.strip()


def navigate(url):
    subprocess.run(["osascript", "-e",
                    'tell application "Google Chrome" to set URL of active tab of window 1 to "%s"' % url],
                   capture_output=True, text=True)


# ---------------- 步骤 0：登录 ----------------

def step_login():
    log("\n== [0/4] 登录 ==")
    try:
        navigate(LOGIN_URL)
    except Exception as e:
        log("导航失败：%s" % e)
        return False
    t0 = time.time()
    last = ""
    while time.time() - t0 < 20:
        time.sleep(1.5)
        try:
            d = json.loads(js('(function(){return JSON.stringify({h:location.href,t:document.title});})()'))
        except Exception as e:
            last = str(e)
            continue
        href = d.get("h") or ""
        if href and "login" not in href.lower() and "vip.anjuke.com" in href:
            log("登录成功：%s（%s）" % (href, d.get("t", "")))
            return True
        last = href
    log("登录失败：20 秒内未跳出登录页（当前 %s）。请人工介入。" % (last or "未知"))
    return False


# ---------------- 数据读取 ----------------

def port_rows():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data", "promotion_stats.tsv"),
                                    encoding="utf-8-sig"), delimiter="\t"))
    return rows, [r for r in rows if r["is_port"] == "1"], \
        [r for r in rows if r["is_port"] == "1" and int(r["fangtai_days"] or 0) > 10]


def plan_rows():
    path = os.path.join(ROOT, "data", "port_allocation_40.csv")
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    return ([r["房源编号"] for r in rows if r["建议"] == "取消"],
            [r["房源编号"] for r in rows if r["建议"] == "加推"],
            [r["房源编号"] for r in rows if r["建议"] == "保留"])


# ---------------- 步骤 1：端口取舍 ----------------

def step_ports(dry):
    log("\n== [2/4] 端口推广取舍 ==")
    run(["scripts/fetch_promotion_stats.py"])
    run(["scripts/plan_port_allocation.py"])
    drop, add, keep = plan_rows()
    log("方案：取消 %d / 加推 %d / 保留 %d" % (len(drop), len(add), len(keep)))
    if dry:
        log("dry-run：不执行")
        return True
    if drop:
        run(["scripts/port_cancel.py"] + drop)
    if add:
        run(["scripts/port_add.py"] + add)

    # 复核（port_add 的结果页可能误报 UNKNOWN，以端口归属为准）
    run(["scripts/fetch_promotion_stats.py"])
    rows, ports, stale = port_rows()
    bad_add = [h for h in add if not any(r["hid"] == h for r in ports)]
    kept_port = [h for h in drop if any(r["hid"] == h for r in ports)]
    linger = [r for r in rows if r["hid"] in set(drop)]
    ok = len(ports) == TARGET_PORTS and not stale and not bad_add and not kept_port
    log("复核：端口 %d/%d，房态>10 的端口房 %d，加推未生效 %d，取消后仍占端口 %d"
        % (len(ports), TARGET_PORTS, len(stale), len(bad_add), len(kept_port)))
    if linger:
        log("提示：取消后有 %d 条仍在「推广中」（不占端口，平台侧保留自然展示）：%s"
            % (len(linger), "、".join(r["comm"] for r in linger)))
    if not ok:
        log("端口复核失败，停止后续流程。")
    return ok


def touch_exceptions():
    p = os.path.join(ROOT, "data", "touch_exceptions.txt")
    out = set()
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line and not line.startswith("#"):
                out.add(line.split()[0])
    return out


def coin_candidate_count():
    p = os.path.join(ROOT, "data", "coin_candidates.csv")
    if not os.path.exists(p):
        return 0
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    return sum(1 for r in rows if r.get("建议") == "建议")


def step_coins(dry):
    log("\n== [3/4] 精选推广 ==")
    for i in range(1, 7):
        run(["scripts/fetch_listings.py"])
        code, _ = run(["scripts/coins_plan.py"])
        if code != 0:
            log("读取「还可推广」失败，结束精选推广（不阻断后续步骤）。")
            return True
        left = coin_candidate_count()
        if left == 0:
            if i == 1:
                log("没有符合条件的候选房源，跳过。")
            break
        log("第 %d 批：候选 %d 条" % (i, left))
        code, _ = run(["scripts/coins_apply.py"] + (["--dry-run"] if dry else []))
        if dry:
            break
        if code != 0:
            log("本批下单未完成，结束精选推广（不阻断）。")
            break
    return True


# ---------------- 步骤 2：刷新今日编辑 ----------------

def step_touch(dry):
    log("\n== [4/4] 刷新今日编辑 ==")
    run(["scripts/fetch_promotion_stats.py"])
    rows, _, _ = port_rows()
    pending = [r for r in rows if not (r["last_edit"] or "").startswith(TODAY)]
    log("推广中 %d 条，非今日编辑 %d 条" % (len(rows), len(pending)))
    if not pending:
        return True
    if dry:
        for r in pending:
            log("  待刷新：%s %s（%s）" % (r["hid"], r["comm"], r["last_edit"]))
        log("dry-run：不执行")
        return True

    code, out = run(["scripts/touch_edit.py", "--apply"])
    run(["scripts/fetch_promotion_stats.py"])
    rows2, _, _ = port_rows()
    exc = touch_exceptions()
    left = [r for r in rows2 if not (r["last_edit"] or "").startswith(TODAY)]
    hard = [r for r in left if r["hid"] not in exc]
    if hard:
        log("有 %d 条未完成，自动重试一次：%s"
            % (len(hard), "、".join(r["comm"] for r in hard)))
        run(["scripts/touch_edit.py", "--apply", "--only", ",".join(r["hid"] for r in hard)])
        run(["scripts/fetch_promotion_stats.py"])
        rows2, _, _ = port_rows()
        left = [r for r in rows2 if not (r["last_edit"] or "").startswith(TODAY)]
        hard = [r for r in left if r["hid"] not in exc]
    log("复核：今日编辑 %d/%d，未完成 %d（企业库/异常跳过 %d）"
        % (len(rows2) - len(left), len(rows2), len(left), len(left) - len(hard)))
    if hard:
        for r in hard:
            log("  未完成：%s %s（%s）" % (r["hid"], r["comm"], r["last_edit"]))
        return False
    return True


# ---------------- 步骤 3：未推广标题 ----------------

def step_titles(dry):
    log("\n== [1/4] 未推广（核验成功）标题 ==")
    run(["scripts/fetch_listings.py"])
    plain = open(os.path.join(ROOT, "data", "listings.tsv")).read().strip().split("\n")[1:]
    unspread_ok = [l for l in plain
                   if l.split("\t")[0] == "unSpread" and l.split("\t")[-1] == "核验成功"]
    log("全库 %d 条；未推广且核验成功 %d 条" % (len(plain), len(unspread_ok)))
    run(["scripts/gen_titles.py"])

    if dry:
        run(["scripts/apply_titles.py", "--dry-run", "--tab", "unSpread", "--limit", "5"])
        log("dry-run：不写入")
        return True

    run(["scripts/apply_titles.py", "--apply", "--tab", "unSpread"])
    code, out = run(["scripts/apply_titles.py", "--audit", "--tab", "unSpread"])
    m = re.search(r"audit:\s*生效\s*(\d+)\s*/\s*共\s*(\d+)", out)
    okn, total = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    log("复核：标题生效 %d/%d" % (okn, total))
    return total > 0 and okn == total


def main():
    global LOGF
    dry = "--dry-run" in sys.argv
    skip = set()
    for i, a in enumerate(sys.argv):
        if a == "--skip" and i + 1 < len(sys.argv):
            skip.add(sys.argv[i + 1])

    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    LOGF = open(os.path.join(ROOT, "logs", "run_%s.log" % time.strftime("%Y%m%d_%H%M%S")), "a")
    log("run_flow %s | %s | dry-run=%s | skip=%s"
        % (time.strftime("%Y-%m-%d %H:%M:%S"), "DRY-RUN" if dry else "APPLY", dry, sorted(skip) or "-"))
    if os.environ.get("RENTHOUSE_CAFFEINATE") == "1":
        log("已启用 caffeinate：运行期间阻止显示器/系统睡眠")

    if not step_login():
        log("\n结果：登录失败，已停止。")
        return 2
    if "titles" not in skip and not step_titles(dry):
        log("\n结果：标题核对未通过，请联系人工复核。")
        return 3
    if "ports" not in skip and not step_ports(dry):
        log("\n结果：端口步骤失败，已停止。")
        return 4
    if "coins" not in skip:
        step_coins(dry)
    if "touch" not in skip and not step_touch(dry):
        log("\n结果：今日编辑未达标，已停止。")
        return 5
    log("\n结果：全部通过。" + ("（dry-run 未写入）" if dry else ""))
    return 0


def _ensure_caffeinated():
    """macOS 下自动用 caffeinate 重跑自己，防止熄屏导致页面加载超时"""
    if sys.platform != "darwin" or os.environ.get("RENTHOUSE_CAFFEINATE") == "1":
        return
    caff = "/usr/bin/caffeinate"
    if not os.path.exists(caff):
        return
    env = dict(os.environ, RENTHOUSE_CAFFEINATE="1")
    os.execve(caff, [caff, "-dimsu", sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env)


if __name__ == "__main__":
    _ensure_caffeinated()
    sys.exit(main())
