// 성적표 붙여넣기 해석 — 브라우저 안에서만 동작한다(서버로 보내지 않음).
// e-Advisor 등의 성적 조회 표를 복사한 텍스트(또는 사진에서 글자 인식한 텍스트)에서,
// 한 줄씩 과목번호(6자리) → 과목명 → 비슷한 과목명 순서로 과목을 찾는다.
(function (root) {
  const ROMAN = { 'Ⅰ': 'I', 'Ⅱ': 'II', 'Ⅲ': 'III', 'Ⅳ': 'IV', 'Ⅴ': 'V' };
  const norm = s => s.replace(/[ⅠⅡⅢⅣⅤ]/g, m => ROMAN[m]).replace(/[\s()（）\[\]·.,:\-_'"`|]/g, '').toLowerCase();
  const FAIL = /^(F|NP|FA|U)$/;  // 낙제·미이수 성적
  const DIGIT = { O: '0', o: '0', D: '0', I: '1', l: '1', '|': '1', i: '1' };

  // 글자 인식에서 흔한 숫자 오인식(O→0, l→1)을 과목번호 자리에서만 바로잡는다
  function fixCodes(line) {
    return line.replace(/(?<![0-9A-Za-z])[0-9OoDIil|]{6}(?![0-9A-Za-z])/g,
      t => (t.replace(/\D/g, '').length >= 4 ? t.replace(/[OoDIil|]/g, ch => DIGIT[ch]) : t));
  }
  // 줄(b) 안에서 이름(a)과 가장 비슷한 부분의 편집거리 (Sellers 근사 문자열 검색)
  function nearDist(a, b) {
    let prev = new Array(b.length + 1).fill(0);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++)
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = cur;
    }
    return Math.min(...prev);
  }
  // 4~6글자는 1글자, 7~8글자는 2글자, 9글자 이상은 3글자까지 틀려도 찾는다
  const allowed = k => (k.length >= 9 ? 3 : k.length >= 7 ? 2 : 1);

  function parse(text, courses) {
    const byCode = new Map(courses.map(c => [c.code, c]));
    // 긴 이름부터 맞춰야 '자료구조실습'이 '자료구조'로 잘못 잡히지 않는다
    const names = courses.map(c => [norm(c.name), c]).filter(([k]) => k.length >= 3)
      .sort((a, b) => b[0].length - a[0].length);
    const fuzzy = names.filter(([k]) => k.length >= 4);
    const found = new Map(), failed = [], unknown = [];
    for (const raw of String(text).split(/\r?\n/)) {
      const line = fixCodes(raw.trim());
      if (!line) continue;
      const codes = line.match(/(?<!\d)\d{6}(?!\d)/g) || [];
      let c = byCode.get(codes.find(k => byCode.has(k))), via = 'code';
      const n = norm(line), hit = names.find(([k]) => n.includes(k));
      if (!c && hit) { c = hit[1]; via = 'name'; }  // 같은 과목이 다른 과목번호로 개설된 경우
      else if (c && hit && hit[1].code !== c.code) {
        // 과목번호와 같은 줄의 과목명이 서로 다른 과목이면(번호를 잘못 읽은 경우) 과목명을 믿는다
        const k = norm(c.name);
        if (nearDist(k, n) > allowed(k)) { c = hit[1]; via = 'name'; }
      }
      if (!c && /\d/.test(line)) {  // 글자 인식이 한두 글자 틀린 경우 (과목 줄에는 학점 등 숫자가 있다)
        let best = null, rate = Infinity;
        for (const [k, course] of fuzzy) {
          const d = nearDist(k, n);
          if (d <= allowed(k) && d / k.length < rate) { best = course; rate = d / k.length; }
        }
        if (best) { c = best; via = 'fuzzy'; }
      }
      if (line.split(/[\s,|]+/).some(t => FAIL.test(t))) {
        if (c || codes.length) failed.push({ line, code: c ? c.code : '' });
        continue;
      }
      if (c) { if (!found.has(c.code)) found.set(c.code, { code: c.code, name: c.name, via, line }); }
      else if (codes.length) unknown.push(line);
    }
    return { found: [...found.values()], failed, unknown };
  }

  root.SugangTranscript = { parse, norm, fixCodes };
  if (typeof module !== 'undefined') module.exports = { parse, norm, fixCodes };
})(typeof window !== 'undefined' ? window : globalThis);
