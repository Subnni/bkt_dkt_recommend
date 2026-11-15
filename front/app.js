/* =========================================================
   api.js
   - 기본: problembank_kr.csv에서 CONCEPTS / DIAG / POOL 로드
   - 실패 시: 내장 목업 문항(MOCK_CONCEPTS / MOCK_DIAG / MOCK_POOL)으로 자동 폴백
   - 백엔드 REST API 호출 헬퍼 api(path, body) 함께 제공
   ========================================================= */

/* ───────── 설정 ───────── */
const API_BASE = 'http://127.0.0.1:8000';
const CSV_URL = '../data/sample/problembank_kr.csv';
const N_DIAG = 10;          // 진단 문항 수
const N_CONCEPTS = 5;       // 진단에 사용할 개념(skill) 수
const ESCAPE_HTML = true;   // 지문/보기에 <, >가 있어도 깨지지 않게 이스케이프

const COLS = {
  type:      ['answertypes', 'answertype', '문항유형'],
  body:      ['problembodykr', '지문', '문제'],
  options:   ['MCO_KR', 'multiplechoiceoptions', 'choices', 'options', '보기'],
  answer:    ['MCA_KR', 'multiplechoiceanswers', 'multiplechoiceanswer', 'answer', '정답'],
  id:        ['problemid', 'id', '문항id'],
  skill:     ['skill', 'concept', '개념'],
  skillName: ['skillname', 'conceptname', '개념명'],
  diff:      ['difficulty', '난이도'],
  expl:      ['explanation', 'solution', '해설', '풀이']
};

const MC_VALUES = ['multiplechoice', 'mcq', '객관식', '4지선다'];
const CIRCLES = ['①', '②', '③', '④'];

/* ───────── 목업 폴백 데이터 ───────── */
const MOCK_CONCEPTS = [
  { id: 'c1', name: '유리수와 순환소수', note: '분수를 소수로 나타낼 때 유한소수와 순환소수의 조건을 점검해 보세요.' },
  { id: 'c2', name: '식의 계산', note: '동류항 정리와 지수법칙을 차근차근 복습해 보세요.' },
  { id: 'c3', name: '일차부등식', note: '부등식의 성질과 음수를 곱하거나 나눌 때 부등호 방향 변화를 확인해 보세요.' },
  { id: 'c4', name: '연립방정식', note: '가감법과 대입법으로 미지수를 하나씩 소거하는 과정을 연습해 보세요.' },
  { id: 'c5', name: '일차함수', note: '기울기와 y절편의 의미를 식과 그래프에서 함께 연결해 보세요.' }
];

const MOCK_DIAG = [
  { id: 1, c: 'c1', cname: '유리수와 순환소수', q: '다음 중 유한소수로 나타낼 수 있는 분수는?', o: ['1/3', '2/5', '3/7', '5/9'], a: 1, p0: 0.75, ex: '2/5는 기약분수이고 분모 5의 소인수가 5뿐이므로 유한소수입니다.' },
  { id: 2, c: 'c1', cname: '유리수와 순환소수', q: '분수 3/8을 소수로 나타내면?', o: ['0.375', '0.38', '0.35', '0.325'], a: 0, p0: 0.70, ex: '3 ÷ 8 = 0.375입니다.' },
  { id: 3, c: 'c2', cname: '식의 계산', q: '다음 식을 간단히 하면? 3x + 2x', o: ['5', '5x', '6x', 'x'], a: 1, p0: 0.80, ex: '동류항끼리 계수를 더하면 (3 + 2)x = 5x입니다.' },
  { id: 4, c: 'c2', cname: '식의 계산', q: '다음 식의 결과는? 2a × 3a', o: ['5a', '6a', '6a²', '5a²'], a: 2, p0: 0.65, ex: '계수는 2 × 3 = 6, 문자는 a¹ × a¹ = a²이므로 6a²입니다.' },
  { id: 5, c: 'c3', cname: '일차부등식', q: 'x + 3 > 5를 만족하는 것은?', o: ['x > 2', 'x < 2', 'x > 8', 'x < 8'], a: 0, p0: 0.75, ex: '양변에서 3을 빼면 x > 2입니다.' },
  { id: 6, c: 'c3', cname: '일차부등식', q: '2x < 8을 만족하는 것은?', o: ['x < 2', 'x > 2', 'x < 4', 'x > 4'], a: 2, p0: 0.70, ex: '양변을 2로 나누면 x < 4입니다.' },
  { id: 7, c: 'c4', cname: '연립방정식', q: 'x + y = 5, x - y = 1일 때 x의 값은?', o: ['1', '2', '3', '4'], a: 2, p0: 0.65, ex: '두 식을 더하면 2x = 6이므로 x = 3입니다.' },
  { id: 8, c: 'c4', cname: '연립방정식', q: 'x + y = 7, x = 3일 때 y의 값은?', o: ['2', '3', '4', '5'], a: 2, p0: 0.75, ex: 'x = 3을 대입하면 3 + y = 7이므로 y = 4입니다.' },
  { id: 9, c: 'c5', cname: '일차함수', q: 'y = 2x + 1에서 기울기는?', o: ['1', '2', '3', '-2'], a: 1, p0: 0.75, ex: '일차함수 y = ax + b에서 x의 계수 a가 기울기이므로 2입니다.' },
  { id: 10, c: 'c5', cname: '일차함수', q: 'y = -3x + 2에서 y절편은?', o: ['-3', '2', '3', '-2'], a: 1, p0: 0.75, ex: 'x = 0일 때의 y값인 상수항 2가 y절편입니다.' }
];

const MOCK_POOL = [
  ...MOCK_DIAG,
  { id: 11, c: 'c1', cname: '유리수와 순환소수', q: '순환소수 0.444...를 분수로 나타내면?', o: ['4/9', '4/10', '2/5', '1/3'], a: 0, p0: 0.60, ex: '순환마디가 4 한 자리이므로 4/9입니다.' },
  { id: 12, c: 'c2', cname: '식의 계산', q: '4(x - 1) - 2(x + 3)을 간단히 하면?', o: ['2x - 10', '2x + 2', '6x - 10', '2x - 7'], a: 0, p0: 0.55, ex: '분배법칙 적용 후 정리하면 (4x - 4) - (2x + 6) = 2x - 10입니다.' },
  { id: 13, c: 'c3', cname: '일차부등식', q: '-2x >= 6을 만족하는 x의 범위는?', o: ['x >= -3', 'x <= -3', 'x >= 3', 'x <= 3'], a: 1, p0: 0.50, ex: '음수 -2로 나눌 때 부등호 방향이 바뀌어 x <= -3이 됩니다.' },
  { id: 14, c: 'c4', cname: '연립방정식', q: '2x + y = 8, x - y = 1의 해 (x, y)에서 x + y는?', o: ['4', '5', '6', '7'], a: 1, p0: 0.55, ex: '두 식을 더하면 3x = 9 → x = 3, 대입하면 y = 2이므로 x + y = 5입니다.' },
  { id: 15, c: 'c5', cname: '일차함수', q: '기울기가 -2이고 y절편이 5인 일차함수의 식은?', o: ['y = 2x + 5', 'y = -2x + 5', 'y = 5x - 2', 'y = -5x + 2'], a: 1, p0: 0.65, ex: 'y = ax + b에 a = -2, b = 5를 대입하면 y = -2x + 5입니다.' }
];

/* ───────── 전역 상태 ───────── */
let CONCEPTS = MOCK_CONCEPTS.map(x => ({ ...x }));
let DIAG = MOCK_DIAG.map(x => ({ ...x, o: [...x.o] }));
let POOL = MOCK_POOL.map(x => ({ ...x, o: [...x.o] }));
let USING_MOCK_BANK = true;

/* ───────── 유틸리티 ───────── */
const norm = s => String(s ?? '').toLowerCase().replace(/[\s_\-]/g, '');

const escHtml = s => String(s ?? '').replace(/[&<>"]/g, ch => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;'
}[ch]));

const fmt = s => (ESCAPE_HTML ? escHtml(s) : String(s ?? '')).replace(/\r?\n/g, '<br>');

function shuffle(arr) {
  const copy = arr.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function parseCSV(text) {
  if (!text) return [];
  if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);

  const rows = [];
  let row = [];
  let cur = '';
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];

    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          cur += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        cur += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cur);
      cur = '';
    } else if (ch === '\r') {
      if (text[i + 1] === '\n') i++;
      row.push(cur);
      cur = '';
      if (row.some(v => v.trim() !== '')) rows.push(row);
      row = [];
    } else if (ch === '\n') {
      row.push(cur);
      cur = '';
      if (row.some(v => v.trim() !== '')) rows.push(row);
      row = [];
    } else {
      cur += ch;
    }
  }

  row.push(cur);
  if (row.some(v => v.trim() !== '')) rows.push(row);
  return rows;
}

function parseOptions(raw) {
  if (Array.isArray(raw)) return raw.map(String);
  const text = String(raw ?? '').trim();
  if (!text) return [];

  try {
    const parsed = JSON.parse(text);
    if (Array.isArray(parsed)) return parsed.map(String);
  } catch (_) {}

  if (/^\[.*\]$/s.test(text)) {
    try {
      const parsed = JSON.parse(text.replace(/'/g, '"'));
      if (Array.isArray(parsed)) return parsed.map(String);
    } catch (_) {}
  }

  const lines = text.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  if (lines.length > 1) return lines;

  return text.split(/\||;/).map(s => s.trim()).filter(Boolean);
}

function answerIndex(rawVal, opts) {
  const cleaned = String(rawVal ?? '')
    .trim()
    .replace(/^[\[\("'\s]+|[\]\)"'\s]+$/g, '');

  if (/^[1-4]$/.test(cleaned)) return Number(cleaned) - 1;
  if (/^[A-Da-d][.)]?$/.test(cleaned)) return 'abcd'.indexOf(cleaned[0].toLowerCase());

  const circleIdx = CIRCLES.indexOf(cleaned[0]);
  if (circleIdx >= 0 && cleaned.length <= 2) return circleIdx;

  return opts.findIndex(o => o.trim() === cleaned);
}

function parseDifficulty(rawVal) {
  if (rawVal === undefined || rawVal === null || String(rawVal).trim() === '') return 0.6;

  const labelMap = {
    easy: 0.85,
    '하': 0.85,
    '쉬움': 0.85,
    medium: 0.6,
    mid: 0.6,
    '중': 0.6,
    '보통': 0.6,
    hard: 0.35,
    '상': 0.35,
    '어려움': 0.35
  };

  const key = norm(rawVal);
  if (key in labelMap) return labelMap[key];

  const num = parseFloat(rawVal);
  if (Number.isNaN(num)) return 0.6;

  const p = num > 1 ? 0.9 - (num - 1) * 0.15 : 1 - num;
  return Math.min(0.9, Math.max(0.15, p));
}

/* ───────── CSV 텍스트 → CONCEPTS / DIAG / POOL ───────── */
function loadQuestionBank(text) {
  const rows = parseCSV(text);
  if (rows.length < 2) {
    throw new Error('CSV에 데이터 행이 없습니다.');
  }

  const headers = rows[0].map(norm);
  const findCol = candidates => {
    for (const name of candidates) {
      const idx = headers.indexOf(norm(name));
      if (idx >= 0) return idx;
    }
    return -1;
  };

  const ix = Object.fromEntries(
    Object.entries(COLS).map(([key, names]) => [key, findCol(names)])
  );

  const missing = [];
  if (ix.type < 0) missing.push('Answer Types');
  if (ix.body < 0) missing.push('ProblemBody KR');
  if (ix.options < 0) missing.push('MCO_KR');
  if (ix.answer < 0) missing.push('MCA_KR');

  if (missing.length) {
    throw new Error(`필수 열을 찾지 못했습니다: ${missing.join(', ')}`);
  }

  const items = [];
  let skipped = 0;

  rows.slice(1).forEach((r, idx) => {
    const getVal = colIdx => (colIdx >= 0 ? String(r[colIdx] ?? '').trim() : '');

    const typeNorm = norm(getVal(ix.type));
    if (!MC_VALUES.some(m => typeNorm.includes(m))) return;

    const rawOpts = parseOptions(getVal(ix.options));
    const ansIdx = answerIndex(getVal(ix.answer), rawOpts);
    const bodyText = getVal(ix.body);

    if (
      rawOpts.length !== 4 ||
      rawOpts.some(o => !o.trim()) ||
      ansIdx < 0 ||
      ansIdx >= rawOpts.length ||
      !bodyText
    ) {
      skipped++;
      return;
    }

    const skillId = getVal(ix.skill) || '전체';
    const skillLabel = getVal(ix.skillName) || skillId;
    const defaultEx = `정답은 ${CIRCLES[ansIdx]} ${rawOpts[ansIdx]} 입니다.`;

    items.push({
      id: getVal(ix.id) || `r${idx + 2}`,
      c: skillId,
      cname: skillLabel,
      q: fmt(bodyText),
      o: rawOpts.map(fmt),
      a: ansIdx,
      p0: parseDifficulty(getVal(ix.diff)),
      ex: fmt(getVal(ix.expl) || defaultEx)
    });
  });

  if (!items.length) {
    throw new Error('유효한 4지선다 객관식 문항이 없습니다.');
  }

  const byConcept = {};
  for (const item of items) {
    if (!byConcept[item.c]) byConcept[item.c] = [];
    byConcept[item.c].push(item);
  }

  const allConceptIds = Object.keys(byConcept);
  const richConceptIds = allConceptIds.filter(cid => byConcept[cid].length >= 3);
  const selectedIds = shuffle(richConceptIds.length ? richConceptIds : allConceptIds).slice(0, N_CONCEPTS);

  const queues = Object.fromEntries(selectedIds.map(cid => [cid, shuffle(byConcept[cid])]));
  const nextDiag = [];

  while (nextDiag.length < N_DIAG && selectedIds.some(cid => queues[cid].length > 0)) {
    for (const cid of selectedIds) {
      if (queues[cid].length > 0 && nextDiag.length < N_DIAG) {
        nextDiag.push(queues[cid].shift());
      }
    }
  }

  const nextPool = selectedIds.flatMap(cid => queues[cid]);
  if (!nextDiag.length || !nextPool.length) {
    throw new Error('진단 문항 또는 추천 후보 문항을 충분히 구성하지 못했습니다.');
  }

  CONCEPTS = selectedIds.map(cid => ({
    id: cid,
    name: byConcept[cid][0].cname,
    note: ''
  }));
  DIAG = nextDiag;
  POOL = nextPool;
  USING_MOCK_BANK = false;

  return {
    total: items.length,
    skipped,
    diag: DIAG.length,
    pool: POOL.length,
    concepts: CONCEPTS.length,
    fromMock: false
  };
}

/* ───────── 목업 폴백 적용 헬퍼 ───────── */
function applyMockQuestionBank(reason = '') {
  CONCEPTS = MOCK_CONCEPTS.map(x => ({ ...x }));
  DIAG = MOCK_DIAG.map(x => ({ ...x, o: [...x.o] }));
  POOL = MOCK_POOL.map(x => ({ ...x, o: [...x.o] }));
  USING_MOCK_BANK = true;

  if (reason) {
    console.warn(`[CSV 폴백] 목업 문항으로 전환합니다: ${reason}`);
  }

  return {
    total: POOL.length,
    skipped: 0,
    diag: DIAG.length,
    pool: POOL.length,
    concepts: CONCEPTS.length,
    fromMock: true
  };
}

/* ───────── 문제은행 불러오기 (CSV 우선 → 실패 시 목업) ───────── */
async function loadProblemBank(csvUrl = CSV_URL) {
  try {
    const res = await fetch(csvUrl, { cache: 'no-store' });
    if (!res.ok) {
      throw new Error(`CSV 응답 오류 (${res.status})`);
    }
    const text = await res.text();
    return loadQuestionBank(text);
  } catch (err) {
    return applyMockQuestionBank(err?.message || String(err));
  }
}

/* ───────── 백엔드 API 호출 헬퍼 ───────── */
async function api(path, body) {
  const res = await fetch(API_BASE + path, body && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });

  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error(
      typeof data?.detail === 'string' ? data.detail : `서버 오류 (${res.status})`
    );
  }

  return res.json();
}