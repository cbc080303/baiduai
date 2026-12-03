// 分段定位 SEGMENT 的离线测试：只测确定性算法，解码与播放依赖浏览器，不在此列。
const M = require("./media_intake.js");
const S = M.SEGMENT;

const fails = [];
let pass = 0;
const eq = (name, got, want) => { if (String(got) === String(want)) pass++; else fails.push(`${name}: 得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`); };
const ok = (name, cond) => { if (cond) pass++; else fails.push(name); };

// ---------- 1 时间格式
eq("fmtTime 0", S.fmtTime(0), "00:00");
eq("fmtTime 61", S.fmtTime(61), "01:01");
eq("fmtTime 3661", S.fmtTime(3661), "01:01:01");
eq("fmtTime 负数按 0", S.fmtTime(-3), "00:00");

// ---------- 2 包络
const flat = new Float32Array(1000).fill(0.5);
const env = S.envelope(flat, 1000, 50);         // 每帧 50 样本 → 20 帧
eq("包络帧数", env.length, 20);
ok("常量 0.5 的 RMS ≈ 0.5", Math.abs(env[0] - 0.5) < 1e-6);
const half = new Float32Array(1000);
for (let i = 0; i < 500; i++) half[i] = 1;      // 前一半有声
const env2 = S.envelope(half, 1000, 50);
ok("前半有声、后半静音", env2[0] > 0.9 && env2[15] === 0);

// ---------- 3 切段：三段有声、中间各隔 1 秒
function peaksOf(spans, totalSec, frameMs = 50) {
  const n = Math.round(totalSec * 1000 / frameMs);
  const out = new Array(n).fill(0);
  spans.forEach(([a, b]) => {
    for (let f = Math.round(a * 1000 / frameMs); f < Math.round(b * 1000 / frameMs); f++) out[f] = 0.4;
  });
  return out;
}
const three = S.detect(peaksOf([[0, 2], [3, 5], [6, 8]], 9), { pad: 0 });
eq("三段被切出", three.length, 3);
ok("三段时长约 2 秒", three.every(s => Math.abs(s.dur - 2) < 0.06));
ok("相邻段不重叠", three[1].start >= three[0].end && three[2].start >= three[1].end);

// ---------- 4 间隔小于 maxGap 就合并
const close = S.detect(peaksOf([[0, 2], [2.1, 4]], 6), { pad: 0 });
eq("间隔 0.1 秒合并成一段", close.length, 1);

// ---------- 5 太短丢弃
const tiny = S.detect(peaksOf([[0, 0.2]], 3), { pad: 0, minDur: 0.6 });
eq("0.2 秒的段被丢掉", tiny.length, 0);

// ---------- 6 全静音
eq("全静音切成 0 段", S.detect(new Array(200).fill(0), {}).length, 0);

// ---------- 7 留白生效且不越界
const padded = S.detect(peaksOf([[1, 3]], 5), { pad: 0.2 });
ok("段首留白生效", Math.abs(padded[0].start - 0.8) < 0.06);
ok("段尾留白生效", Math.abs(padded[0].end - 3.2) < 0.06);
const head = S.detect(peaksOf([[0, 1]], 2), { pad: 0.5 });
ok("开头不留负时间", head[0].start >= 0);

// ---------- 8 CSV
const csv = S.toCsv(three);
const lines = csv.trim().split("\n");
eq("CSV 表头", lines[0], "段号,起,止,时长(秒)");
eq("CSV 行数", lines.length, 4);
ok("CSV 首段编号从 1 起", lines[1].startsWith("1,"));

// ---------- 9 确定性
eq("同一输入两次结果一致", JSON.stringify(S.detect(three ? peaksOf([[0, 2], [3, 5]], 6) : [], {})),
                            JSON.stringify(S.detect(peaksOf([[0, 2], [3, 5]], 6), {})));

if (fails.length) {
  fails.forEach(f => console.error("FAIL", f));
  console.error(`\n分段 ${pass} 项通过，${fails.length} 项失败`);
  process.exit(1);
}
console.log(`PASS 分段 ${pass} 项：时间格式 / 包络 / 三段切分 / 近邻合并 / 太短丢弃 / 全静音 / 留白不越界 / CSV / 确定性`);