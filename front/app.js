
/* =========================================================
   ZPD 내비 - App.js
   ========================================================= */

const API = location.port === "5500" ? "http://127.0.0.1:8000" : "";

// 서버 연결 실패 시 사용할 임시 진단 문항
const MOCK_DIAG = [
  {
    id: 1,
    concept_name: '유리수와 순환소수',
    question: '다음 중 유한소수로 나타낼 수 있는 분수는?',
    options: ['1/3', '2/5', '3/7', '5/9']
  },
  {
    id: 2,
    concept_name: '유리수와 순환소수',
    question: '분수 3/8을 소수로 나타내면?',
    options: ['0.375', '0.38', '0.35', '0.325']
  },
  {
    id: 3,
    concept_name: '식의 계산',
    question: '다음 식을 간단히 하면? 3x + 2x',
    options: ['5', '5x', '6x', 'x']
  },
  {
    id: 4,
    concept_name: '식의 계산',
    question: '다음 식의 결과는? 2a × 3a',
    options: ['5a', '6a', '6a²', '5a²']
  },
  {
    id: 5,
    concept_name: '일차부등식',
    question: 'x + 3 > 5를 만족하는 것은?',
    options: ['x > 2', 'x < 2', 'x > 8', 'x < 8']
  },
  {
    id: 6,
    concept_name: '일차부등식',
    question: '2x < 8을 만족하는 것은?',
    options: ['x < 2', 'x > 2', 'x < 4', 'x > 4']
  },
  {
    id: 7,
    concept_name: '연립방정식',
    question: 'x + y = 5, x - y = 1일 때 x의 값은?',
    options: ['1', '2', '3', '4']
  },
  {
    id: 8,
    concept_name: '연립방정식',
    question: 'x + y = 7, x = 3일 때 y의 값은?',
    options: ['2', '3', '4', '5']
  },
  {
    id: 9,
    concept_name: '일차함수',
    question: 'y = 2x + 1에서 기울기는?',
    options: ['1', '2', '3', '-2']
  },
  {
    id: 10,
    concept_name: '일차함수',
    question: 'y = -3x + 2에서 y절편은?',
    options: ['-3', '2', '3', '-2']
  }
];

// 임시 문항의 정답 번호 (0부터 시작)
const MOCK_ANSWERS = [1, 0, 1, 2, 0, 2, 2, 2, 1, 1];


/* ───────── 서버 호출 ───────── */

async function api(path, body) {
  const res = await fetch(API + path, body && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });

  if (!res.ok) {
    const d = await res.json().catch(() => null);
    throw new Error(
      typeof d?.detail === 'string'
        ? d.detail
        : `서버 오류 (${res.status})`
    );
  }

  return res.json();
}


/* ───────── 공통 도구 ───────── */

const MARK = ['①', '②', '③', '④'];
const $ = id => document.getElementById(id);
const pct = x => Math.round(x * 100);

const h = s => String(s).replace(/[&<>"]/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;'
}[c]));

const ico = n =>
  `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;

const ARROW = ico('arrow');
const HOME = ico('home');

const zoneTag = q => q.delta <= .10 ? 'ZPD 범위' : 'ZPD 근접';

const S = {
  view: 'intro',
  i: 0,
  diag: [],
  ans: [],
  a: null,
  stop: 0,
  pick: {},
  checked: {},
  confirm: false,
  job: 0,
  retry: null
};

// 현재 실행이 임시 데이터인지 확인
let MOCK_MODE = false;


/* ───────── 화면 전환 ───────── */

function show(v) {
  S.view = v;
  S.confirm = false;

  for (const k of [
    'intro', 'quiz', 'loading',
    'report', 'navi', 'error'
  ]) {
    $('v-' + k).hidden = k !== v;
  }

  $('home-btn').hidden = v === 'intro';
  window.scrollTo({ top: 0 });
}

function draw(focus) {
  const f = {
    quiz: vQuiz,
    report: vReport,
    navi: vNavi
  }[S.view];

  const el = $('v-' + S.view);

  if (f) el.innerHTML = f();

  if (focus && S.view !== 'intro') {
    el.querySelector('h1,h2[tabindex]')?.focus({
      preventScroll: true
    });
  }
}

const go = v => {
  show(v);
  draw(true);
};


/* ───────── 처음으로 돌아가기 ───────── */

function goHome() {
  S.job++;

  S.i = 0;
  S.ans = S.diag.map(() => null);
  S.a = null;
  S.stop = 0;
  S.pick = {};
  S.checked = {};

  go('intro');
}


/* ───────── 오류 처리 ───────── */

function fail(e, retry) {
  S.retry = retry;

  $('err-msg').textContent =
    e instanceof TypeError
      ? '서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.'
      : e.message;

  go('error');
}


/* ───────── 진단 문항 받기 ───────── */

async function start() {
  try {
    if (!S.diag.length) {
      try {
        const data = await api('/api/diagnosis');

        if (!Array.isArray(data.questions) ||
            data.questions.length === 0) {
          throw new Error('진단 문항 데이터가 없습니다.');
        }

        S.diag = data.questions;
        MOCK_MODE = false;

        console.log('서버 진단 문항 사용');

      } catch (e) {
        console.warn(
          '서버 연결 실패. 임시 문항을 사용합니다.',
          e
        );

        S.diag = MOCK_DIAG;
        MOCK_MODE = true;
      }
    }

    S.ans = S.diag.map(() => null);
    S.i = 0;

    go('quiz');

  } catch (e) {
    fail(e, start);
  }
}


/* ───────── 임시 분석 결과 생성 ───────── */

function makeMockAnalysis(answers) {
  const concepts = [
    '유리수와 순환소수',
    '식의 계산',
    '일차부등식',
    '연립방정식',
    '일차함수'
  ];

  const conceptResults = concepts.map((name, i) => {
    const start = i * 2;

    const right = answers
      .slice(start, start + 2)
      .filter((a, j) =>
        a.choice === MOCK_ANSWERS[start + j]
      ).length;

    const mastery = 0.3 + right * 0.3;

    return {
      name,
      mastery,
      weak: mastery < 0.6,
      right,
      total: 2,
      note: '임시 진단 결과를 바탕으로 계산한 예시입니다.'
    };
  });

  const recommended = MOCK_DIAG.slice(0, 5).map((q, i) => {
    const p = [0.42, 0.52, 0.61, 0.68, 0.74][i];

    return {
      ...q,
      p,
      delta: Math.abs(p - 0.7),
      answer: MOCK_ANSWERS[i],
      explanation: '임시 데이터로 생성된 예시 해설입니다.'
    };
  });

  const correct = answers.filter((a, i) =>
    a.choice === MOCK_ANSWERS[i]
  ).length;

  const weak = conceptResults.filter(c => c.weak).length;

  return {
    total: 10,
    correct,

    meta: {
      weak: 0.6,
      zpd: 0.7,

      bkt: {
        L0: 0.3,
        T: 0.2,
        G: 0.2,
        S: 0.1
      }
    },

    concepts: conceptResults,
    recommended,
    candidate_count: 5
  };
}


/* ───────── 답안 제출 및 분석 ───────── */

async function submit() {
  const job = ++S.job;

  go('loading');

  try {
    const answers = S.diag.map((q, i) => ({
      id: q.id,
      choice: S.ans[i]
    }));

    let a;

    if (MOCK_MODE) {
      // 서버 없이 임시 분석
      a = makeMockAnalysis(answers);

    } else {
      try {
        a = await api('/api/analyze', { answers });

      } catch (e) {
        console.warn(
          '서버 분석 실패. 임시 분석 결과를 사용합니다.',
          e
        );

        MOCK_MODE = true;
        a = makeMockAnalysis(answers);
      }
    }

    await new Promise(r => setTimeout(r, 1500));

    if (job !== S.job) return;

    S.a = a;
    S.stop = 0;
    S.pick = {};
    S.checked = {};

    go('report');

  } catch (e) {
    if (job === S.job) {
      fail(e, submit);
    }
  }
}


/* ───────── 진단 평가 화면 ───────── */

function vQuiz() {
  const D = S.diag;
  const q = D[S.i];
  const n = D.length;
  const last = S.i === n - 1;

  const answered = S.ans.filter(
    x => x !== null
  ).length;

  const missing = S.ans
    .map((x, i) => x === null ? i + 1 : null)
    .filter(Boolean);

  const chips = D.map((_, i) =>
    `<button type="button"
      class="chip${S.ans[i] !== null ? ' ans' : ''}${i === S.i ? ' cur' : ''}"
      data-act="jump"
      data-i="${i}"
      aria-label="${i + 1}번 문항">
      ${i + 1}
    </button>`
  ).join('');

  const opts = q.options.map((t, k) =>
    `<label class="opt${S.ans[S.i] === k ? ' sel' : ''}">
      <input type="radio"
        name="quiz"
        value="${k}"
        data-scope="quiz"
        ${S.ans[S.i] === k ? 'checked' : ''}>
      <span class="mark">${MARK[k]}</span>
      <span>${h(t)}</span>
      <span></span>
    </label>`
  ).join('');

  const confirm = S.confirm
    ? `<div class="confirm" role="alert">
        <p><b>진행 중인 평가 내용이 사라져요.</b>
        처음 화면으로 돌아갈까요?</p>
        <div class="cta-row">
          <button class="btn small" data-act="home-yes" type="button">
            처음으로 돌아가기
          </button>
          <button class="btn ghost small" data-act="home-no" type="button">
            계속 풀기
          </button>
        </div>
      </div>`
    : '';

  return `${confirm}

    <p class="eyebrow">진단 평가</p>

    <div class="qhead">
      <h1 tabindex="-1">문항 ${S.i + 1}</h1>
      <span class="qcount mono">${answered} / ${n} 응답</span>
    </div>

    <div class="meter"
      role="progressbar"
      aria-valuemin="0"
      aria-valuemax="${n}"
      aria-valuenow="${answered}">
      <i style="width:${answered / n * 100}%"></i>
    </div>

    <div class="chips" role="group">
      ${chips}
    </div>

    <div class="card qcard">
      <span class="tag">${h(q.concept_name)}</span>
      <p class="stem">${h(q.question)}</p>

      <div class="opts" role="radiogroup">
        ${opts}
      </div>
    </div>

    <div class="navrow">
      <button class="btn ghost"
        data-act="prev"
        type="button"
        ${S.i === 0 ? 'disabled' : ''}>
        이전
      </button>

      ${last
        ? `<button class="btn"
            data-act="submit"
            type="button"
            ${missing.length ? 'disabled' : ''}>
            평가 제출
          </button>`
        : `<button class="btn"
            data-act="next"
            type="button">
            다음 ${ARROW}
          </button>`
      }
    </div>

    ${last && missing.length
      ? `<p class="hint">
          아직 답하지 않은 문항: ${missing.join(', ')}번.
          위의 번호를 눌러 이동하세요.
        </p>`
      : ''
    }`;
}


/* ───────── 추천 문항 ───────── */

function qBlock(q) {
  const picked = S.pick[q.id];
  const done = !!S.checked[q.id];

  const opts = q.options.map((t, k) => {
    let cls = 'opt';

    if (done) {
      cls += ' locked';

      if (k === q.answer) cls += ' right';
      else if (k === picked) cls += ' wrong';

    } else if (picked === k) {
      cls += ' sel';
    }

    const flag =
      done && k === q.answer
        ? '<span class="flag">정답</span>'
        : (done && k === picked
            ? '<span class="flag">내 답</span>'
            : '<span></span>');

    return `<label class="${cls}">
      <input type="radio"
        name="r-${q.id}"
        value="${k}"
        data-scope="cand"
        data-qid="${q.id}"
        ${picked === k ? 'checked' : ''}
        ${done ? 'disabled' : ''}>
      <span class="mark">${MARK[k]}</span>
      <span>${h(t)}</span>
      ${flag}
    </label>`;
  }).join('');

  const ok = done && picked === q.answer;

  return `<div class="qcard">
    <p class="stem">${h(q.question)}</p>

    <div class="opts" role="radiogroup">
      ${opts}
    </div>

    ${done
      ? `<p class="fb ${ok ? 'ok' : 'no'}">
          <b>${ok ? '정답입니다.' : '오답입니다.'}</b>
          ${h(q.explanation)}
        </p>`
      : `<div class="cta-row">
          <button class="btn small"
            data-act="check"
            data-qid="${q.id}"
            type="button"
            ${picked === undefined ? 'disabled' : ''}>
            정답 확인
          </button>
        </div>`
    }
  </div>`;
}


/* ───────── 분석 리포트 그래프 ───────── */

function chartHTML(a) {
  const W = pct(a.meta.weak);

  const rows = a.concepts.map(c => {
    const v = pct(c.mastery);

    return `<div class="crow">
      <div class="clab">
        <span>${h(c.name)}</span>
        ${c.weak ? '<span class="weaktag">취약</span>' : ''}
      </div>

      <div class="ctrack" role="img"
        aria-label="${h(c.name)} 숙달도 ${v}%">
        <div class="cbar${c.weak ? ' weak' : ''}"
          style="width:${v}%">
        </div>
      </div>

      <div class="cval${c.weak ? ' weak' : ''}">
        ${v}%
      </div>
    </div>`;
  }).join('');

  const ticks = [0, 20, 40, 60, 80, 100]
    .map(t => `<span style="left:${t}%">${t}</span>`)
    .join('');

  return `<div class="chart" style="--weak:${W}%">
    <div class="caxis">
      <span></span>
      <div class="cthr">
        <span>취약 기준 ${W}%</span>
      </div>
      <span></span>
    </div>

    ${rows}

    <div class="caxis">
      <span></span>
      <div class="cticks">${ticks}</div>
      <span></span>
    </div>
  </div>`;
}


/* ───────── 분석 리포트 화면 ───────── */

function vReport() {
  const a = S.a;
  const m = a.meta;
  const top = a.recommended[0];
  const W = pct(m.weak);

  const weak = a.concepts
    .filter(c => c.weak)
    .sort((x, y) => x.mastery - y.mastery);

  const low = [...a.concepts]
    .sort((x, y) => x.mastery - y.mastery)[0];

  const weakHTML = weak.length
    ? `<p>
        숙달도가 ${W}% 미만인 개념은
        <b>${weak.map(c =>
          `${h(c.name)}(${pct(c.mastery)}%)`
        ).join(', ')}</b>입니다.
      </p>

      <div class="weaklist">
        ${weak.map(c =>
          `<div class="weakitem">
            <span class="pill">취약</span>
            <b>${h(c.name)}</b>
            <span class="mono muted">${pct(c.mastery)}%</span>
            <p>${c.right}/${c.total}문항을 맞혔어요.
              ${h(c.note)}
            </p>
          </div>`
        ).join('')}
      </div>`
    : `<p>
        숙달도가 ${W}% 미만인 개념은 없습니다.
        가장 낮은 개념은
        <b>${h(low.name)}(${pct(low.mastery)}%)</b>입니다.
      </p>`;

  return `<div class="stack">

    <section class="sec">
      <div class="sechead">
        <p class="eyebrow">분석 리포트</p>
        <h1 tabindex="-1">개념별 숙달도</h1>
        <p class="muted">
          ${a.total}문항 중 ${a.correct}문항을 맞혔어요.
        </p>
      </div>

      <div class="card">
        ${chartHTML(a)}

        <div class="legend">
          <span><i style="background:var(--sign)"></i>${W}% 이상</span>
          <span><i style="background:var(--warn)"></i>${W}% 미만(취약)</span>
        </div>
      </div>

      <div class="sec">
        <h2>취약 개념</h2>
        ${weakHTML}
      </div>
    </section>

    <section class="sec">
      <div class="sechead">
        <h2>최종 추천 문항</h2>
        <p class="muted">
          후보 ${a.candidate_count}문항 중 예상 정답률이
          ZPD ${m.zpd.toFixed(2)}에 가장 가까운 문항입니다.
        </p>
      </div>

      <div class="card grid">
        <div class="metaline">
          <span class="tag">${h(top.concept_name)}</span>
          <span class="tag zpd">${zoneTag(top)}</span>
          <span class="mono">
            예상 정답률 <b>${pct(top.p)}%</b>
          </span>
          <span class="mono muted">
            ZPD 차 ${top.delta.toFixed(2)}
          </span>
        </div>

        ${qBlock(top)}
      </div>

      <div class="cta-row">
        <button class="btn" data-act="go-navi" type="button">
          풀이 순서 내비게이션 시작 ${ARROW}
        </button>
      </div>
    </section>

    <details>
      <summary>분석 방식 보기</summary>
      <ol>
        <li>
          <b>BKT</b>: 응답을 푼 순서대로 개념별 숙달 확률을 갱신합니다.
        </li>
        <li>
          <b>DKT</b>: 개념별 정답 확률을 예측합니다.
        </li>
        <li>
          <b>ZPD 정렬</b>: 목표 ${m.zpd.toFixed(2)}에 가까운 순서로 정렬합니다.
        </li>
      </ol>
      <p class="note">
        ${MOCK_MODE
          ? '현재 임시 데이터로 생성된 테스트 결과입니다.'
          : ''
        }
      </p>
    </details>

    <div class="cta-row">
      <button class="btn ghost" data-act="home" type="button">
        ${HOME}처음으로 돌아가기
      </button>
    </div>

  </div>`;
}


/* ───────── 풀이 순서 내비게이션 ───────── */

function vNavi() {
  const a = S.a;
  const R = a.recommended;
  const k = S.stop;
  const q = R[k];

  const left = R.filter(
    x => !S.checked[x.id]
  ).length;

  const strip = R.map((x, i) => {
    const cls = S.checked[x.id]
      ? 'done'
      : (i === k ? 'now' : '');

    const lab = S.checked[x.id]
      ? '✓'
      : (i + 1);

    return `<li class="stop ${cls}">
      <button type="button"
        class="stopbtn"
        data-act="stop"
        data-i="${i}">
        <span class="n">${lab}</span>
        <span class="pp">${pct(x.p)}%</span>
      </button>
    </li>`
    + (i < R.length - 1
      ? `<li class="arr" aria-hidden="true">${ARROW}</li>`
      : '');
  }).join('');

  const legs = R.map((x, i) => {
    const done = S.checked[x.id];
    const ok = done && S.pick[x.id] === x.answer;

    const st = done
      ? (ok ? '완료 · 정답' : '완료 · 오답')
      : (i === k ? '안내 중' : '대기');

    return `<li class="${i === k ? 'now' : ''}">
      <button type="button"
        class="legbtn"
        data-act="stop"
        data-i="${i}">
        <span class="n">${i + 1}</span>
        <span class="t">
          <span>${h(x.concept_name)}</span>
          <small class="mono">
            예상 ${pct(x.p)}% · ZPD 차 ${x.delta.toFixed(2)}
          </small>
        </span>
        <span class="st">${st}</span>
      </button>
    </li>`;
  }).join('');

  const arrive = left === 0
    ? `<div class="card arrive">
        <h2 tabindex="-1">도착했어요</h2>
        <p>
          추천 문항 ${R.length}개를 모두 풀었고
          ${R.filter(x => S.pick[x.id] === x.answer).length}개를 맞혔어요.
        </p>
        <div class="cta-row">
          <button class="btn ghost" data-act="to-report" type="button">
            리포트 다시 보기
          </button>
          <button class="btn" data-act="home" type="button">
            ${HOME}처음으로
          </button>
        </div>
      </div>`
    : '';

  return `<div class="stack">

    <section class="sec">
      <div class="sechead">
        <p class="eyebrow">내비게이션</p>
        <h1 tabindex="-1">풀이 순서 안내</h1>
        <p class="muted">
          예상 정답률이 ZPD ${a.meta.zpd.toFixed(2)}에 가까운 순서대로 안내합니다.
        </p>
      </div>

      <div class="eta">
        <span>남은 문항 <b>${left}</b></span>
        <span class="muted">
          예상 소요 약 <b>${left * 2}</b>분
        </span>
      </div>

      <div>
        <div class="endcap">
          <span>출발</span>
          <span>도착</span>
        </div>
        <ol class="route" aria-label="풀이 순서">
          ${strip}
        </ol>
      </div>
    </section>

    ${arrive}

    <section class="sec">
      <div class="card grid">
        <div class="metaline">
          <span class="eyebrow">${k + 1}번째 안내</span>
          <span class="tag">${h(q.concept_name)}</span>
          <span class="tag zpd">${zoneTag(q)}</span>
        </div>

        <p class="mono">
          예상 정답률 <b>${pct(q.p)}%</b>
          <span class="muted">
            · ZPD ${a.meta.zpd.toFixed(2)}과 차이 ${q.delta.toFixed(2)}
          </span>
        </p>

        ${qBlock(q)}

        ${S.checked[q.id] && k < R.length - 1
          ? `<div class="cta-row">
              <button class="btn"
                data-act="next-stop"
                type="button">
                다음 문항으로 이동 ${ARROW}
              </button>
            </div>`
          : ''
        }
      </div>
    </section>

    <section class="sec">
      <h2>전체 경로</h2>
      <ol class="legs">${legs}</ol>
    </section>

    <div class="cta-row">
      <button class="btn ghost" data-act="to-report" type="button">
        리포트로 돌아가기
      </button>
      <button class="btn ghost" data-act="home" type="button">
        ${HOME}처음으로 돌아가기
      </button>
    </div>

  </div>`;
}


/* ───────── 버튼 클릭 처리 ───────── */

document.addEventListener('click', e => {
  const b = e.target.closest('[data-act]');
  if (!b) return;

  const d = b.dataset;
  const act = d.act;

  if (act === 'start') {
    start();
  }

  else if (act === 'retry') {
    S.retry?.();
  }

  else if (act === 'prev') {
    S.i = Math.max(0, S.i - 1);
    draw(true);
  }

  else if (act === 'next') {
    S.i = Math.min(S.diag.length - 1, S.i + 1);
    draw(true);
  }

  else if (act === 'jump') {
    S.i = +d.i;
    draw(true);
  }

  else if (act === 'submit') {
    if (S.ans.every(x => x !== null)) {
      submit();
    }
  }

  else if (act === 'check') {
    S.checked[d.qid] = true;
    draw();
  }

  else if (act === 'go-navi') {
    S.stop = 0;
    go('navi');
  }

  else if (act === 'stop') {
    S.stop = +d.i;
    draw(true);
  }

  else if (act === 'next-stop') {
    S.stop = Math.min(
      S.a.recommended.length - 1,
      S.stop + 1
    );

    draw(true);
    window.scrollTo({ top: 0 });
  }

  else if (act === 'to-report') {
    go('report');
  }

  else if (act === 'home') {
    if (
      S.view === 'quiz' &&
      S.ans.some(x => x !== null) &&
      !S.confirm
    ) {
      S.confirm = true;
      draw();
      window.scrollTo({ top: 0 });
    } else {
      goHome();
    }
  }

  else if (act === 'home-yes') {
    goHome();
  }

  else if (act === 'home-no') {
    S.confirm = false;
    draw();
  }
});


/* ───────── 답안 선택 처리 ───────── */

document.addEventListener('change', e => {
  const t = e.target;

  if (t.type !== 'radio') return;

  if (t.dataset.scope === 'quiz') {
    S.ans[S.i] = +t.value;
  }

  else if (t.dataset.scope === 'cand') {
    S.pick[t.dataset.qid] = +t.value;
  }

  draw();

  $('v-' + S.view)
    .querySelector('input:checked')
    ?.focus({ preventScroll: true });
});


console.log('ZPD 내비 앱 로드 완료');

const originalMockAnalysis = makeMockAnalysis;
makeMockAnalysis = function (answers) {
  const a = originalMockAnalysis(answers);
  a.recommended.sort((x, y) => x.delta - y.delta);
  a.meta.analysis_status = {
    bank: 'browser_mock', bkt: 'fallback', dkt: 'fallback',
    errors: ['브라우저 목업 진단입니다. 학습 BKT·DKT 결과가 아니며, 추천 문항도 화면 테스트용입니다.']
  };
  return a;
};

const originalStart = start;
start = async function () {
  // 이전 서버 장애 때문에 목업 모드에 영구적으로 머물지 않도록 재시도.
  if (MOCK_MODE) S.diag = [];
  S.a = null;
  S.pick = {};
  S.checked = {};
  await originalStart();
};

submit = async function () {
  if (S.view !== 'quiz' || !S.diag.length || S.ans.some(x => x === null)) return;
  const job = ++S.job;
  go('loading');

  try {
    const answers = S.diag.map((q, i) => ({ id: String(q.id), choice: S.ans[i] }));

    // API 호출(또는 목업 계산)과 최소 2초(2000ms) 대기를 병렬로 실행
    const [a] = await Promise.all([
      MOCK_MODE
        ? Promise.resolve(makeMockAnalysis(answers))
        : api('/api/analyze', { answers }),
      new Promise(resolve => setTimeout(resolve, 2000))
    ]);

    if (job !== S.job) return;
    if (!a || !Array.isArray(a.concepts) || !a.concepts.length ||
        !Array.isArray(a.recommended) || !a.meta ||
        !a.meta.analysis_status) {
      throw new Error('서버 분석 응답이 수정된 형식과 다릅니다. main.py 교체·재시작을 확인해 주세요.');
    }

    S.a = a;
    S.stop = 0;
    S.pick = {};
    S.checked = {};

    const status = a.meta.analysis_status;
    console.group('[ZPD] 분석 상태');
    console.log('문제은행:', status.bank);
    console.log('BKT:', status.bkt);
    console.log('DKT:', status.dkt);
    console.log('개념별 BKT:', status.bkt_concepts || {});
    for (const reason of status.errors || []) console.warn(reason);
    if (status.bkt !== 'trained' || status.dkt !== 'trained') {
      console.warn('대체 계산값은 실제 학습 모델의 예측이나 성능 검증 결과가 아닙니다.');
    }
    console.log('전체 상태:', status);
    console.groupEnd();

    go('report');
  } catch (e) {
    if (job !== S.job) return;
    const message = e instanceof Error ? e.message : String(e);
    fail(new Error('분석 요청 실패: ' + message + '\n실제 문항을 목업 정답표로 채점하지 않았습니다. 서버 연결을 복구한 뒤 다시 시도하거나 처음으로 돌아가 주세요.'), () => {
      go('quiz');
      return submit();
    });
  }
};

const originalReport = vReport;
vReport = function () {
  const a = S.a;
  if (!a.recommended.length) {
    return `<div class="stack"><h1 tabindex="-1">개념별 숙달도</h1>
      <p>${a.total}문항 중 ${a.correct}문항 정답</p>${chartHTML(a)}
      <div class="card"><h2>추천 후보 없음</h2><p>최저 숙달 개념의 미풀이 문항이 없어 다른 개념이나 이미 푼 문항을 대신 추천하지 않았습니다. 문제은행에 해당 개념 문항을 추가해 주세요.</p></div>
      <button class="btn ghost" data-act="home" type="button">처음으로</button></div>`;
  }
  // 기존 '분석 방식 보기'에 실제 모델인 것처럼 보이는 일반 설명은 바꿔 준다.
  const content = originalReport().replace(/<details>[\s\S]*?<\/details>/, `<details>
    <summary>분석 방식 보기</summary>
    <p>BKT: 학습자의 풀이 내용을 분석하여 정확히 매칭되는 학습 개념 파라미터로 숙달도를 갱신한 뒤 최저 숙달 개념을 진단하고, 추천 후보 문항을 정리합니다.</p>
    <p>DKT: 추천 후보 문항 각각에 대한 정답 확률을 예측하여 목표 정답 확률인 0.7과의 차이가 작은 순서대로 문항을 추천합니다.</p>
    <p>※모델 분석 실패 시 수식을 통해 수기로 계산될 수 있습니다.</p>
  </details>`);
  return content;
};

console.log('모델 연결 상태 표시 및 안전한 폴백 패치 적용 완료');
