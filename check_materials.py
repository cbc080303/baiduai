# -*- coding: utf-8 -*-
"""比赛材料交付一致性检查器：把所有机械可判的约束一次跑完，输出问题清单。

判定范围（都是能一锤定音的）：
  1. 章节编号：材料包 / 附件清单的「## 中文数字、」必须从 1 起连续且不重复
  2. 版本号：正文标题里的版本与文末「版本：vX.Y」一致；清单首页版本行与变更节最后一节一致
  3. 作品描述四档：按材料包自述口径（去空白字符数）实测，且与文里写的「实测 N 字」一致、不超上限
  4. 零外链：对外 5 个页面不得引用外部资源（允许 a 标签指向自己站点）
  5. 两个包：可解压、项数、逐项与磁盘一致、必含项在、内部策略文档与 pyc 不在
  6. 智能体可装：按包里真实布局跑一遍安装脚本（POSIX 真跑，Windows 脚本查探测逻辑）
  7. 数字审计：audit_numbers.py 退出码 0
  8. 提交五项齐套：链接页 / 名称 / 描述 / 封面图 / 附件包 都在

用法：python check_materials.py
退出码：0 全过；1 有问题（逐条列在最后）
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

PROBLEMS = []
CN = "一二三四五六七八九十"


def cn2int(s):
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + CN.index(s[1]) + 1
    if s.endswith("十"):
        return (CN.index(s[0]) + 1) * 10
    if "十" in s:
        a, b = s.split("十")
        return (CN.index(a) + 1) * 10 + (CN.index(b) + 1)
    return CN.index(s) + 1


def ok(name, detail=""):
    print("OK   %-30s %s" % (name, detail))


def bad(name, detail):
    print("FAIL %-30s %s" % (name, detail))
    PROBLEMS.append("%s：%s" % (name, detail))


def read(p):
    return io.open(p, encoding="utf-8", errors="replace").read()


# ---------------------------------------------------------------- 1 章节编号
def check_sections(path):
    heads = re.findall(r"^## ([一二三四五六七八九十]+)、", read(path), re.M)
    nums = [cn2int(h) for h in heads]
    name = "章节编号 %s" % os.path.basename(path)
    if nums != list(range(1, len(nums) + 1)):
        dup = [n for n in set(nums) if nums.count(n) > 1]
        bad(name, "序列 %s（重复：%s）" % (nums, dup or "无"))
        return
    ok(name, "%d 节连续：1..%d" % (len(nums), nums[-1]))


# ---------------------------------------------------------------- 2 版本号
def check_version(pkg, manifest=False):
    t = read(pkg)
    name = "版本号 %s" % os.path.basename(pkg)
    if manifest:
        # 清单的版本写在首页引用行（> … 版本 vX.Y），标题里不带版本
        m2 = re.search(r"版本 v(\d+\.\d+)（", t)
        if not m2:
            bad(name, "首页没有「版本 vX.Y」")
            return
        line_ver = m2.group(1)
        last = re.findall(r"^## [一二三四五六七八九十]+、v(\d+\.\d+) 变更", t, re.M)[-1]
        if line_ver != last:
            bad(name, "首页版本 v%s ≠ 末节变更 v%s" % (line_ver, last))
            return
        ok(name, "首页版本行 v%s = 末节变更 v%s" % (line_ver, last))
        return
    m = re.search(r"^# (.+?)（v(\d+\.\d+)）", t, re.M)
    if not m:
        bad(name, "标题里没有 vX.Y")
        return
    title_ver = m.group(2)
    m2 = re.search(r"^版本：v(\d+\.\d+)（", t, re.M)
    cur = None
    if not m2:
        bad(name, "找不到版本行")
        return
    line_ver = m2.group(1)
    if title_ver != line_ver:
        bad(name, "标题 v%s ≠ 版本行 v%s" % (title_ver, line_ver))
        return
    ok(name, "标题 / 版本行 统一为 v%s" % line_ver)


# ---------------------------------------------------------------- 3 作品描述
def check_desc(pkg, limits=(500, 300, 200, 100)):
    t = read(pkg)
    name = "作品描述四档"
    blocks = re.split(r"^### 定版 ([ABCD])", t, flags=re.M)[1:]
    got = {}
    for tag, seg in zip(blocks[0::2], blocks[1::2]):
        seg = re.split(r"\n#{2,3} ", seg)[0]   # 先截断到下一个标题，否则会把后面节里的引用块算进来
        body = "\n".join(l[2:] if l.startswith("> ") else (" " if l.strip() == ">" else "")
                         for l in seg.split("\n"))
        n = len(re.sub(r"\s", "", body))
        got[tag] = n
    if len(got) != 4:
        bad(name, "只找到 %d 档" % len(got))
        return
    for i, tag in enumerate("ABCD"):
        m = re.search(r"### 定版 %s[^\n]*实测 (\d+) 字，余 (\d+)" % tag, t)
        if not m:
            bad(name, "定版 %s 那行没写实测字数" % tag)
            continue
        claim, rest = int(m.group(1)), int(m.group(2))
        if claim != got[tag]:
            bad(name, "定版 %s 写实测 %d 字，实算 %d 字" % (tag, claim, got[tag]))
        elif rest != limits[i] - claim:
            bad(name, "定版 %s 余量写 %d，应为 %d" % (tag, rest, limits[i] - claim))
        elif got[tag] > limits[i]:
            bad(name, "定版 %s 超上限（%d > %d）" % (tag, got[tag], limits[i]))
        else:
            ok("定版 %s 字数" % tag, "%d 字 / 上限 %d，余 %d" % (claim, limits[i], rest))


# ---------------------------------------------------------------- 4 零外链
def check_zero_external():
    pat = re.compile(r'(?:<(?:script|link|img|iframe|source|video|audio)\b[^>]*?'
                     r'(?:src|href)\s*=\s*["\']https?://)|@import\s+url\(\s*["\']?https?://', re.I)
    bad_any = False
    for f in ("use.html", "index.html", "workbench.html", "print-ruler.html", "share.html"):
        if not os.path.exists(f):
            bad("零外链 %s" % f, "文件不存在")
            bad_any = True
            continue
        hits = pat.findall(read(f))
        if hits:
            bad("零外链 %s" % f, "发现 %d 处外部资源引用" % len(hits))
            bad_any = True
    if not bad_any:
        ok("零外链 5 个页面", "无外部 script/link/img/iframe/@import")


# ---------------------------------------------------------------- 5 两个包
PRIVATE = ("传智杯优化方案", "参赛提交材料包", "工作文档", "试点记录表", "重复阈值标定")
MUST_SUBMIT = ("workbench.html", "index.html", "use.html", "share.html", "链接清单.md",
               "00_附件清单.md", "qc_tools.py", "会议待办质检器_质检报告.md")
MUST_AGENT = ("meeting-todo-qc/.claude-plugin/plugin.json", "meeting-todo-qc/QUICKSTART.md",
              "meeting-todo-qc/skills/meeting-todo-qc/scripts/qc.py",
              "meeting-todo-qc/workbench/质检工作台.html")


def check_zip(path, must, forbid_private=True, disk_prefix=""):
    name = "包 %s" % path
    if not os.path.exists(path):
        bad(name, "不存在")
        return None
    z = zipfile.ZipFile(path)
    names = z.namelist()
    if z.testzip() is not None:
        bad(name, "testzip 报出损坏项")
    diff = [n for n in names
            if not os.path.exists(disk_prefix + n) or z.read(n) != open(disk_prefix + n, "rb").read()]
    if diff:
        bad(name, "与磁盘不一致 %d 项：%s" % (len(diff), diff[:4]))
    pyc = [n for n in names if n.endswith(".pyc") or "__pycache__" in n]
    if pyc:
        bad(name, "含 Python 缓存 %d 项：%s" % (len(pyc), pyc[:3]))
    priv = [n for n in names if forbid_private and any(k in n for k in PRIVATE)]
    if priv:
        bad(name, "含内部策略文档 %d 项：%s" % (len(priv), priv[:3]))
    miss = [n for n in must if n not in names]
    if miss:
        bad(name, "缺必含项：%s" % miss)
    if not (diff or pyc or priv or miss) and z.testzip() is None:
        ok(name, "%d 项 / %d 字节 / 解压 %d 字节 / 逐项与磁盘一致" % (
            len(names), os.path.getsize(path), sum(i.file_size for i in z.infolist())))
    return names


# ---------------------------------------------------------------- 6 智能体可装
def check_agent_install():
    """按包里的真实布局跑一遍安装脚本（POSIX 真跑）。"""
    name = "智能体可装（POSIX 真跑）"
    tmp = tempfile.mkdtemp()
    pkg = zipfile.ZipFile("会议待办质检_智能体包.zip")
    pkg.extractall(tmp)
    fake_home = os.path.join(tmp, "home")
    inst = os.path.join(fake_home, ".local/share/qianfan-desktop-app/qianfan_desk_xdg/inst1/data/plugins/user")
    os.makedirs(inst)
    env = dict(os.environ, HOME=fake_home, USERPROFILE=fake_home)
    script = os.path.join(tmp, "meeting-todo-qc", "install_dumate.sh")
    if not os.path.exists(script):
        bad(name, "包里没有 install_dumate.sh")
        return
    p = subprocess.run(["sh", script], cwd=os.path.dirname(script), env=env,
                       capture_output=True, text=True, timeout=120)
    target = os.path.join(inst, "meeting-todo-qc", ".claude-plugin", "plugin.json")
    if os.path.exists(target):
        ok(name, "按包内布局安装成功，目标出现 plugin.json")
    else:
        bad(name, "安装失败（退出码 %d）：%s" % (p.returncode, (p.stdout + p.stderr).strip()[:160]))

    bat = os.path.join(tmp, "meeting-todo-qc", "install_dumate_windows.bat")
    txt = io.open(bat, encoding="utf-8", errors="replace").read() if os.path.exists(bat) else ""
    has_probe = ".claude-plugin" in txt and "SRC=%~dp0" in txt and "xcopy" in txt.lower()
    if has_probe:
        ok("Windows 安装脚本", "先在当前目录探测 plugin.json，再回退子目录")
    else:
        bad("Windows 安装脚本", "只认 %~dp0meeting-todo-qc，按包内布局（顶层就是插件目录）会找不到")
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- 7 数字审计
def check_audit():
    name = "数字审计"
    p = subprocess.run([sys.executable, "audit_numbers.py"], capture_output=True, text=True)
    tail = [l for l in p.stdout.split("\n") if "严格文件" in l or "自动历史" in l]
    if p.returncode == 0:
        ok(name, "；".join(t.strip() for t in tail)[:120])
    else:
        bad(name, "退出码 %d：%s" % (p.returncode, "\n".join(
            l for l in p.stdout.split("\n") if l.startswith("    L"))[:200]))


# ---------------------------------------------------------------- 8 提交五项
def check_deliverables():
    name = "提交五项齐套"
    need = [
        ("作品链接页", "share.html"),
        ("评委入口", "use.html"),
        ("在线演示", "index.html"),
        ("完整工作台", "workbench.html"),
        ("项目封面图", "作品封面_会议待办质检器_1920x1072.png"),
        ("提交附件包", "会议待办质检器_提交附件包.zip"),
        ("智能体包", "会议待办质检_智能体包.zip"),
        ("附件清单", "00_附件清单.md"),
        ("材料包", "参赛提交材料包.md"),
    ]
    miss = [n for n, f in need if not os.path.exists(f)]
    if miss:
        bad(name, "缺：%s" % miss)
    else:
        ok(name, "%d 件都在（名称与描述见材料包二、三节）" % len(need))


# ---------------------------------------------------------------- 9 入口页项数
def check_pkg_items_in_pages():
    """入口页写死「N 项」时最容易滞后（90→91 就发生过），直接与实际包项数比。"""
    name = "入口页包项数"
    if not os.path.exists("会议待办质检器_提交附件包.zip"):
        bad(name, "提交包不存在")
        return
    z = zipfile.ZipFile("会议待办质检器_提交附件包.zip")
    n = len(z.infolist())
    z.close()
    problems = []
    # share.html 的提交包卡片 tag 与 desc 都带项数；页面里还有智能体包自己的「15 项」，不能整页抓
    spots = [
        ("share.html", r'class="tag">(\d+) 项<'),
        ("share.html", r'(\d+) 项：报告、语料'),
        ("链接清单.md", r"提交附件包（推荐）\s*\|\s*(\d+) 项"),
    ]
    for f, pat in spots:
        if not os.path.exists(f):
            problems.append("%s 不存在" % f)
            continue
        got = sorted({int(x) for x in re.findall(pat, read(f))})
        if got != [n]:
            problems.append("%s（%s）写 %s 项，实际 %d 项" % (f, pat[:18], got, n))
    if problems:
        bad(name, "；".join(problems))
    else:
        ok(name, "share.html 与 链接清单.md 均写 %d 项" % n)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    check_sections("参赛提交材料包.md")
    check_sections("00_附件清单.md")
    check_version("参赛提交材料包.md")
    check_version("00_附件清单.md", manifest=True)
    check_desc("参赛提交材料包.md")
    check_zero_external()
    check_zip("会议待办质检器_提交附件包.zip", MUST_SUBMIT)
    check_zip("会议待办质检_智能体包.zip", MUST_AGENT, disk_prefix="agent-src/")
    check_agent_install()
    check_audit()
    check_deliverables()
    check_pkg_items_in_pages()

    print()
    if PROBLEMS:
        print("共 %d 处问题：" % len(PROBLEMS))
        for i, p in enumerate(PROBLEMS, 1):
            print("  %d. %s" % (i, p))
        return 1
    print("全部检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())