// 转写稿清洗器 CLEAN 的离线测试：不依赖浏览器，用 vm + DOM stub 跑纯函数。
// 目标：五条规则的边界都对，且同一份稿跑两遍结果不变（幂等）。
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const html = fs.readFileSync(path.join(__dirname, "workbench.html"), "utf8");

function el() {
  return {
    value: "", checked: false, textContent: "", innerHTML: "", className: "",
    style: {}, files: null, hidden: false,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {}, setAttribute() {}, appendChild() {}, remove() {}, click() {},
  };
}
const doc = {
  getElementById: () => el(), querySelector: () => el(), createElement: () => el(),
  addEventListener() {}, body: el(),
};
const sandbox = {
  document: doc, window: {}, navigator: {}, console, setTimeout, clearTimeout,
  URL: { createObjectURL: () => "blob:x", revokeObjectURL() {} },
  Blob: function () {}, FileReader: function () { this.readAsText = () => {}; },
};
vm.createContext(sandbox);
const blocks = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
vm.runInContext(blocks[6], sandbox, { filename: "engine.js" });
vm.runInContext("globalThis.__clean = CLEAN;", sandbox);
const CLEAN = sandbox.__clean;

const fails = [];
let ok = 0;
function eq(name, got, want) {
  if (String(got) === String(want)) ok++;
  else fails.push(`${name}: 得到 ${JSON.stringify(got)}，期望 ${JSON.stringify(want)}`);
}
function yes(name, cond) {
  if (cond) ok++;
  else fails.push(`${name}: 断言为假`);
}

// ---------- 1 剥时间码
const srt = "1\n00:00:01,000 --> 00:00:03,000\n说话人 1：那个我们下周看一下支付回调\n\n2\n00:00:04,000 --> 00:00:06,000\n说话人 2：好的我排一下";
const r1 = CLEAN.run(srt, { merge: false, filler: false, repeat: false });
yes("srt 时间轴行被删", !/-->/.test(r1.text));
yes("纯序号行被清掉", !/^\s*\d+\s*$/m.test(r1.text));
eq("时间码 count > 0", r1.log[0].count > 0, true);

const r2 = CLEAN.run("00:01:23 张岚：今天的会到这\n[00:01] 王睿：收到", { merge: false, filler: false, repeat: false });
yes("行首时间码被删", !/00:01/.test(r2.text));

const r3 = CLEAN.run("张岚：今天的会到这 00:01:23", { merge: false, filler: false, repeat: false });
yes("行尾时间码被删", !/00:01/.test(r3.text));

const r4 = CLEAN.run("00:01:23 - 00:01:31\n张岚：好", { merge: false, filler: false, repeat: false });
yes("纯时间码区间行被删", !/00:01/.test(r4.text));

const r5 = CLEAN.run("张岚：下周三之前给我，09:30 开会", { merge: false, filler: false, repeat: false });
yes("正文时间表达不被误删", /下周三之前给我/.test(r5.text) && /09:30 开会/.test(r5.text));

// ---------- 2 说话人识别与换名
const tr = "说话人 1：今天三件事\n说话人 2：好\nSpeaker 1：ok";
eq("识别说话人标签数", CLEAN.detectSpeakers(tr).length, 2);
eq("识别按编号排序", CLEAN.detectSpeakers(tr).join("|"), "说话人 1|说话人 2");

const mapped = CLEAN.run("说话人 1：今天三件事\n说话人 2：好", { map: { "说话人 1": "张岚", "说话人 2": "王睿" }, merge: false, filler: false, repeat: false });
yes("行首标签换成真名", /^张岚：/m.test(mapped.text) && /^王睿：/m.test(mapped.text));
eq("换名两处", mapped.log.find((x) => x.key === "name").count, 2);

const keepBody = CLEAN.run("张岚：说话人 1 说下周交", { map: { "说话人 1": "李思远" }, merge: false, filler: false, repeat: false });
yes("正文里的同名字不动", /说话人 1 说下周交/.test(keepBody.text));

// ---------- 3 合并断行
const m1 = CLEAN.run("张岚：我们把改版\n张岚：节奏定下来\n王睿：好", { time: false, filler: false, repeat: false });
eq("同一人两行合并成一行", m1.text.split("\n").filter((l) => l.trim()).length, 2);
yes("合并后仍是一句", /张岚：我们把改版节奏定下来/.test(m1.text));

const m2 = CLEAN.run("张岚：今天到这。\n张岚：明天继续", { time: false, filler: false, repeat: false });
eq("句末标点后不合并", m2.text.split("\n").filter((l) => l.trim()).length, 2);

const m3 = CLEAN.run("张岚：ping\n张岚：pong", { time: false, filler: false, repeat: false });
yes("英文边界补空格", /ping pong/.test(m3.text));

// ---------- 4 去句首口癖
const f1 = CLEAN.run("张岚：嗯，那个，我们下周交", { time: false, merge: false, repeat: false });
yes("句首连续口癖删干净", /张岚：我们下周交/.test(f1.text));
const f2 = CLEAN.run("张岚：我觉得嗯这个方案可以", { time: false, merge: false, repeat: false });
yes("句中口癖不动", /我觉得嗯这个方案可以/.test(f2.text));

// ---------- 5 去识别重复
const d1 = CLEAN.run("张岚：这个这个方案要改", { time: false, merge: false, filler: false });
yes("连续重复词压一次", /张岚：这个方案要改/.test(d1.text));
const d2 = CLEAN.run("张岚：我们常常这样", { time: false, merge: false, filler: false });
yes("叠词不被压", /我们常常这样/.test(d2.text));

// ---------- 6 开关全关 / 幂等 / 计数
const raw = "00:01:23 说话人 1：嗯，那个，我们下周交";
const off = CLEAN.run(raw, { time: false, name: false, merge: false, filler: false, repeat: false });
eq("全关时文本不变", off.text.trim(), raw);

const once = CLEAN.run(raw, { map: { "说话人 1": "张岚" } });
const twice = CLEAN.run(once.text, { map: { "说话人 1": "张岚" } });
eq("幂等：跑两遍结果相同", twice.text, once.text);
eq("幂等：第二遍不再改字数", twice.stats.after, once.stats.after);

yes("stats 记录前后字数", once.stats.before > once.stats.after);
yes("log 每条带 count", once.log.every((x) => typeof x.count === "number"));
eq("空输入返回空", CLEAN.run("").text, "");

// ---------- 结果
if (fails.length) {
  fails.forEach((f) => console.error("FAIL", f));
  console.error(`\n清洗器 ${ok} 项通过，${fails.length} 项失败`);
  process.exit(1);
}
console.log(`PASS 清洗器 ${ok} 项：剥时间码 / 说话人换真名 / 合并断行 / 去句首口癖 / 去识别重复 + 开关全关 + 幂等`);