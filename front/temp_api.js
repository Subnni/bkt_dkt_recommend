
//문제은행 불러오는 api
/* csv_loader.js — 문제은행 CSV에서 진단 문항 / 후보 문항 / 개념 목록을 만든다.
   메인 스크립트보다 먼저 로드해야 하며, 아래 전역 변수를 채워 준다.
     CONCEPTS : [{id, name, note}]
     DIAG     : 진단 문항 (개념당 2문항, 총 N_DIAG개)
     POOL     : 추천 후보 문항 (진단에 쓰지 않은 같은 개념의 문항)
   문항 형태: {id, c, q, o:[4개], a:0~3, p0:0~1, ex}                         */

/* ───────── 설정 ───────── */
const CSV_URL    = '../data/sample/problem_bank - problem_bank.csv';
const N_DIAG     = 10;     // 진단 문항 수
const N_CONCEPTS = 5;      // 진단에 쓸 개념(skill) 수 → 개념당 약 2문항
const ESCAPE_HTML = true;  // 지문/보기에 < > 가 있어도 깨지지 않게 변환 (CSV에 HTML 태그를 직접 쓴다면 false)

// CSV 열 이름 후보 (공백·_·대소문자 무시, 앞쪽 이름이 우선). 다르면 여기에 추가.
const COLS = {
  type:    ['answertypes','answertype','문항유형'],
  body:    ['problembody','지문','문제'],
  options: ['multiplechoiceoptions','choices','options','보기'],
  answer:  ['multiplechoiceanswers','multiplechoiceanswer','answer','정답'],
  id:      ['problemid','id','문항id'],
  skill:   ['skill','concept','개념'],
  skillName:['skillname','conceptname','개념명'],
  diff:    ['difficulty','난이도'],
  expl:    ['explanation','solution','해설','풀이']
};
const MC_VALUES = ['multiplechoice','mcq','객관식','4지선다'];

/* ───────── 유틸 ───────── */
let CONCEPTS = [], DIAG = [], POOL = [];
const norm = s => String(s ?? '').toLowerCase().replace(/[\s_\-]/g, '');
const escHtml = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt = s => (ESCAPE_HTML ? escHtml(s) : String(s ?? '')).replace(/\r?\n/g, '<br>');
function shuffle(a){a=a.slice();for(let i=a.length-1;i>0;i--){const j=Math.random()*(i+1)|0;[a[i],a[j]]=[a[j],a[i]];}return a;}

/* CSV 파서: 따옴표 안의 쉼표·줄바꿈, "" 이스케이프, BOM 처리 */
function parseCSV(text){
  if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);
  const rows = []; let row = [], cur = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"') { if (text[i+1] === '"') { cur += '"'; i++; } else q = false; }
      else cur += ch;
    } else if (ch === '"') q = true;
    else if (ch === ',') { row.push(cur); cur = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i+1] === '\n') i++;
      row.push(cur); cur = '';
      if (row.some(v => v.trim() !== '')) rows.push(row);
      row = [];
    } else cur += ch;
  }
  row.push(cur); if (row.some(v => v.trim() !== '')) rows.push(row);
  return rows;
}

/* 보기 열: JSON 배열 / ['a','b'] / 줄바꿈 / | / ; 구분 모두 지원 */
function parseOptions(raw){
  raw = String(raw).trim();
  try { const j = JSON.parse(raw); if (Array.isArray(j)) return j.map(String); } catch {}
  if (/^\[.*\]$/s.test(raw)) {
    try { const j = JSON.parse(raw.replace(/'/g, '"')); if (Array.isArray(j)) return j.map(String); } catch {}
  }
  const lines = raw.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  if (lines.length > 1) return lines;
  return raw.split(/\||;/).map(s => s.trim()).filter(Boolean);
}
/* 정답 열 → 0~3 인덱스: 1~4 / A~D / ["B"] / ①~④ / 보기 텍스트 */
function answerIndex(v, opts){
  v = String(v).trim().replace(/^[\[\("'\s]+|[\]\)"'\s]+$/g, '');
  if (/^[1-4]$/.test(v)) return +v - 1;
  if (/^[A-Da-d][.)]?$/.test(v)) return 'abcd'.indexOf(v[0].toLowerCase());
  const c = '①②③④'.indexOf(v[0]); if (c >= 0 && v.length <= 2) return c;
  return opts.findIndex(o => o === v);
}
/* 난이도 → 기본 정답률 p0 (클수록 쉬움). 열이 없거나 모르면 0.6 */
function parseDifficulty(v){
  if (!v) return .6;
  const map = {easy:.85,medium:.6,mid:.6,hard:.35,'하':.85,'쉬움':.85,'중':.6,'보통':.6,'상':.35,'어려움':.35};
  const t = norm(v); if (t in map) return map[t];
  const x = parseFloat(v); if (isNaN(x)) return .6;
  const p = x > 1 ? .9 - (x - 1) * .15 : 1 - x;     // 1~5단계(1=쉬움) 또는 0~1 난이도(클수록 어려움)
  return Math.min(.9, Math.max(.15, p));
}

/* ───────── 핵심: CSV 텍스트 → CONCEPTS / DIAG / POOL ───────── */
function loadQuestionBank(text){
  const rows = parseCSV(text);
  if (rows.length < 2) throw new Error('CSV에 데이터 행이 없어요.');
  const head = rows[0].map(norm);
  const find = names => { for (const n of names) { const i = head.indexOf(n); if (i >= 0) return i; } return -1; };
  const ix = {}; for (const k in COLS) ix[k] = find(COLS[k]);

  const miss = [];
  if (ix.type < 0) miss.push('Answer Types');
  if (ix.body < 0) miss.push('Problem Body');
  if (ix.options < 0) miss.push('Multiple Choice Options');
  if (ix.answer < 0) miss.push('Multiple Choice Answers');
  if (miss.length) throw new Error('다음 열을 찾지 못했어요: ' + miss.join(', ') + '\n현재 CSV 열: ' + rows[0].join(' | '));

  // 1) 객관식만, 보기 4개·정답이 정상인 행만
  const items = []; let skipped = 0;
  rows.slice(1).forEach((r, n) => {
    const g = i => i >= 0 ? (r[i] ?? '').trim() : '';
    if (!MC_VALUES.some(m => norm(g(ix.type)).includes(m))) return;
    const opts = parseOptions(g(ix.options)).map(String);
    const a = answerIndex(g(ix.answer), opts);
    if (opts.length !== 4 || opts.some(o => !o.trim()) || a < 0 || !g(ix.body)) { skipped++; return; }
    const skill = g(ix.skill) || '전체';
    items.push({
      id: g(ix.id) || ('r' + (n + 2)),
      c: skill, cname: g(ix.skillName) || skill,
      q: fmt(g(ix.body)), o: opts.map(fmt), a,
      p0: parseDifficulty(g(ix.diff)),
      ex: fmt(g(ix.expl) || `정답은 ${'①②③④'[a]} ${opts[a]} 입니다.`)
    });
  });
  if (!items.length) throw new Error('Answer Types가 multiple choice이고, 보기 4개·정답이 올바른 문항이 없어요.');

  // 2) 개념(skill)별로 묶고, 문항이 넉넉한 개념 N_CONCEPTS개를 고름
  const by = {};
  items.forEach(x => (by[x.c] = by[x.c] || []).push(x));
  let ids = Object.keys(by);
  const rich = ids.filter(k => by[k].length >= 3);               // 진단 2 + 후보 1 이상
  ids = shuffle(rich.length ? rich : ids).slice(0, N_CONCEPTS);

  // 3) 개념을 돌아가며 진단 문항을 N_DIAG개까지 뽑고, 남은 문항이 후보 풀
  const bag = Object.fromEntries(ids.map(k => [k, shuffle(by[k])]));
  const diag = [];
  while (diag.length < N_DIAG && ids.some(k => bag[k].length)) {
    for (const k of ids) { if (bag[k].length && diag.length < N_DIAG) diag.push(bag[k].shift()); }
  }
  const pool = ids.flatMap(k => bag[k]);
  if (!pool.length) throw new Error('추천 후보 문항이 없어요. 같은 skill의 객관식 문항이 3개 이상인 개념이 필요해요.');

  CONCEPTS = ids.map(k => ({ id: k, name: by[k][0].cname, note: '' }));
  DIAG = diag; POOL = pool;
  return { total: items.length, skipped, diag: diag.length, pool: pool.length, concepts: ids.length };
}