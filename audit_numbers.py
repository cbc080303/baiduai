# -*- coding: utf-8 -*-
"""对外文件规模数字审计 v3：剔噪 + 三档判定（当前 / 历史 / 未知），字节真值现读磁盘。

v1 的问题：把所有「数字+单位」都拿真值表比对，清单与材料包里记录的历史值（224,611、228,585…）
和描述性数字（427 字、26 项）全被报成 STALE，一次跑出 187 项——这种工具没人会用。

v2 的判定：
1. 只判定「规模类」量词（字节/项/行/套）；描述类（字/条/间/mm）只记录不判定。
2. 三档：CURRENT（当前真值）/ HISTORY（历史值，允许出现）/ UNKNOWN（两边都不在，需人工看）。
3. 严格文件（README、share、链接清单、use、index、print-ruler）：出现 UNKNOWN 即退出码 1。
   记录文件（附件清单、材料包、完整版 README）：本身就要写历史，UNKNOWN 只提示，不阻断。
4. 先剔十六进制色值、`<style>`/`<script>` 块、`style="…"`、`rgb()/hsl()` 等，避免把 `#121922` 当 219。
5. 字节与项数（91/15、压缩与解压大小）每轮**现读磁盘与 zip**，不写常量——手写的真值在文件变长后会继续放行错数。

用法：python audit_numbers.py [文件…]
"""
import os
import re
import sys

STRICT = [
    "README.md", "use.html", "index.html", "share.html", "print-ruler.html", "链接清单.md",
]
LOOSE = ["00_附件清单.md", "参赛提交材料包.md", "README_完整版.md"]

# 只能手写的部分：LF 口径字节、行数、指标、版本、无法从单个文件读到的数
CURRENT_FIXED = {
    "238,279",          # workbench.html 的 LF 口径（磁盘是 CRLF，实测 242,832）
    "4,554", "4,553", "2,027",
    "v3.5", "v1.9", "v1.17", "v1.1", "v7.0",
    "0.5", "0.46", "0.41", "0.39", "0.33", "0.04", "0.95",
    "225", "14", "8", "1,110", "68", "223", "117", "40", "28", "25",
}

# 字节与项数：现读，不手写。手写就会像 41,500 那样在文件变长后继续放行
MEASURED_FILES = [
    "README.md", "README_完整版.md", "use.html", "index.html", "会议待办质检器_演示页.html",
    "share.html", "print-ruler.html", "print-ruler.margin.json", "链接清单.md",
    "00_附件清单.md", "参赛提交材料包.md", "workbench.html",
]
MEASURED_ZIPS = ["会议待办质检器_提交附件包.zip", "会议待办质检_智能体包.zip"]


def measured():
    import zipfile
    out = set()
    for f in MEASURED_FILES:
        if os.path.exists(f):
            out.add(format(os.path.getsize(f), ","))
    for z in MEASURED_ZIPS:
        if os.path.exists(z):
            zi = zipfile.ZipFile(z)
            out.add(format(len(zi.infolist())))            # 项数：91 / 15
            out.add(format(os.path.getsize(z), ","))       # 压缩字节
            out.add(format(sum(i.file_size for i in zi.infolist()), ","))  # 解压字节
            zi.close()
    return out


CURRENT = CURRENT_FIXED | measured()

HISTORY = {
    "241,987", "239,597", "228,585", "224,611", "220,341", "179,188",
    "3,119,548", "3,117,857", "3,117,856", "3,111,474", "3,109,291", "3,047,629", "3,047,577",
    "4,747,237", "4,745,426", "4,743,474", "4,725,877", "4,723,119", "4,700,733", "4,608,312",
    "134,931", "134,634", "114,422", "375,211", "373,473", "308,815",
    "41,509", "41,500", "35,626", "37,576", "34,101", "32,708", "30,766", "29,154", "27,345", "25,171", "21,684",
    "5,351", "7,081", "2,170", "3,124,742", "4,758,608", "4,747,237", "13,432", "2,081", "2,028", "2,034", "1,065",
    "222", "219", "149", "115", "90", "88", "78", "74", "73", "14,924", "114,779", "34", "38", "41", "32", "29", "26", "16", "7",
    "1,211",
    "v3.4", "v3.3", "v3.2", "v3.1", "v3.0", "v1.16", "v1.15", "v1.14", "v1.13", "v1.12", "v1.11", "v1.10",
    "v1.8", "v1.7", "v1.6", "v1.5", "v1.4", "v1.3", "v1.2", "v1.0", "v6.0", "v2.0",
    "0.09", "0.55", "0.45", "0.93", "0.90",
}

SCALE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(字节|项|行|套)")
DESC = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(字|条|间|mm|MB)")
VERSION = re.compile(r"\bv\d+(?:\.\d+){1,2}\b")

NOISE = [
    re.compile(r"<(style|script)\b[^>]*>.*?</\1>", re.S | re.I),
    re.compile(r"#[0-9a-fA-F]{3,8}\b"),
    re.compile(r'style="[^"]*"', re.I),
    re.compile(r"\b(rgba?|hsla?|cubic-bezier|translate[XYZ]?|scale|calc)\s*\([^)]*\)", re.I),
]


def strip_noise(text):
    mask = list(text)

    def blank(m):
        for i in range(m.start(), m.end()):
            if mask[i] != "\n":
                mask[i] = " "

    for pat in NOISE:
        for m in pat.finditer(text):
            blank(m)
    return "".join(mask)


def judge(val):
    if val in CURRENT:
        return "current"
    if val in HISTORY:
        return "history"
    return "unknown"


def audit(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    masked = strip_noise(raw)
    rows = []

    def add(m, val, kind):
        line = masked.count("\n", 0, m.start()) + 1
        rows.append((line, val, kind, judge(val),
                     raw[max(0, m.start() - 42):m.end() + 16].replace("\n", " ").strip()))

    for m in SCALE.finditer(masked):
        add(m, m.group(1), "scale")
    for m in VERSION.finditer(masked):
        add(m, m.group(0), "version")
    desc = [(masked.count("\n", 0, m.start()) + 1, m.group(1) + m.group(2)) for m in DESC.finditer(masked)]
    return rows, desc


def main(argv):
    files = argv[1:] or (STRICT + LOOSE)
    bad = 0
    for f in files:
        if not os.path.exists(f):
            print("SKIP  %-20s 不存在" % f)
            continue
        rows, desc = audit(f)
        strict = f in STRICT
        cur = sum(1 for r in rows if r[3] == "current")
        hist = sum(1 for r in rows if r[3] == "history")
        unk = [r for r in rows if r[3] == "unknown"]
        flag = "OK" if not unk else ("UNKNOWN %d" % len(unk))
        print("%-20s %-12s 命中 %2d（当前 %d / 历史 %d / 未知 %d） 描述类 %d" % (
            f, flag, len(rows), cur, hist, len(unk), len(desc)))
        for line, val, kind, _, ctx in unk:
            print("    L%-5d %-14s %s" % (line, val, ctx[:94]))
        if unk and strict:
            bad += len(unk)
    print()
    if bad:
        print("严格文件有 %d 处未知值 —— 先人工确认是不是过期数字，是就修，不是就加进 HISTORY。" % bad)
        return 1
    print("严格文件无未知值；记录类文件的未知值属正常（它们本来就要写历史）。")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main(sys.argv))