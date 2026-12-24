// 수강계획 도우미 — 화면 로직. 판정은 서버(/api/evaluate)가 하고, 이수내역은 localStorage에만 둔다.
{
const $ = (s, el = document) => el.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const g = n => String(Math.round(n * 10) / 10);
const nospace = s => s.replace(/\s+/g, '');
const CS = '컴퓨터공학전공';
const KEY = (y, d = S.dept) => d === CS ? `sugang:v1:${y}` : `sugang:v1:${d}:${y}`;
const VIEWS = ['home', 'taken', 'grad', 'plan', 'courses', 'chat'];

const S = {
  depts: [], dept: '컴퓨터공학전공', years: [], year: null, cat: null, byCode: {}, d: null, rep: null, view: 'home',
  ui: { tab: 'major', q: '', cq: '', kind: 'all', grade: 'all', status: 'all', focus: 'balanced', rec: null },
  chat: { on: null, log: [], busy: false, draft: '', id: 0 },
  bulk: [], paste: null, install: null, offline: false,
};

// 용어 설명 — 밑줄 친 용어를 누르면 아래에서 설명이 올라온다
const GLOSS = {
  학번: '입학년도예요. 교육과정과 졸업요건은 입학년도 기준이고, 전과·재입학하면 그 시점 학년의 교육과정을 따라요(교양필수는 최초 입학년도 기준).',
  전공필수: '반드시 모두 들어야 하는 전공 과목이에요. 학부 1학년 과목도 포함돼요. 하나라도 빠지면 졸업할 수 없어요.',
  전공선택: '전공 학점으로 인정되는 선택 과목이에요. 전공필수와 합쳐 학과의 단수전공 기준 학점(예: 컴퓨터공학전공 72학점)을 채워요.',
  크로스리스팅: '다른 학과 과목이지만 내 전공 학점으로 인정되는 과목이에요. 재학 중 21학점까지만 전공으로 인정되고, 넘는 학점은 일반선택이 돼요.',
  교직: '교원자격(교직과정) 과목이에요. 전공 학점에는 들어가지 않아요.',
  교양필수: '모든 학생이 영역별로 채워야 하는 교양이에요(건학이념·인성, 외국어, 고전읽기, AI·SW 등). 기준은 최초 입학년도예요.',
  일반선택: '전공·교양필수 말고 자유롭게 듣는 과목이에요. 졸업 학점을 채우는 데 쓰여요. 이 앱의 과목 목록에는 없어서 학점을 직접 넣어요.',
  졸업인증제: '학점과 별개인 졸업요건이에요. 사회봉사 32시간과 학과지정요건(자격증·프로젝트 등, 학과마다 달라요)을 채워야 해요. 이 앱은 자동으로 판정하지 않고 직접 체크해요.',
  '목록 밖 과목': '이 앱의 과목 목록(우리 학과 교육과정·교양)에 없는 과목이에요. 일반선택, 타전공, 학점인정 과목 등의 학점을 직접 더해요.',
};
const term = (w, label = w) => `<button type="button" class="term" data-term="${esc(w)}">${esc(label)}</button>`;

function blank() { return { taken: [], extra: 0, cert: {}, plan: {}, start: '1-1', max: 18 }; }
function load(y) {
  try { return { ...blank(), ...JSON.parse(localStorage.getItem(KEY(y)) || '{}') }; } catch { return blank(); }
}
function save() {
  try { localStorage.setItem(KEY(S.year), JSON.stringify(S.d)); localStorage.setItem('sugang:v1:year', S.year); localStorage.setItem('sugang:v1:dept', S.dept); } catch {}
}
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.classList.add('on');
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove('on'), 2400);
}
async function api(path, body) {
  const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}
const payload = () => ({ year: S.year, dept: S.dept, taken: S.d.taken, extra_credits: +S.d.extra || 0, cert: S.d.cert, plan: S.d.plan });

// ---------- 상태 바꾸기 ----------
const slotOf = code => Object.keys(S.d.plan).find(s => S.d.plan[s].includes(code)) || '';
const isTaken = code => S.d.taken.includes(code);
const slotName = s => `${s[0]}학년 ${s[2]}학기`;
const slotsFrom = () => S.cat.slots.slice(Math.max(0, S.cat.slots.indexOf(S.d.start)));

function unplan(code) {
  for (const s of Object.keys(S.d.plan)) {
    S.d.plan[s] = S.d.plan[s].filter(c => c !== code);
    if (!S.d.plan[s].length) delete S.d.plan[s];
  }
}
function setTaken(code, on) { setTakenMany([code], on); }
function setTakenMany(codes, on) {
  const set = new Set(codes);
  S.d.taken = S.d.taken.filter(c => !set.has(c));
  if (on) for (const c of codes) { S.d.taken.push(c); unplan(c); }
  changed();
}
function setPlan(code, slot) {
  unplan(code);
  if (slot) { S.d.taken = S.d.taken.filter(c => c !== code); (S.d.plan[slot] ||= []).push(code); }
  changed();
}
let timer;
function changed() { save(); clearTimeout(timer); timer = setTimeout(evaluate, 120); }
const REP = (y, d = S.dept) => d === CS ? `sugang:v1:rep:${y}` : `sugang:v1:rep:${d}:${y}`;
async function evaluate() {
  try {
    S.rep = await api('/api/evaluate', payload());
    S.offline = false;
    try { localStorage.setItem(REP(S.year), JSON.stringify(S.rep)); } catch {}
  } catch (e) {
    // 오프라인이면 마지막으로 계산한 결과를 보여 준다
    S.offline = true;
    if (!S.rep) try { S.rep = JSON.parse(localStorage.getItem(REP(S.year))); } catch {}
    if (!S.rep) { $('#loading').textContent = '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.'; return; }
    console.error(e);
  }
  $('#offline').hidden = !S.offline;
  render();
}

// ---------- 공통 조각 ----------
function meter(cur, plan, req) {
  if (!req) return '';
  const a = Math.min(cur / req, 1) * 100, b = Math.max(Math.min(plan / req, 1) * 100 - a, 0);
  return `<div class="meter" role="img" aria-label="${g(cur)} / ${g(req)}"><b style="width:${a}%"></b><b style="width:${b}%"></b></div>`;
}
const legend = () => `<div class="legend"><span><i style="background:var(--done)"></i>이수</span><span><i style="background:var(--plan)"></i>계획</span><span><i style="background:var(--track)"></i>남음</span></div>`;
function kindTag(c) {
  if (c.category !== '교양') return `<button type="button" class="tag ${esc(c.category)}" data-term="${esc(c.category)}">${esc(c.category)}</button>`;
  return `<span class="tag">${esc(c.section.replace(/\s+/g, ''))}</span>`;
}
function semText(c) {
  const [a, b] = c.offered;
  return a && b ? '1·2학기 개설' : a ? '1학기 개설' : '2학기 개설';
}
function planSelect(c) {
  const cur = slotOf(c.code);
  const opts = slotsFrom().map(s => `<option value="${s}" ${s === cur ? 'selected' : ''}>${s} ${c.offered[+s[2] - 1] ? '' : '(미개설)'}</option>`).join('');
  return `<select data-plan="${esc(c.code)}" aria-label="${esc(c.name)} 계획 학기"><option value="">${cur ? '계획 빼기' : '+ 학기에'}</option>${opts}</select>`;
}
function row(c, { plan = true } = {}) {
  const done = isTaken(c.code), slot = slotOf(c.code);
  return `<div class="row ${done ? 'is-done' : ''}">
    <input type="checkbox" class="tick" data-code="${esc(c.code)}" ${done ? 'checked' : ''} aria-label="${esc(c.name)} 이수">
    <div><div class="nm">${esc(c.name)}</div>
      <div class="meta">${kindTag(c)}${slot ? `<span class="tag planned">${slot} 계획</span>` : ''}<span>${semText(c)}</span><span>${esc(c.code)}</span></div></div>
    <div style="display:grid;gap:4px;justify-items:end"><span class="cr">${g(c.credits)}학점</span>${plan && !done ? planSelect(c) : ''}</div>
  </div>`;
}
function checksOf(rep) { return Object.fromEntries(rep.groups.flatMap(gr => gr.checks.map(c => [c.label, c]))); }
function shortText(group, c) {
  if (group === '졸업인증제') return c.ok ? '확인' : '미확인';
  if (c.missing.length) return `${c.missing.length}과목 남음`;
  return c.ok ? '충족' : `${g(c.required - c.earned)}학점 부족`;
}

// ---------- 홈 ----------
function planText() {
  const lines = [`[수강계획] ${S.year}학번 ${S.cat.credits.department}`];
  for (const s of S.cat.slots) {
    const cs = (S.d.plan[s] || []).map(k => S.byCode[k]).filter(Boolean);
    if (!cs.length) continue;
    lines.push('', `${slotName(s)} (${g(cs.reduce((a, c) => a + c.credits, 0))}학점)`);
    for (const c of cs) lines.push(`- ${c.name} (${g(c.credits)}학점, ${c.category === '교양' ? c.section.replace(/\s+/g, '') : c.category})`);
  }
  return lines.length > 1 ? lines.join('\n') : '';
}
function renderHome() {
  const cur = S.rep.current, pl = S.rep.planned, C = checksOf(cur), P = checksOf(pl);
  const grp = (rep, n) => rep.groups.find(x => x.name === n).checks;
  const la = rep => grp(rep, '교양필수').reduce((a, c) => [a[0] + Math.min(c.earned, c.required), a[1] + c.required], [0, 0]);
  const [laC, laR] = la(cur), [laP] = la(pl);
  const certs = grp(cur, '졸업인증제');
  const tot = C['졸업 학점'], maj = C['전공 학점 (단수전공)'], req = C['전공필수 과목'];
  const card = (k, v, r, p, n, hash) => `<div class="card stat"><span class="k">${k}</span>
    <a href="#${hash}" style="color:inherit;text-decoration:none;display:grid;gap:8px"><span class="v">${g(v)}<small> / ${g(r)}</small></span>${meter(v, p, r)}<span class="n">${n}</span></a></div>`;
  const todo = cur.groups.flatMap(gr => gr.checks.filter(c => !c.ok).map(c => ({ gr: gr.name, c })));
  const empty = !S.d.taken.length;
  const next = (S.d.plan[S.d.start] || []).map(k => S.byCode[k]).filter(Boolean);
  const nextCr = next.reduce((a, c) => a + c.credits, 0);
  const ios = /iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone;
  const installed = matchMedia('(display-mode: standalone)').matches;
  $('#v-home').innerHTML = `
    <div class="hero"><div><p class="sub" style="margin:0">${S.year}${term('학번')} · ${esc(S.cat.credits.department)}</p>
      <h1>${cur.ok ? '졸업요건을 모두 채웠어요' : empty ? '들은 과목부터 체크해 보세요' : `졸업까지 ${todo.length}개 요건이 남았어요`}</h1></div>
      <span class="pill ${cur.ok ? 'ok' : pl.ok ? 'plan' : 'no'}">${cur.ok ? '충족' : pl.ok ? '계획대로면 충족' : '미충족'}</span></div>
    ${empty ? `<ol class="steps" style="margin-bottom:16px">
      <li><a class="card" href="#taken"><b>들은 과목 입력</b><br><span class="hint">학기별로 한 번에 체크하거나, 성적표를 복사해 붙여넣으면 자동으로 찾아 줘요.</span></a></li>
      <li><a class="card" href="#grad"><b>졸업요건 확인</b><br><span class="hint">영역별로 몇 학점·어떤 과목이 남았는지 봅니다.</span></a></li>
      <li><a class="card" href="#plan"><b>남은 학기 계획</b><br><span class="hint">남은 과목을 학기에 자동으로 배치하고 고칩니다.</span></a></li></ol>
      <p class="hint" style="margin:-4px 0 16px">처음 설정(학번 · 학과 · 다음 학기)을 다시 하려면 <button type="button" class="term" data-act="welcome">여기</button>를 누르세요.</p>` : ''}
    <div class="grid">
      ${card('졸업 학점', tot.earned, tot.required, P['졸업 학점'].earned, `${term('목록 밖 과목')} ${g(+S.d.extra || 0)}학점 포함`, 'grad')}
      ${card(`전공 학점`, maj.earned, maj.required, P['전공 학점 (단수전공)'].earned, `${term('전공필수')} ${req.earned}/${req.required}과목`, 'grad')}
      ${card(term('교양필수'), laC, laR, laP, `${grp(cur, '교양필수').filter(c => c.ok).length}/${grp(cur, '교양필수').length}개 영역 충족`, 'grad')}
      ${card(term('졸업인증제'), certs.filter(c => c.ok).length, certs.length, certs.filter(c => c.ok).length, certs.length > 1 ? '사회봉사 · 학과지정요건 (직접 체크)' : '사회봉사 (직접 체크)', 'grad')}
    </div>${legend()}
    ${empty ? '' : `<h2>다음 학기(${slotName(S.d.start)})에 들을 과목</h2><div class="card next">
      ${next.length ? `<div class="list">${next.map(c => `<div class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="nm">${esc(c.name)}</div>
        <div class="meta">${kindTag(c)}<span>${g(c.credits)}학점</span></div></div><span class="cr">${c.offered[+S.d.start[2] - 1] ? '' : '미개설 학기'}</span></div>`).join('')}</div>
        <div class="tools" style="margin:0;justify-content:space-between"><span class="hint">합계 ${g(nextCr)}학점</span>
          <span style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn" data-act="copyplan">계획 복사</button><a class="btn" href="#plan" style="display:inline-flex;align-items:center;text-decoration:none;color:inherit">학기 플랜 열기</a></span></div>`
      : `<p class="hint" style="margin:0">아직 계획이 없어요. 남은 요건을 채울 과목을 학기마다 자동으로 넣어 볼까요?</p>
        <div><button class="btn primary" data-act="suggest">남은 과목 자동으로 채우기</button></div>`}</div>`}
    ${todo.length ? `<h2>지금 채워야 할 것</h2><div class="card"><ul class="todo">${todo.slice(0, 8).map(({ gr, c }) =>
      `<li><span>${esc(c.label)} <span class="hint">· ${esc(gr)}</span></span><b>${shortText(gr, c)}</b></li>`).join('')}</ul>
      <p class="hint" style="margin:12px 0 0"><a href="#grad">졸업요건</a>에서 요건을 누르면 남은 과목이 보여요.</p></div>` : ''}
    ${installed ? '' : S.install || ios ? `<h2>휴대폰 홈 화면에 추가</h2><div class="card install">
      <span class="hint">${S.install ? '앱처럼 바로 열 수 있고, 인터넷이 끊겨도 마지막 결과를 볼 수 있어요.' : 'Safari 아래쪽 공유 버튼 → "홈 화면에 추가"를 누르면 앱처럼 열 수 있어요.'}</span>
      ${S.install ? '<button class="btn primary" data-act="install">홈 화면에 추가</button>' : ''}</div>` : ''}
    <h2>공식 확인</h2><div class="card hint">이 결과는 교육과정편람을 바탕으로 계산한 참고용입니다. 대체과목·학점인정·전과 같은 예외는 반영하지 못해요.
      최종 판정은 <b>DCU e-Advisor → 학적 → 졸업</b>과 학과 사무실에서 확인하세요.</div>`;
}

// ---------- 이수 입력 ----------
const groupBy = (arr, key) => arr.reduce((m, x) => ((m[key(x)] ||= []).push(x), m), {});
const match = (c, q) => !q || nospace(c.name + c.code + c.section).toLowerCase().includes(nospace(q).toLowerCase());
function bulkBtn(cs) {
  const i = S.bulk.push(cs.map(c => c.code)) - 1, all = cs.every(c => isTaken(c.code));
  return `<button type="button" class="mini" data-bulk="${i}" data-on="${all ? '' : 1}">${all ? '모두 해제' : '모두 체크'}</button>`;
}
function pasteResult() {
  const r = S.paste;
  if (!r) return '';
  const fresh = r.found.filter(f => !isTaken(f.code));
  return `<div class="res">
    <p style="margin:0"><b>${r.found.length}과목</b>을 찾았어요${fresh.length < r.found.length ? ` (이미 체크된 ${r.found.length - fresh.length}과목 포함)` : ''}.
      체크하지 않을 과목은 선택을 풀어 주세요.${r.found.some(f => f.via === 'fuzzy') ? ' 비슷한 이름으로 찾은 과목은 맞는지 보고 직접 체크해 주세요.' : ''}</p>
    ${r.found.length ? `<div class="list">${r.found.map(f => { const c = S.byCode[f.code]; return `<label class="row" style="cursor:pointer">
      <input type="checkbox" class="tick" data-pick="${esc(f.code)}" ${isTaken(f.code) ? 'checked disabled' : f.via === 'fuzzy' ? '' : 'checked'}>
      <div><div class="nm">${esc(c.name)}</div><div class="meta">${kindTag(c)}<span>${f.via === 'name' ? '과목명으로 찾음' : f.via === 'fuzzy' ? '' : esc(c.code)}</span>${f.via === 'fuzzy' ? `<span class="tag warn" title="${esc(f.line)}">비슷한 이름 · 맞으면 체크</span>` : ''}${isTaken(f.code) ? '<span class="tag done">이미 체크됨</span>' : ''}</div></div>
      <span class="cr">${g(c.credits)}학점</span></label>`; }).join('')}</div>
      <div><button class="btn primary" data-act="applypaste" ${fresh.length ? '' : 'disabled'}>선택한 과목 체크하기</button></div>` : ''}
    ${r.failed.length ? `<div><p class="hint" style="margin:0 0 4px">F·NP 성적으로 보여 뺀 줄 ${r.failed.length}개</p><ul>${r.failed.map(f => `<li>${esc(f.line)}</li>`).join('')}</ul></div>` : ''}
    ${r.unknown.length ? `<div><p class="hint" style="margin:0 0 4px">과목번호는 있지만 목록에 없는 줄 ${r.unknown.length}개 — 일반선택·타전공 과목이면 아래 ${term('목록 밖 과목')} 학점에 직접 더하세요.</p>
      <ul>${r.unknown.map(l => `<li>${esc(l)}</li>`).join('')}</ul></div>` : ''}
  </div>`;
}
function renderTaken() {
  const v = $('#v-taken');
  if (v.dataset.y !== String(S.year)) {
    v.dataset.y = S.year; S.paste = null;
    v.innerHTML = `<h1>이수 입력</h1><p class="sub">들은 과목을 체크하세요. 체크하면 바로 졸업요건에 반영되고, 이 브라우저에만 저장됩니다.</p>
      <details class="card paste" id="paste"><summary>성적표 붙여넣기 · 사진으로 한 번에 입력</summary>
        <p class="hint" style="margin:10px 0 0">성적 조회 표를 복사해 붙여넣거나, <b>성적 화면을 찍은 사진·스크린샷</b>을 넣으세요. 과목번호나 과목명으로 찾아요.
          사진은 이 브라우저 안에서 글자를 읽고, 어디로도 보내지 않아요.</p>
        <div class="tools" style="margin:12px 0 0">
          <label class="btn" style="display:inline-flex;align-items:center">사진 · 스크린샷 넣기<input type="file" id="ocr-file" accept="image/*" multiple hidden></label>
          <span class="hint pc-only">또는 스크린샷을 Ctrl+V로 붙여넣거나 이 칸에 끌어다 놓으세요.</span></div>
        <p class="hint" id="ocr-status" role="status" aria-live="polite" style="margin:8px 0 0"></p>
        <textarea id="paste-text" placeholder="예) 2026 1학기 111532 소프트웨어실무영어 전공필수 2 A+&#10;사진을 넣으면 읽은 글자가 여기에 들어와요. 틀린 글자는 고친 뒤 [과목 찾기]를 누르세요." aria-label="성적표 붙여넣기"></textarea>
        <div class="tools" style="margin:0"><button class="btn primary" data-act="parse">과목 찾기</button><button class="btn" data-act="clearpaste">지우기</button></div>
        <div id="paste-res"></div></details>
      <div class="tools"><div class="seg" role="group" aria-label="과목 종류">
        <button data-tab="major">전공 <span id="cnt-major"></span></button><button data-tab="general">교양 <span id="cnt-general"></span></button></div>
        <input type="search" id="tq" placeholder="과목명·과목번호 검색" aria-label="과목 검색" value="${esc(S.ui.q)}"></div>
      <p class="hint" id="taken-hint"></p>
      <div id="taken-list"></div>
      <div class="card extra"><label for="extra"><b>${term('목록 밖 과목')} 학점</b><br><span class="hint">${term('일반선택')}, 타전공, 학점인정 등. 졸업 학점에만 더해요.</span></label>
        <input type="number" id="extra" min="0" max="200" step="1" inputmode="numeric"></div>
      <div class="tools"><button class="btn" data-act="welcome">처음 설정 다시 하기</button><button class="btn" data-act="export">백업 파일 받기</button>
        <label class="btn" style="display:inline-flex;align-items:center">백업 불러오기<input type="file" id="import" accept="application/json" hidden></label>
        <button class="btn danger" data-act="reset">이 학번 기록 모두 지우기</button></div>`;
  }
  $('#extra').value = S.d.extra || 0;
  $('#paste-res').innerHTML = pasteResult();
  for (const b of v.querySelectorAll('[data-tab]')) b.setAttribute('aria-pressed', b.dataset.tab === S.ui.tab);
  const majors = S.cat.courses.filter(c => c.category !== '교양'), gens = S.cat.courses.filter(c => c.category === '교양');
  const n = list => list.filter(c => isTaken(c.code)).length;
  $('#cnt-major').textContent = n(majors) ? `${n(majors)}` : '';
  $('#cnt-general').textContent = n(gens) ? `${n(gens)}` : '';
  const q = S.ui.q;
  S.bulk = [];
  let html = '';
  if (S.ui.tab === 'major') {
    $('#taken-hint').innerHTML = `교육과정의 권장 학년·학기 순서예요. 이미 지난 학기는 "모두 체크"로 한 번에 넣고, 안 들은 과목만 풀어 주세요.
      구분: ${term('전공필수')} · ${term('전공선택')} · ${term('크로스리스팅')} · ${term('교직')}`;
    const groups = groupBy(majors.filter(c => match(c, q)).sort((a, b) => a.rec - b.rec), c => `${c.year}학년 ${c.semester.replace(',', '·')}학기`);
    html = Object.entries(groups).map(([k, cs]) => `<div class="group"><h3>${esc(k)}<span class="cnt">${n(cs)} / ${cs.length}</span>${bulkBtn(cs)}</h3>
      <div class="list">${cs.map(c => row(c)).join('')}</div></div>`).join('');
  } else {
    $('#taken-hint').innerHTML = `${term('교양필수')} 영역(기초교양 · 건학이념 및 인성)이 먼저 펼쳐져 있어요. 교양은 과목이 많아서 검색이나 성적표 붙여넣기가 편해요.`;
    const req = s => /^(기초교양|건학)/.test(nospace(s));
    const groups = groupBy(gens.filter(c => match(c, q)), c => c.section);
    const keys = Object.keys(groups).sort((a, b) => req(b) - req(a) || a.localeCompare(b, 'ko'));
    html = keys.map(k => {
      const cs = groups[k], open = q || req(k) || n(cs);
      return `<details class="group" ${open ? 'open' : ''}><summary>${esc(k)}<span class="cnt">${n(cs)} / ${cs.length}</span></summary>
        <div class="list">${cs.map(c => row(c)).join('')}</div></details>`;
    }).join('');
  }
  $('#taken-list').innerHTML = html || `<p class="more">"${esc(q)}"에 맞는 과목이 없어요.</p>`;
}

// ---------- 졸업요건 ----------
function renderGrad() {
  const P = checksOf(S.rep.planned), cert = S.cat.certification;
  const block = (gr, c) => {
    const p = P[c.label], cls = c.ok ? 'ok' : p.ok ? 'pl' : 'no';
    const cand = c.candidates.map(k => S.byCode[k]).filter(Boolean);
    const unit = c.label === '전공필수 과목' ? '과목' : gr.name === '졸업인증제' ? '' : '학점';
    let body = '';
    if (gr.name === '졸업인증제') body = '';
    else if (c.self_key) body = `<p class="hint">이 요건은 교육과정편람 교양 과목표에 과목이 없어 자동으로 판정하지 못해요. e-Advisor에서 확인하고 직접 체크하세요.</p>
      <label><input type="checkbox" class="tick" data-cert="${esc(c.self_key)}" ${S.d.cert[c.self_key] ? 'checked' : ''}><span>이수했어요</span></label>`;
    else if (c.label === '졸업 학점') body = `<p class="hint">체크한 과목과 <a href="#taken">목록 밖 과목 학점</a>을 합친 값이에요. 일반선택 과목은 목록에 없어 직접 넣어야 합니다.</p>`;
    else if (!c.ok && cand.length) body = `<p class="hint">${c.label === '전공필수 과목' ? '남은 전공필수 과목' : '이 영역을 채울 수 있는 과목'} (${cand.length})</p>
      <div class="list">${cand.slice(0, 25).map(x => row(x)).join('')}</div>
      ${cand.length > 25 ? `<p class="more">외 ${cand.length - 25}과목은 <a href="#courses">과목 찾기</a>에서 볼 수 있어요.</p>` : ''}`;
    if (!c.ok) body += `<div class="ask"><button type="button" class="btn" data-ask="${esc(c.label)}">AI에게 물어보기</button></div>`;
    return `<details class="chk ${cls}"><summary>
      <div class="hd"><span class="lb">${esc(c.label)}</span><span class="pill ${cls === 'ok' ? 'ok' : cls === 'pl' ? 'plan' : 'no'}">${cls === 'pl' ? '계획대로면 충족' : shortText(gr.name, c)}</span></div>
      ${unit ? `${meter(c.earned, p.earned, c.required)}<div class="hd"><span class="dt">${esc(c.detail)}</span>
      <span class="num">${g(c.earned)}${p.earned > c.earned ? ` (+계획 ${g(p.earned - c.earned)})` : ''} / ${g(c.required)}${unit}</span></div>` : ''}
      </summary>${body ? `<div class="body">${body}</div>` : ''}</details>`;
  };
  const dept = cert.department || {}, ss = cert.social_service || {};
  const hasDept = Object.keys(dept).length > 0, applies = hasDept && S.year >= (dept.applies_from_year ?? 0);
  const box = (key, text) => `<label><input type="checkbox" class="tick" data-cert="${esc(key)}" ${S.d.cert[key] ? 'checked' : ''}><span>${esc(text)}</span></label>`;
  const areas = applies ? (dept.areas || []) : [];
  const deptPart = !hasDept
    ? `<p class="hint" style="margin-top:14px"><b>학과지정요건</b> · 이 학과는 학과지정요건이 없어요(2026-12 학사공지 기준). 학과가 개편돼 지금 소속 학과가 다르면 그 학과 기준을 따라요.</p>`
    : !applies
      ? `<p class="hint" style="margin-top:14px"><b>학과지정요건</b> · ${dept.applies_from_year}학번부터 적용돼서 ${S.year}학번은 해당 없어요.</p>`
      : (areas.length
          ? areas.map((a, n) => `<p style="margin:14px 0 4px"><b>${esc(a.name)}</b> <span class="hint">· ${a.required ?? 1}개 이상${a.exempts_others ? " · 채우면 다른 영역 면제" : ""}</span></p>` +
              a.options.map((o, i) => box(`area${n + 1}.${i}`, o)).join('')).join('')
          : `<p style="margin:14px 0 4px"><b>학과지정요건</b> <span class="hint">· ${dept.applies_from_year}학번부터 적용</span></p>` +
            box('department', '학과지정요건을 채웠어요 (세부 항목은 학과 사무실에서 확인하세요)'))
        + (dept.note ? `<p class="hint">※ ${esc(dept.note)}</p>` : '');
  const certCard = `<div class="card certs"><p class="hint" style="margin-top:0">졸업인증제는 학점과 별개의 졸업요건입니다. 취득한 항목을 직접 체크하세요.</p>
    ${box('social_service', `사회봉사 ${ss.total_hours ?? 32}시간 이상${(ss.love_sharing_hours ?? 12) ? ` (사랑나눔봉사단 ${ss.love_sharing_hours ?? 12}시간 포함)` : ''}`)}
    ${deptPart}
    <p class="hint">인정 항목 전체와 본인 취득 현황은 e-Advisor → 학적 → 졸업 → 졸업인증제에서 확인하세요.</p></div>`;
  $('#v-grad').innerHTML = `<h1>졸업요건</h1><p class="sub">${S.year}학번 ${esc(S.cat.credits.department)} 기준 · 요건을 누르면 남은 과목이 보여요.</p>${legend()}
    ${S.rep.current.groups.map(gr => `<h2>${GLOSS[gr.name] ? term(gr.name) : esc(gr.name)}</h2><div class="req">${gr.checks.map(c => block(gr, c)).join('')}</div>
      ${gr.name === '졸업인증제' ? certCard : ''}`).join('')}`;
}

// ---------- 학기 플랜 ----------
function renderPlan() {
  const slots = S.cat.slots, si = slots.indexOf(S.d.start), pl = S.rep.planned;
  const credit = s => (S.d.plan[s] || []).reduce((a, k) => a + (S.byCode[k]?.credits || 0), 0);
  const total = checksOf(pl)['졸업 학점'];
  const unmet = pl.groups.filter(gr => !['졸업인증제', '총 이수학점'].includes(gr.name)).flatMap(gr => gr.checks.filter(c => !c.ok));
  const sem = (s, i) => {
    const cs = (S.d.plan[s] || []).map(k => S.byCode[k]).filter(Boolean), cr = credit(s);
    if (i < si && !cs.length) return '';
    return `<div class="sem ${i < si ? 'past' : ''}" data-drop="${s}"><header><b>${slotName(s)}</b><span class="${cr > S.d.max ? 'over' : 'hint'}">${g(cr)}학점${cr > S.d.max ? ' · 초과' : ''}</span></header>
      ${cs.length ? cs.map(c => `<div class="row" draggable="true" data-drag="${esc(c.code)}"><div><div class="nm">${esc(c.name)}</div><div class="meta">${kindTag(c)}<span>${g(c.credits)}학점</span>
        ${c.offered[+s[2] - 1] ? '' : `<span class="tag warn">${s[2]}학기 미개설</span>`}${c.category !== '교양' && +s[0] < +c.year ? `<span class="tag warn">권장 ${esc(c.year)}학년</span>` : ''}</div></div>
        ${planSelect(c)}</div>`).join('') : `<p class="empty">아직 비어 있어요</p>`}</div>`;
  };
  const side = unmet.map(c => {
    const cand = c.candidates.map(k => S.byCode[k]).filter(x => x && !slotOf(x.code)).slice(0, 6);
    const need = c.missing.length ? `${c.missing.length}과목` : `${g(c.required - c.earned)}학점`;
    return `<div class="need"><p>${esc(c.label)} <b>${need} 부족</b></p>${cand.length ? `<div class="list">${cand.map(x => `<div class="row" draggable="true" data-drag="${esc(x.code)}" style="grid-template-columns:minmax(0,1fr) auto">
      <div><div class="nm">${esc(x.name)}</div><div class="meta"><span>${g(x.credits)}학점</span><span>${semText(x)}</span></div></div>${planSelect(x)}</div>`).join('')}</div>` : ''}</div>`;
  }).join('');
  $('#v-plan').innerHTML = `<h1>학기 플랜</h1><p class="sub">남은 요건을 채울 과목을 학기에 배치하세요. 자동으로 채운 뒤 고쳐도 됩니다.
      <span class="pc-only">PC에서는 과목을 학기 칸으로 끌어다 놓을 수도 있어요.</span></p>
    <div class="card tools" style="gap:12px">
      <label class="year">다음에 들을 학기 <select id="start">${slots.map(s => `<option value="${s}" ${s === S.d.start ? 'selected' : ''}>${slotName(s)}</option>`).join('')}</select></label>
      <label class="year">학기당 최대 <input type="number" id="max" min="3" max="24" value="${S.d.max}" style="width:80px"> 학점</label>
      <button class="btn primary" data-act="suggest">남은 과목 자동으로 채우기</button>
      <button class="btn" data-act="copyplan" ${Object.keys(S.d.plan).length ? '' : 'disabled'}>계획 복사</button>
      <button class="btn danger" data-act="clearplan" ${Object.keys(S.d.plan).length ? '' : 'disabled'}>계획 비우기</button></div>
    <div class="verdict" style="margin-top:16px"><span class="pill ${unmet.length ? 'no' : 'plan'}">${unmet.length ? `계획을 더해도 ${unmet.length}개 요건 부족` : '전공 · 교양필수는 계획대로면 충족'}</span>
      ${total.earned < total.required ? `<span class="hint">졸업 학점까지 ${g(total.required - total.earned)}학점 더 필요 · ${term('일반선택')} 등은 직접 정해 주세요</span>` : ''}</div>
    ${recCard()}
    <div class="plan-wrap"><div class="sems">${slots.map(sem).join('')}</div>
      <aside class="side card"><h3>남은 요건</h3><p class="hint" style="margin-top:0">계획까지 반영한 결과예요.</p>${side || '<p class="hint">학점·과목 요건은 모두 채웠어요. 졸업인증제는 졸업요건 화면에서 확인하세요.</p>'}</aside></div>`;
}

// ---------- 추천 플랜 (졸업까지 학기별로, 이유와 함께) ----------
function recSlots(r) {
  const si = S.cat.slots.indexOf(S.d.start);
  return S.cat.slots.filter((s, i) => i >= si || (r.plan[s] || []).length)
    .map(s => ({ s, cs: (r.plan[s] || []).map(k => S.byCode[k]).filter(Boolean) })).filter(x => x.cs.length);
}
function recCard() {
  const r = S.ui.rec, F = S.ui.focus;
  const head = `<div class="rec-head"><div><h3>추천 플랜</h3>
      <p class="hint">졸업까지 몇 학년 몇 학기에 어떤 과목을 들으면 좋을지 짜 드려요. 전공필수와 교육과정 권장 학년, 개설 학기, 학기당 최대 학점을 지켜요.</p></div>
    <div class="tools" style="margin:0"><div class="seg" role="group" aria-label="추천 방식">
      <button data-focus="balanced" aria-pressed="${F === 'balanced'}">전공·교양 골고루</button><button data-focus="major" aria-pressed="${F === 'major'}">전공 위주</button></div>
      <button class="btn primary" data-act="recommend">${r ? '다시 만들기' : '추천 플랜 만들기'}</button></div></div>`;
  if (!r) return `<section class="card rec">${head}</section>`;
  const mine = new Set(Object.values(S.d.plan).flat());
  const sems = recSlots(r).map(({ s, cs }) => {
    const cr = cs.reduce((a, c) => a + c.credits, 0);
    return `<div class="rec-sem"><header><b>${slotName(s)}</b><span class="hint">${cs.length}과목 · ${g(cr)}학점</span></header><ul>
      ${cs.map(c => `<li><div class="nm">${esc(c.name)}</div><div class="meta">${kindTag(c)}<span>${g(c.credits)}학점</span>${mine.has(c.code) ? '<span class="tag">내 계획</span>' : ''}</div>
        ${r.reasons[c.code] ? `<p class="why">${esc(r.reasons[c.code])}</p>` : ''}</li>`).join('')}</ul></div>`;
  }).join('');
  const added = r.added.length;
  return `<section class="card rec">${head}
    <p class="rec-sum"><b>${added}과목</b>을 새로 추천했어요${r.unplaced.length ? ` · ${r.unplaced.length}과목은 학점 한도 때문에 넣지 못했어요` : ''}.
      ${r.elective_needed > 0 ? `졸업 학점까지 ${g(r.elective_needed)}학점은 ${term('일반선택')} 등으로 직접 채워 주세요.` : '이대로면 졸업 학점까지 채워져요.'}
      <span class="hint">이미 들은 과목과 지금 계획은 그대로 두었어요. 교양선택은 예시이니 원하는 과목으로 바꿔도 돼요.</span></p>
    <div class="rec-grid">${sems || '<p class="hint">더 추천할 과목이 없어요.</p>'}</div>
    <div class="tools" style="margin:14px 0 0"><button class="btn primary" data-act="applyrec" ${added ? '' : 'disabled'}>이대로 학기 플랜에 넣기</button>
      <button class="btn" data-act="copyrec">추천 플랜 복사</button><button class="btn" data-act="closerec">닫기</button></div></section>`;
}
function recText(r) {
  const lines = [`[추천 수강계획] ${S.year}학번 ${S.cat.credits.department}`];
  for (const { s, cs } of recSlots(r)) {
    lines.push('', `${slotName(s)} (${g(cs.reduce((a, c) => a + c.credits, 0))}학점)`);
    for (const c of cs) lines.push(`- ${c.name} (${g(c.credits)}학점, ${c.category === '교양' ? c.section.replace(/\s+/g, '') : c.category})${r.reasons[c.code] ? ' — ' + r.reasons[c.code] : ''}`);
  }
  lines.push('', '※ 학교 공식 서비스가 아닙니다. 최종 확인은 e-Advisor에서 하세요.');
  return lines.join('\n');
}

// ---------- 과목 찾기 ----------
function renderCourses() {
  const v = $('#v-courses'), U = S.ui;
  if (v.dataset.y !== String(S.year)) {
    v.dataset.y = S.year;
    const chips = (name, items) => `<div class="chips" role="group">${items.map(([k, t]) => `<button data-${name}="${k}">${t}</button>`).join('')}</div>`;
    v.innerHTML = `<h1>과목 찾기</h1><p class="sub">${S.year}학번 교육과정의 전공·교양 과목입니다.</p>
      <div class="tools"><input type="search" id="cq" placeholder="과목명·과목번호·영역 검색" aria-label="과목 검색" value="${esc(U.cq)}"></div>
      ${chips('kind', [['all', '전체'], ['전공필수', '전공필수'], ['전공선택', '전공선택'], ['크로스리스팅', '크로스리스팅'], ['교직', '교직'], ['reqla', '교양필수 영역'], ['교양', '교양 전체']])}
      ${chips('grade', [['all', '전 학년'], ['1', '1학년'], ['2', '2학년'], ['3', '3학년'], ['4', '4학년']])}
      ${chips('status', [['all', '전체'], ['todo', '안 들은 과목'], ['done', '이수'], ['plan', '계획']])}
      <div id="course-list"></div>`;
  }
  for (const k of ['kind', 'grade', 'status']) for (const b of v.querySelectorAll(`[data-${k}]`)) b.setAttribute('aria-pressed', b.dataset[k] === U[k]);
  const ok = c => {
    if (U.kind === 'reqla' ? !(c.category === '교양' && /^(기초교양|건학)/.test(nospace(c.section))) : U.kind !== 'all' && c.category !== U.kind) return false;
    if (U.grade !== 'all' && c.year !== U.grade) return false;
    if (U.status === 'done' && !isTaken(c.code)) return false;
    if (U.status === 'plan' && !slotOf(c.code)) return false;
    if (U.status === 'todo' && (isTaken(c.code) || slotOf(c.code))) return false;
    return match(c, U.cq);
  };
  const res = S.cat.courses.filter(ok), max = 120;
  $('#course-list').innerHTML = `<p class="hint">${res.length}과목${res.length > max ? ` · 처음 ${max}개만 보여요. 검색어로 좁혀 보세요.` : ''}</p>
    ${res.length ? `<div class="list">${res.slice(0, max).map(c => row(c)).join('')}</div>` : ''}`;
}

// ---------- 사진 · 스크린샷 글자 인식 (브라우저 안에서만) ----------
const TESS = 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js';
function loadScript(src) {
  return new Promise((ok, fail) => {
    if (window.Tesseract) return ok();
    const s = Object.assign(document.createElement('script'), { src, onload: ok, onerror: fail });
    document.head.append(s);
  });
}
async function prepImage(file) {
  // 작은 사진은 키우고, 주변 밝기로 나눠 그림자·조명 차이를 편다
  const img = await createImageBitmap(file);
  const k = Math.min(3, Math.max(1, 1800 / img.width));
  const w = Math.round(img.width * k), h = Math.round(img.height * k);
  const cv = Object.assign(document.createElement('canvas'), { width: w, height: h });
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h), px = d.data;
  const y = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0; i < w * h; i++) { y[i] = px[i * 4] * .299 + px[i * 4 + 1] * .587 + px[i * 4 + 2] * .114; sum += y[i]; }
  if (sum / (w * h) < 110) for (let i = 0; i < w * h; i++) y[i] = 255 - y[i];  // 다크 모드 화면은 뒤집는다
  let flat = 0;
  for (let i = 0; i < w * h; i++) if (y[i] > 235) flat++;
  if (flat / (w * h) > 0.45) {  // 배경이 고른 스크린샷: 대비만 높인다
    for (let i = 0; i < w * h; i++) { const v = Math.max(0, Math.min(255, (y[i] - 128) * 1.4 + 128)); px[i * 4] = px[i * 4 + 1] = px[i * 4 + 2] = v; }
    ctx.putImageData(d, 0, 0);
    return cv;
  }
  // 카메라로 찍은 사진: 그림자·조명 차이를 편다
  const I = new Float64Array((w + 1) * (h + 1));  // 적분 영상으로 주변 평균을 빠르게 구한다
  for (let r = 0; r < h; r++) {
    let row = 0;
    for (let c = 0; c < w; c++) { row += y[r * w + c]; I[(r + 1) * (w + 1) + c + 1] = I[r * (w + 1) + c + 1] + row; }
  }
  const R = Math.max(16, Math.round(w / 20));
  for (let r = 0; r < h; r++) {
    const r0 = Math.max(0, r - R), r1 = Math.min(h, r + R + 1);
    for (let c = 0; c < w; c++) {
      const c0 = Math.max(0, c - R), c1 = Math.min(w, c + R + 1);
      const mean = (I[r1 * (w + 1) + c1] - I[r0 * (w + 1) + c1] - I[r1 * (w + 1) + c0] + I[r0 * (w + 1) + c0]) / ((r1 - r0) * (c1 - c0));
      // 주변 밝기로 나눠 그림자를 편 뒤 대비를 높인다 (흑백으로 자르지는 않는다)
      const v = Math.max(0, Math.min(255, (y[r * w + c] / (mean + 1) * 235 - 128) * 1.3 + 128)), o = (r * w + c) * 4;
      px[o] = px[o + 1] = px[o + 2] = v;
    }
  }
  ctx.putImageData(d, 0, 0);
  return cv;
}
let ocrBusy = false;
async function ocrFiles(files) {
  const imgs = [...files].filter(f => f.type.startsWith('image/'));
  if (!imgs.length) return toast('사진 파일이 아니에요');
  if (ocrBusy) return toast('사진을 읽는 중이에요. 잠시만 기다려 주세요');
  ocrBusy = true;
  const st = $('#ocr-status'), box = $('#paste');
  if (box) box.open = true;
  const say = t => { if ($('#ocr-status')) $('#ocr-status').textContent = t; };
  let worker;
  try {
    say('글자 인식 도구를 준비하는 중… (처음 한 번은 약 5MB를 받아요)');
    await loadScript(TESS);
    let cur = 0;
    worker = await window.Tesseract.createWorker(['kor', 'eng'], 1, {
      logger: m => {
        const pct = Math.round((m.progress || 0) * 100);
        if (m.status === 'recognizing text') say(`사진 ${cur + 1}/${imgs.length} 읽는 중… ${pct}%`);
        else if (/load|download/i.test(m.status)) say(`글자 인식 모델 받는 중… ${pct}%`);
      },
    });
    await worker.setParameters({ preserve_interword_spaces: '1' });
    const texts = [];
    for (; cur < imgs.length; cur++) {
      say(`사진 ${cur + 1}/${imgs.length} 읽는 중…`);
      const { data } = await worker.recognize(await prepImage(imgs[cur]));
      texts.push(data.text.trim());
    }
    const ta = $('#paste-text');
    ta.value = [ta.value.trim(), ...texts].filter(Boolean).join('\n');
    S.paste = window.SugangTranscript.parse(ta.value, S.cat.courses);
    renderTaken();
    say(`사진 ${imgs.length}장을 읽었어요. 사진에서는 성적(F 등)이나 글자를 잘못 읽을 수 있으니, F를 받은 과목이 섞여 있지 않은지 확인해 주세요. 빠진 과목은 위 글자를 고친 뒤 [과목 찾기]를 다시 누르세요.`);
    if (!S.paste.found.length) toast('사진에서 과목을 찾지 못했어요. 표가 크게 나오게 다시 찍어 보세요');
  } catch (e) {
    console.error(e);
    say('사진을 읽지 못했어요. 인터넷 연결을 확인하거나(처음 한 번 인식 모델을 받아야 해요), 성적표를 복사해 붙여넣어 주세요.');
  } finally {
    ocrBusy = false;
    if (worker) worker.terminate().catch(() => {});
  }
}

// ---------- 첫 사용 안내 ----------
function guessStart(y) {
  // 오늘 날짜로 "다음에 들을 학기"를 짐작한다: 9~2월이면 다음 1학기, 3~8월이면 2학기
  const d = new Date(), m = d.getMonth() + 1;
  let ay = d.getFullYear(), sem = 2;
  if (m >= 9) { ay += 1; sem = 1; } else if (m <= 2) sem = 1;
  return `${Math.min(4, Math.max(1, ay - y + 1))}-${sem}`;
}
const W = { dept: null, year: null, start: '1-1', pre: 'req', cat: null };
function welcomeCodes() {
  if (!W.cat || W.pre === 'none') return [];
  const si = W.cat.slots.indexOf(W.start);
  return W.cat.courses.filter(c => c.category === '전공필수' || (W.pre === 'all' && c.category === '전공선택'))
    .filter(c => c.category !== '교양' && c.rec < si).map(c => c.code);
}
function renderWelcome() {
  const dlg = $('#welcome'), codes = welcomeCodes(), first = W.start === '1-1';
  dlg.innerHTML = `<form method="dialog" style="display:block">
    <h2 id="welcome-h">반가워요! 세 가지만 알려 주세요</h2>
    <p class="hint">학번과 학과에 맞는 교육과정으로 졸업요건을 계산해요. 입력한 내용은 이 브라우저에만 저장돼요.</p>
    <label class="field"><span>${term('학번')} (입학년도)</span>
      <select id="w-year">${S.years.map(y => `<option value="${y}" ${y === W.year ? 'selected' : ''}>${y}학번</option>`).join('')}</select></label>
    <label class="field"><span>학과(전공) <span class="hint">· ${W.year}학번 교육과정에 있는 학과</span></span><select id="w-dept">${deptOptions(W.dept, W.year)}</select></label>
    <label class="field"><span>다음에 들을 학기</span>
      <select id="w-start">${(W.cat?.slots || []).map(s => `<option value="${s}" ${s === W.start ? 'selected' : ''}>${slotName(s)}${s === '1-1' ? ' (신입생)' : ''}</option>`).join('')}</select></label>
    ${first ? '' : `<div class="field"><span>지난 학기 전공 과목을 미리 체크할까요?</span><div class="radios">
      ${[['req', '전공필수만 체크'], ['all', '전공필수 + 권장 전공선택 모두 체크'], ['none', '체크하지 않고 직접 입력']].map(([k, t]) =>
        `<label><input type="radio" name="w-pre" value="${k}" ${W.pre === k ? 'checked' : ''}>${t}</label>`).join('')}</div>
      <span class="hint">${W.pre === 'none' ? '이수 입력 화면에서 직접 체크해요.' : `교육과정상 ${slotName(W.start)} 전에 있는 ${codes.length}과목을 체크해요. 안 들은 과목은 나중에 풀면 돼요.`}</span></div>`}
    <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
      <button class="btn" value="skip">건너뛰기</button><button class="btn primary" value="ok">시작하기</button></div></form>`;
}
async function openWelcome() {
  W.dept = S.dept; W.year = S.year || S.years.at(-1); W.start = guessStart(W.year); W.pre = 'req';
  W.cat = S.cat && S.cat.year === W.year ? S.cat : await api(catalogUrl(W.year, W.dept));
  renderWelcome();
  const dlg = $('#welcome');
  if (!dlg.open) dlg.showModal();
}
async function finishWelcome(ok) {
  try { localStorage.setItem('sugang:v1:welcomed', '1'); } catch {}
  if (!ok) return;
  const codes = welcomeCodes(), start = W.start;
  if (W.dept !== S.dept || W.year !== S.year) await select(W.year, W.dept);
  S.d.start = start;
  if (codes.length) setTakenMany(codes, true); else changed();
  S.ui.tab = 'general';
  location.hash = '#taken';
  setTimeout(() => { const p = $('#paste'); if (p) p.open = true; }, 50);
  toast(codes.length ? `전공 ${codes.length}과목을 체크했어요. 교양은 성적표를 붙여넣거나 직접 체크하세요.` : '들은 과목을 체크해 주세요');
}

// ---------- AI 상담 (답변·검사는 서버가 한다. 대화는 저장하지 않아 새로고침하면 사라진다) ----------
const CONSENT = 'sugang:v1:ai-consent';
const consented = () => { try { return localStorage.getItem(CONSENT) === '1'; } catch { return S.chat.agreed; } };
const EXAMPLES = ['졸업까지 뭐가 남았어?', '다음 학기에 뭐 들으면 좋을까?', '재수강은 몇 번까지 할 수 있어?'];
function resetChat() { S.chat.log = []; S.chat.busy = false; S.chat.id++; }

// 답변 글: 먼저 모두 이스케이프하고, 굵게와 목록만 살린다
function answerHtml(text) {
  const line = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  return String(text).split(/\n{2,}/).map(p => p.split('\n').reduce((out, l) => {
    const m = l.match(/^\s*[-*•]\s+(.*)/), last = out.at(-1);
    if (m) { if (last?.ul) last.ul.push(m[1]); else out.push({ ul: [m[1]] }); }
    else if (l.trim()) { if (last?.p) last.p.push(l); else out.push({ p: [l] }); }
    return out;
  }, []).map(x => x.ul ? `<ul>${x.ul.map(i => `<li>${line(i)}</li>`).join('')}</ul>` : `<p>${x.p.map(line).join('<br>')}</p>`).join('')).join('');
}
function sourceHtml(s) {
  if (s.type === 'calc') return `<li>${esc(s.label)}</li>`;
  const url = /^https:\/\//.test(s.url) ? s.url : '';
  return `<li><details><summary>${esc(s.label)}</summary><p class="law">${esc(s.text)}</p>
    <p class="hint">${s.revised ? `${esc(s.revised)} 개정 · ` : ''}${esc(s.collected)} 수집${url ? ` · <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">원문 보기</a>` : ''}</p></details></li>`;
}
function turnHtml(t) {
  if (t.role === 'user') return `<div class="msg me">${esc(t.text)}</div>`;
  if (t.error) return `<div class="msg ai err" role="alert">${esc(t.text)}</div>`;
  const cs = t.courses.map(k => S.byCode[k]).filter(Boolean);
  return `<div class="msg ai">${answerHtml(t.text)}
    ${cs.length ? `<p class="hint">마음에 드는 과목은 학기를 골라 계획에 넣으세요.</p><div class="list">${cs.map(c => row(c)).join('')}</div>` : ''}
    ${t.sources.length ? `<div class="src"><b>근거</b><ul>${t.sources.map(sourceHtml).join('')}</ul></div>` : ''}
    <p class="hint notice">${esc(t.notice)}</p></div>`;
}
function renderChat() {
  const C = S.chat, v = $('#v-chat');
  const head = `<h1>AI 상담</h1><p class="sub">${S.year}학번 ${esc(S.cat.credits.department)} 기준으로, 학교 규정과 졸업 판정 결과를 근거로 답해요.</p>`;
  if (C.on === null) {
    v.innerHTML = `${head}<p class="loading">상담을 준비하는 중…</p>`;
    api('/api/chat').then(r => { C.on = r.enabled; C.paid = r.paid; }, () => { C.on = false; }).then(() => { if (S.view === 'chat') renderChat(); });
    return;
  }
  if (!C.on) {
    v.innerHTML = `${head}<div class="card"><p style="margin:0">지금은 상담을 쓸 수 없어요. 졸업요건과 학기 플랜은 그대로 쓸 수 있어요.</p>
      <div class="tools" style="margin:12px 0 0"><button class="btn" data-act="chatretry">다시 확인</button></div></div>`;
    return;
  }
  if (!consented()) {
    v.innerHTML = `${head}<div class="card consent"><h3>시작하기 전에 확인해 주세요</h3>
      <p>상담은 외부 AI인 <b>Google Gemini</b>를 써요. 동의하면 아래 내용을 Google로 보내요.</p>
      <ul><li>입력한 질문과 최근 대화</li><li>입학년도, 학과, 다음에 들을 학기</li><li>질문에 필요할 때만: 졸업 판정 결과와 과목(들은 과목 포함), 학기 계획</li></ul>
      ${C.paid ? '' : '<p><b>무료 등급 AI라서 보낸 내용과 답변을 Google이 제품 개선에 쓸 수 있고, 사람이 검토할 수도 있어요.</b> 알려지면 곤란한 내용은 쓰지 마세요.</p>'}
      <p>이 앱의 서버는 질문과 답변을 저장하지 않아요. 이름, 학번, 연락처, 성적은 질문에 쓰지 마세요. 전화번호·이메일·주민등록번호·학번 모양의 숫자는 보내기 전에 가려요.</p>
      <p>AI는 틀릴 수 있어요. 최종 확인은 e-Advisor에서 하세요. 동의하지 않아도 다른 기능은 모두 쓸 수 있어요.</p>
      <label><input type="checkbox" class="tick" id="ai-agree"><span>만 18세 이상이고, 위 내용을 Google Gemini로 보내는 데 동의해요</span></label>
      <button class="btn primary" data-act="chatagree" disabled>상담 시작하기</button></div>`;
    return;
  }
  const empty = !C.log.length;
  v.innerHTML = `${head}<div class="chat" aria-live="polite">
      ${empty ? `<div class="card"><p style="margin:0 0 10px">이런 걸 물어볼 수 있어요.</p><div class="chips" style="margin:0">${EXAMPLES.map(q => `<button type="button" data-example="${esc(q)}">${esc(q)}</button>`).join('')}</div>
        ${S.d.taken.length ? '' : '<p class="hint" style="margin:12px 0 0">아직 체크한 과목이 없어요. <a href="#taken">이수 입력</a>을 먼저 하면 내 상황에 맞게 답할 수 있어요.</p>'}</div>` : C.log.map(turnHtml).join('')}
      ${C.busy ? '<div class="msg ai busy">규정과 판정 결과를 확인하는 중…</div>' : ''}</div>
    <form class="composer" id="chat-form"><textarea id="chat-q" rows="2" maxlength="500" aria-label="질문" placeholder="졸업요건이나 학사 규정을 물어보세요">${esc(C.draft)}</textarea>
      <button class="btn primary" ${C.busy ? 'disabled' : ''}>보내기</button></form>
    <div class="tools chat-foot"><button class="term" data-act="chatclear" ${empty ? 'hidden' : ''}>대화 지우기</button><button class="term" data-act="chatrevoke">AI 상담 동의 취소</button></div>`;
}
async function sendChat(text) {
  const C = S.chat, question = text.trim();
  if (!question || C.busy || !consented()) return;
  const history = C.log.filter(t => !t.error).slice(-6).map(t => ({ role: t.role, text: t.text.slice(0, 2000) }));
  C.log.push({ role: 'user', text: question });
  C.draft = ''; C.busy = true;
  const id = C.id;
  renderChat();
  $('.msg.busy')?.scrollIntoView({ block: 'center' });
  let turn;
  try {
    const r = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload(), start: S.d.start, max_credits: S.d.max, question, history, consent: true }) });
    const d = await r.json().catch(() => ({}));
    turn = r.ok ? { role: 'model', ...d } : { role: 'model', error: true, text: typeof d.detail === 'string' ? d.detail : '답변을 받지 못했어요. 잠시 뒤 다시 물어봐 주세요.' };
  } catch { turn = { role: 'model', error: true, text: '서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.' }; }
  if (id !== C.id) return;  // 기다리는 동안 학번·학과를 바꾸거나 대화를 지웠으면 버린다
  if (turn.error) { C.log.pop(); C.draft ||= question; C.log.push({ role: 'user', text: question, error: true }); }
  C.log.push(turn); C.busy = false;
  if (S.view === 'chat') { renderChat(); [...document.querySelectorAll('.msg.me')].at(-1)?.scrollIntoView({ block: 'start' }); }
}

// ---------- 화면 전환 ----------
function render() {
  if (!S.rep) return;
  $('#loading').hidden = true;
  for (const v of VIEWS) $(`#v-${v}`).classList.toggle('on', v === S.view);
  for (const a of document.querySelectorAll('.tabs a')) {
    if (a.dataset.v === S.view) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  ({ home: renderHome, taken: renderTaken, grad: renderGrad, plan: renderPlan, courses: renderCourses, chat: renderChat })[S.view]();
}
function route() {
  const h = location.hash.slice(1);
  const next = VIEWS.includes(h) ? h : 'home';
  if (next !== S.view) { S.view = next; window.scrollTo(0, 0); }
  render();
}

const catalogUrl = (y, d) => `/api/catalog/${y}?dept=${encodeURIComponent(d)}`;
// 학번을 먼저 고르고, 그해 교육과정편람에 있는 학과만 보여 준다
const yearDepts = y => S.depts.filter(d => d.years.includes(y));
function pickDept(y, want) {
  const ds = yearDepts(y);
  return (ds.find(d => d.name === want) || ds.find(d => d.name === CS) || ds[0])?.name;
}
function deptOptions(sel, y) {
  const groups = {};
  for (const d of yearDepts(y)) (groups[d.college] ||= []).push(d);
  return Object.entries(groups).map(([col, ds]) => `<optgroup label="${esc(col === '단과대학없음' ? '기타' : col)}">
    ${ds.map(d => `<option value="${esc(d.name)}" ${d.name === sel ? 'selected' : ''}>${esc(d.name)}</option>`).join('')}</optgroup>`).join('');
}
function fillYears() {
  $('#year').innerHTML = S.years.map(y => `<option value="${y}">${y}학번</option>`).join('');
}
async function select(y, d) {
  S.dept = d;
  $('#dept').innerHTML = deptOptions(d, y);
  await loadYear(y);
}
async function changeYear(y) {
  const d = pickDept(y, S.dept), was = S.dept;
  await select(y, d);
  if (d !== was) toast(`${y}학번에는 ${was} 교육과정이 없어서 학과를 바꿨어요: ${d}`);
}
async function loadYear(y) {
  S.year = y; S.d = load(y); S.rep = null; S.ui.rec = null; resetChat();
  $('#year').value = y;
  for (const v of VIEWS) delete $(`#v-${v}`).dataset.y;  // 학과가 바뀌어도 화면을 다시 그리게
  S.cat = await api(catalogUrl(y, S.dept));
  S.byCode = Object.fromEntries(S.cat.courses.map(c => [c.code, c]));
  save();
  await evaluate();
}

// ---------- 이벤트 ----------
document.addEventListener('change', e => {
  const t = e.target;
  if (t.id === 'ai-agree') $('[data-act=chatagree]').disabled = !t.checked;
  else if (t.matches('[data-code]')) setTaken(t.dataset.code, t.checked);
  else if (t.matches('[data-plan]')) setPlan(t.dataset.plan, t.value);
  else if (t.matches('[data-cert]')) { S.d.cert[t.dataset.cert] = t.checked; changed(); }
  else if (t.id === 'extra') { S.d.extra = Math.max(0, Math.min(200, +t.value || 0)); changed(); }
  else if (t.id === 'start') { S.d.start = t.value; changed(); }
  else if (t.id === 'max') { S.d.max = Math.max(3, Math.min(24, +t.value || 18)); changed(); }
  else if (t.id === 'year') changeYear(+t.value);
  else if (t.id === 'dept') select(S.year, t.value).then(() => toast(`${t.value} 교육과정으로 바꿨어요`));
  else if (t.id === 'w-year') {
    W.year = +t.value; W.start = guessStart(W.year); W.dept = pickDept(W.year, W.dept);
    api(catalogUrl(W.year, W.dept)).then(c => { W.cat = c; renderWelcome(); });
  }
  else if (t.id === 'w-dept') {
    W.dept = t.value;
    api(catalogUrl(W.year, W.dept)).then(c => { W.cat = c; renderWelcome(); });
  }
  else if (t.id === 'w-start') { W.start = t.value; renderWelcome(); }
  else if (t.name === 'w-pre') { W.pre = t.value; renderWelcome(); }
  else if (t.id === 'ocr-file' && t.files.length) { ocrFiles(t.files).finally(() => { t.value = ''; }); }
  else if (t.id === 'import' && t.files[0]) {
    t.files[0].text().then(txt => {
      const raw = JSON.parse(txt);
      if (!Array.isArray(raw.taken)) throw new Error('형식');
      S.d = { ...blank(), ...raw }; changed(); toast(`${raw.taken.length}과목을 불러왔어요`);
    }).catch(() => toast('백업 파일 형식이 아니에요')).finally(() => { t.value = ''; });
  }
});
document.addEventListener('input', e => {
  if (e.target.id === 'tq') { S.ui.q = e.target.value; renderTaken(); }
  if (e.target.id === 'cq') { S.ui.cq = e.target.value; renderCourses(); }
  if (e.target.id === 'chat-q') S.chat.draft = e.target.value;
});
document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.term && GLOSS[b.dataset.term]) {  // 요약줄·라벨 안에서도 접힘·체크가 바뀌지 않게
    e.preventDefault();
    $('#sheet-h').textContent = b.dataset.term; $('#sheet-p').textContent = GLOSS[b.dataset.term];
    $('#sheet').showModal();
    return;
  }
  if (b.dataset.bulk) { e.preventDefault(); setTakenMany(S.bulk[+b.dataset.bulk] || [], !!b.dataset.on); return; }
  if (b.dataset.tab) { S.ui.tab = b.dataset.tab; renderTaken(); }
  for (const k of ['kind', 'grade', 'status']) if (b.dataset[k]) { S.ui[k] = b.dataset[k]; renderCourses(); }
  if (b.dataset.focus) { S.ui.focus = b.dataset.focus; renderPlan(); }
  if (b.dataset.example) { sendChat(b.dataset.example); return; }
  if (b.dataset.ask) { S.chat.draft = `${b.dataset.ask} 요건은 어떻게 채우면 돼?`; location.hash = '#chat'; return; }
  const act = b.dataset.act;
  if (act === 'suggest') {
    b.disabled = true;
    try {
      const r = await api('/api/suggest', { ...payload(), start: S.d.start, max_credits: S.d.max });
      S.d.plan = Object.fromEntries(Object.entries(r.plan).filter(([, v]) => v.length));
      toast(r.added.length ? `${r.added.length}과목을 넣었어요${r.unplaced.length ? ` · ${r.unplaced.length}과목은 자리가 없어요` : ''}` : '더 넣을 요건 과목이 없어요');
      changed();
    } catch { toast('자동 배치에 실패했어요'); b.disabled = false; }
  } else if (act === 'recommend') {
    b.disabled = true; b.textContent = '만드는 중…';
    try {
      S.ui.rec = await api('/api/recommend', { ...payload(), start: S.d.start, max_credits: S.d.max, focus: S.ui.focus });
      renderPlan();
      document.querySelector('.rec')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch { toast('추천 플랜을 만들지 못했어요. 인터넷 연결을 확인해 주세요'); renderPlan(); }
  } else if (act === 'applyrec' && S.ui.rec) {
    S.d.plan = Object.fromEntries(Object.entries(S.ui.rec.plan).filter(([, v]) => v.length));
    toast(`추천 ${S.ui.rec.added.length}과목을 학기 플랜에 넣었어요. 아래에서 고칠 수 있어요`);
    S.ui.rec = null; changed();
  } else if (act === 'copyrec' && S.ui.rec) {
    const text = recText(S.ui.rec);
    try { await navigator.clipboard.writeText(text); toast('추천 플랜을 복사했어요'); }
    catch { $('#sheet-h').textContent = '추천 플랜'; $('#sheet-p').textContent = text; $('#sheet').showModal(); }
  } else if (act === 'closerec') {
    S.ui.rec = null; renderPlan();
  } else if (act === 'clearplan') {
    if (b.dataset.sure) { S.d.plan = {}; changed(); toast('계획을 비웠어요'); }
    else { b.dataset.sure = 1; b.textContent = '한 번 더 누르면 비워요'; }
  } else if (act === 'reset') {
    if (b.dataset.sure) { S.d = blank(); changed(); delete b.dataset.sure; b.textContent = '이 학번 기록 모두 지우기'; toast('기록을 지웠어요'); }
    else { b.dataset.sure = 1; b.textContent = '한 번 더 누르면 지워요'; }
  } else if (act === 'parse') {
    S.paste = window.SugangTranscript.parse($('#paste-text').value, S.cat.courses);
    renderTaken();
    if (!S.paste.found.length) toast('찾은 과목이 없어요. 과목번호나 과목명이 들어 있는지 확인해 주세요');
  } else if (act === 'clearpaste') {
    $('#paste-text').value = ''; S.paste = null; renderTaken();
  } else if (act === 'applypaste') {
    const codes = [...document.querySelectorAll('[data-pick]:checked:not(:disabled)')].map(x => x.dataset.pick);
    S.paste = null; $('#paste-text').value = '';
    setTakenMany(codes, true);
    toast(`${codes.length}과목을 체크했어요`);
  } else if (act === 'copyplan') {
    const text = planText();
    try { await navigator.clipboard.writeText(text); toast('계획을 복사했어요. 메신저나 메모에 붙여넣으세요'); }
    catch { $('#sheet-h').textContent = '계획 텍스트'; $('#sheet-p').textContent = text; $('#sheet').showModal(); }
  } else if (act === 'install' && S.install) {
    S.install.prompt();
    await S.install.userChoice.catch(() => {});
    S.install = null; render();
  } else if (act === 'chatagree') {
    S.chat.agreed = true;
    try { localStorage.setItem(CONSENT, '1'); } catch {}
    renderChat();
  } else if (act === 'chatrevoke') {
    S.chat.agreed = false; resetChat();
    try { localStorage.removeItem(CONSENT); } catch {}
    renderChat(); toast('동의를 취소했어요. 이제 AI로 아무것도 보내지 않아요');
  } else if (act === 'chatclear') {
    resetChat(); renderChat();
  } else if (act === 'chatretry') {
    S.chat.on = null; renderChat();
  } else if (act === 'welcome') {
    openWelcome();
  } else if (act === 'export') {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ year: S.year, ...S.d }, null, 2)], { type: 'application/json' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: `sugang-${S.year}.json` });
    a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
});
document.addEventListener('submit', e => {
  if (e.target.id === 'chat-form') { e.preventDefault(); sendChat($('#chat-q').value); }
});
document.addEventListener('keydown', e => {  // PC에서는 Enter로 보내고 Shift+Enter로 줄을 바꾼다. 한글 조합 중에는 보내지 않는다
  if (e.target.id === 'chat-q' && e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(hover: hover)').matches) { e.preventDefault(); sendChat(e.target.value); }
});
window.addEventListener('hashchange', route);
$('#welcome').addEventListener('close', () => finishWelcome($('#welcome').returnValue === 'ok'));

// PC: 과목을 학기 칸으로 끌어다 놓기 (휴대폰은 학기 선택 상자를 쓴다)
document.addEventListener('dragstart', e => {
  const r = e.target.closest?.('[data-drag]');
  if (r) { e.dataTransfer.setData('text/plain', r.dataset.drag); e.dataTransfer.effectAllowed = 'move'; }
});
document.addEventListener('dragover', e => {
  const z = e.target.closest?.('[data-drop]');
  if (!z) return;
  e.preventDefault();
  for (const x of document.querySelectorAll('.sem.drop')) if (x !== z) x.classList.remove('drop');
  z.classList.add('drop');
});
document.addEventListener('dragleave', e => {
  const z = e.target.closest?.('[data-drop]');
  if (z && !z.contains(e.relatedTarget)) z.classList.remove('drop');
});
document.addEventListener('paste', e => {
  if (S.view !== 'taken') return;
  const files = [...(e.clipboardData?.files || [])].filter(f => f.type.startsWith('image/'));
  if (files.length) { e.preventDefault(); ocrFiles(files); }
});
document.addEventListener('dragover', e => {
  if (e.target.closest?.('#paste') && e.dataTransfer?.types.includes('Files')) e.preventDefault();
});
document.addEventListener('drop', e => {
  if (e.target.closest?.('#paste') && e.dataTransfer?.files.length) { e.preventDefault(); ocrFiles(e.dataTransfer.files); return; }
  const z = e.target.closest?.('[data-drop]');
  if (!z) return;
  e.preventDefault();
  const code = e.dataTransfer.getData('text/plain');
  if (S.byCode[code]) setPlan(code, z.dataset.drop);
});

// 휴대폰 앱처럼: 홈 화면 추가, 오프라인 대비
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); S.install = e; if (S.view === 'home') render(); });
window.addEventListener('online', () => { if (S.cat) evaluate(); });
window.addEventListener('offline', () => { S.offline = true; $('#offline').hidden = false; });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});

(async () => {
  try {
    S.depts = await api('/api/departments');
    let saved = 0, savedDept = CS, welcomed = false;
    try {
      saved = +(localStorage.getItem('sugang:v1:year') || 0); welcomed = !!localStorage.getItem('sugang:v1:welcomed');
      savedDept = localStorage.getItem('sugang:v1:dept') || CS;
    } catch {}
    S.years = [...new Set(S.depts.flatMap(d => d.years))].sort((a, b) => a - b);
    fillYears();
    const y = S.years.includes(saved) ? saved : S.years.at(-1);
    S.view = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'home';
    await select(y, pickDept(y, savedDept));
    if (!welcomed && !S.d.taken.length) openWelcome();
  } catch (e) {
    $('#loading').textContent = '서버에 연결하지 못했어요. uv run sugang-web 으로 서버를 켰는지 확인하세요.';
    console.error(e);
  }
})();
}
