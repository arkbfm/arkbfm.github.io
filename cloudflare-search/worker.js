const HTML = `<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>横断検索 | あらB.fm</title><meta name="robots" content="noindex,nofollow,noarchive">
<link rel="stylesheet" href="https://www.arkbfm.com/css/main.css"><link rel="shortcut icon" href="https://www.arkbfm.com/favicon.ico">
<style>
.search-card{max-width:960px}.search-note,#meta,.attrs,.kind{color:rgba(0,0,0,.54)}#meta{margin-top:8px}
.result{padding:22px 0}.result+.result{border-top:1px solid #eee}.title{font-size:1.5rem}.attrs,.kind{font-size:.86rem;margin:4px 0 9px}.hit{border-top:1px solid #eee;padding-top:12px;margin-top:12px}.text{line-height:1.7}.turn+.turn{margin-top:6px}.turn-speaker{font-weight:700}mark{background:#ffe28a}
.hit-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin-top:10px}.hit-listen{display:inline-block;font-weight:700;color:#fff;background:var(--c-accent-deep,#0b7a63);border:2px solid var(--c-ink,#0c2e27);border-radius:999px;box-shadow:0 3px 0 var(--c-ink,#0c2e27);padding:7px 16px;text-decoration:none}.hit-listen:hover,.hit-listen:focus-visible{color:#fff;transform:translateY(1px);box-shadow:0 2px 0 var(--c-ink,#0c2e27)}.play{font:inherit;font-size:.86rem;cursor:pointer;color:inherit;background:none;border:0;padding:4px 0;text-decoration:underline}.player{position:sticky;bottom:8px;margin-top:16px}
@media(max-width:767px){.title{font-size:1.25rem}}
</style></head><body><header class="header"><div class="header-overlay"><div class="container header-container"><div class="header-left"><p class="header-heading"><a href="https://www.arkbfm.com/"><span class="header-heading-ja">あら</span><span class="header-heading-en">B.fm</span></a></p><div class="header-description">あらB.fm はゲストと一緒にくだをまく様子をお届けするポッドキャストです。</div></div><div class="header-search"><form class="header-search-form" id="form" action="/" method="get"><input type="search" id="q" name="q" minlength="2" maxlength="100" required autofocus placeholder="エピソードを検索" aria-label="エピソードを検索" class="header-search-input" autocomplete="off"><button type="submit" class="header-search-button">検索</button></form></div></div><nav class="container header-nav" aria-label="サイト内ナビゲーション"><a href="https://www.arkbfm.com/">ホーム</a><a href="https://www.arkbfm.com/listen/">つまみ聴き</a><a href="https://www.arkbfm.com/#start">初めて聴くなら</a><a href="https://www.arkbfm.com/episodes/">全エピソード</a><a href="https://www.arkbfm.com/guests/">出演者</a></nav></div></header>
<main class="main"><div class="container search-card"><div class="card"><div class="card-header"><h1 class="card-heading">横断検索</h1><p class="search-note">校正済み文字起こし、タイトル、概要、ショーノートを検索します。</p><div id="meta"></div></div><div class="card-body" id="results"></div></div><div class="player" id="player"></div></div></main>
<script>
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const reEsc=s=>s.replace(/[.*+?^{}()|[\\]\\\\$]/g,'\\\\$&');
const highlight=(text,terms)=>{const list=(Array.isArray(terms)?terms:[terms]).map(s=>String(s||'').trim()).filter(s=>s.length>=2).sort((a,b)=>b.length-a.length);if(!list.length)return esc(text);const re=new RegExp('('+list.map(s=>reEsc(esc(s))).join('|')+')','gi');return esc(text).replace(re,m=>'<mark>'+m+'</mark>');};
document.querySelector('#results').addEventListener('click',e=>{const button=e.target.closest('.play');if(!button)return;const iframe=document.createElement('iframe');iframe.src='https://open.spotify.com/embed/episode/'+encodeURIComponent(button.dataset.spotify)+'?utm_source=generator&t='+Math.floor(Number(button.dataset.start));iframe.width='100%';iframe.height='152';iframe.title='Spotify episode player';iframe.allow='autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture';iframe.loading='eager';iframe.style.border='0';document.querySelector('#player').replaceChildren(iframe);iframe.scrollIntoView({behavior:'smooth',block:'nearest'})});
document.querySelector('#form').addEventListener('submit',async e=>{e.preventDefault();const q=document.querySelector('#q').value.trim();if(q.length<2)return;history.replaceState(null,'','/?q='+encodeURIComponent(q));
const meta=document.querySelector('#meta'),results=document.querySelector('#results');meta.textContent='検索中…';results.innerHTML='';
try{const response=await fetch('/api/search',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({q})});const data=await response.json();if(!response.ok)throw new Error(data.error||'検索に失敗しました');
const terms=data.terms?.length?data.terms:[q];
meta.textContent=data.results.length+'エピソード';results.innerHTML=data.results.map(x=>'<article class="result"><a class="title" href="'+esc(x.url)+'">'+esc(x.title)+'</a><div class="attrs">'+esc(x.published_at)+' · '+esc(x.actors)+'</div><div class="kind">'+esc(x.reason)+'</div>'+x.hits.map(h=>'<div class="hit"><div class="attrs">'+esc(h.timestamp)+(h.fuzzy?' · あいまい一致':'')+'</div><div class="text">'+(h.lines?.length?h.lines.map(line=>'<div class="turn"><span class="turn-speaker">'+esc(line.speaker||'話者不明')+':</span> '+highlight(line.text,terms)+'</div>').join(''):'<div class="turn"><span class="turn-speaker">'+esc(h.speaker||'話者不明')+':</span> '+highlight(h.text,terms)+'</div>')+'</div><div class="hit-actions"><a class="hit-listen" href="'+esc(h.listen)+'">▶ この場面から聴く（'+esc(h.timestamp)+'〜）</a><button class="play" data-spotify="'+esc(h.spotify_id)+'" data-start="'+Number(h.start)+'">Spotifyで開く</button></div></div>').join('')+'</article>').join('')||'<p>一致するエピソードはありませんでした。</p>';
}catch(error){meta.textContent=error.message;}});
const initialQuery=new URLSearchParams(location.search).get('q');if(initialQuery){document.querySelector('#q').value=initialQuery;document.querySelector('#form').requestSubmit()}
document.querySelector('#year').textContent=new Date().getFullYear();
</script><footer class="footer"><div class="container"><div class="footer-copyright">© 2020–<span id="year"></span> <a href="https://www.arkbfm.com/">あらB.fm</a></div></div></footer></body></html>`;

const headers = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
  "content-security-policy": "default-src 'self'; style-src 'self' 'unsafe-inline' https://www.arkbfm.com; font-src https://www.arkbfm.com; img-src https://www.arkbfm.com; script-src 'self' 'sha256-UwIJZfL2cH9FXA8K0VjXQ5ZOt+yQxNFmZjYIDbgNIQg='; frame-src https://open.spotify.com; base-uri 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
  "x-robots-tag": "noindex, nofollow, noarchive",
};
const EMBEDDING_MODEL = "@cf/qwen/qwen3-embedding-0.6b";
const QUERY_PARSER_MODEL = "@cf/meta/llama-3.2-3b-instruct";
const EMBEDDING_DIMENSIONS = 256;
const SEARCH_CACHE_TTL_SECONDS = 3600;
const SHORT_SEGMENT_TERMS = new Set(["AI", "読書", "映画", "漫画", "音楽", "仕事", "旅行"]);

function json(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), { status, headers: { ...headers, ...extraHeaders } });
}

async function timed(timings, name, task) {
  const start = performance.now();
  try { return await task(); }
  finally { timings[name] = (timings[name] || 0) + performance.now() - start; }
}

function timestamp(seconds) {
  const value = Math.max(0, Math.round(seconds));
  const hours = Math.floor(value / 3600);
  const minutes = Math.floor(value % 3600 / 60);
  const secs = value % 60;
  return [hours, minutes, secs].map(value => String(value).padStart(2, "0")).join(":");
}

const normalize = value => value.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();
const semanticQuery = value => normalize(value)
  .replace(/(?:という)?(?:テーマ|話題)?(?:について)?(?:の)?(?:話|話題)(?:していた回|してた回|していた|してた|をした回)?$/, "")
  .replace(/(?:について)?(?:話していた|話してた|語った|語っていた)(?:回|エピソード)?$/, "")
  .trim() || normalize(value);
const quoted = value => `"${value.replaceAll('"', '""')}"`;
const escapeLike = value => value.replace(/[\\%_]/g, "\\$&");
const extractSpeakerHints = value => {
  const hints = [];
  for (const m of value.matchAll(/([^\s、。,.!?！？はがのと]+?)(?:さん|くん|ちゃん|氏)(?=[がとのをは]|$)/g)) {
    if (m[1].length >= 2 && m[1].length <= 20) hints.push(m[1]);
  }
  return [...new Set(hints)];
};
const isNaturalSentence = value => value.length >= 10 && /(?:[がのをはにてでと]|話|回|テーマ|話題)/.test(value);

async function parseNaturalQuery(env, query, timings = {}) {
  if (!isNaturalSentence(query) || !env.AI?.run) return null;
  try {
    const result = await timed(timings, "qparse", () => env.AI.run(QUERY_PARSER_MODEL, {
      messages: [
        {
          role: "system",
          content: "日本語ポッドキャストの検索文を解析し、JSONのみ返してください。余計な説明は不要です。" +
            "形式: {\"speaker\":\"話者名(指定が無ければ空文字)\",\"topic\":\"話題の短い要約\",\"keywords\":[\"検索用キーワード最大3語\"]}",
        },
        { role: "user", content: query },
      ],
      max_tokens: 120,
      temperature: 0,
    }));
    const raw = String(result?.response ?? result?.result?.response ?? "").trim();
    const jsonMatch = raw.match(/\{[\s\S]*\}/);
    if (!jsonMatch) return null;
    const parsed = JSON.parse(jsonMatch[0]);
    const speaker = typeof parsed.speaker === "string" ? parsed.speaker.trim().slice(0, 30) : "";
    const topic = typeof parsed.topic === "string" ? parsed.topic.trim().slice(0, 80) : "";
    const keywords = Array.isArray(parsed.keywords)
      ? parsed.keywords.map(k => String(k || "").trim()).filter(k => k.length >= 2 && k.length <= 30).slice(0, 3)
      : [];
    return (speaker || topic || keywords.length) ? { speaker, topic, keywords } : null;
  } catch (error) {
    console.error("query parsing unavailable", error);
    return null;
  }
}
const trigrams = value => {
  const chars = Array.from(normalize(value));
  return [...new Set(chars.slice(0, -2).map((_, index) => chars.slice(index, index + 3).join("")))];
};
const fuzzyTrigrams = value => {
  const chars = Array.from(normalize(value));
  const variants = chars.length <= 32 ? chars.map((_, index) => chars.toSpliced(index, 1).join("")) : [];
  return [...new Set([value, ...variants].flatMap(trigrams))];
};
const editDistance = (left, right) => {
  const row = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let i = 1; i <= left.length; i++) {
    let diagonal = row[0];
    row[0] = i;
    for (let j = 1; j <= right.length; j++) {
      const previous = row[j];
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, diagonal + (left[i - 1] === right[j - 1] ? 0 : 1));
      diagonal = previous;
    }
  }
  return row.at(-1);
};
const excerpt = (text, needles, limit = 280) => {
  const chars = Array.from(text);
  if (chars.length <= limit) return text;
  const positions = needles.map(needle => normalize(text).indexOf(normalize(needle))).filter(index => index >= 0);
  const start = Math.max(0, (positions[0] || 0) - Math.min(100, Math.floor(limit / 3)));
  const prefix = start ? "…" : "";
  const suffix = start + limit - prefix.length < chars.length ? "…" : "";
  return `${prefix}${chars.slice(start, start + limit - prefix.length - suffix.length).join("")}${suffix}`;
};

function labeledExcerpt(hit, needles, limit = 280) {
  let packed;
  try { packed = JSON.parse(hit.speaker_turns || "null"); } catch { packed = null; }
  if (!Array.isArray(packed) || !packed.length) {
    return [{ speaker: hit.speaker, start: hit.start, text: excerpt(hit.text, needles) }];
  }
  const chars = Array.from(hit.text);
  let offset = 0;
  const turns = packed.map(([length, speaker, start, gap = 1]) => {
    const text = chars.slice(offset, offset + length).join("");
    offset += length + gap;
    return { speaker: speaker || "話者不明", start, text };
  });
  if (offset - 1 !== chars.length || turns.some(turn => !turn.text)) {
    return [{ speaker: hit.speaker, start: hit.start, text: excerpt(hit.text, needles) }];
  }
  const normalizedNeedles = needles.map(normalize).filter(needle => needle.length >= 2);
  const score = turn => Math.max(0, ...normalizedNeedles
    .filter(needle => normalize(turn.text).includes(needle)).map(needle => needle.length));
  let best = 0;
  for (let index = 1; index < turns.length; index++) {
    if (score(turns[index]) > score(turns[best])) best = index;
  }
  const chosen = turns[best];
  const firstLimit = best + 1 < turns.length ? Math.min(200, limit) : limit;
  const lines = [{ ...chosen, text: excerpt(chosen.text, needles, firstLimit) }];
  const remaining = limit - Array.from(lines[0].text).length;
  if (remaining >= 30 && best + 1 < turns.length) {
    const next = turns[best + 1];
    lines.push({ ...next, text: excerpt(next.text, needles, remaining) });
  }
  return lines;
}

function addRerankScores(candidates, scores, minimum = 0, minRange = 0) {
  if (scores.length !== candidates.length || scores.some(score => !Number.isFinite(score))) return false;
  const min = Math.min(...scores), max = Math.max(...scores);
  if (max < minimum || max - min <= minRange) return false;
  scores.forEach((score, index) => {
    candidates[index].score += ((score - min) / (max - min)) * 0.10;
    candidates[index].reasons.add("関連度再評価");
  });
  return true;
}

async function rerankCandidates(env, query, candidates, timings = {}, needles = []) {
  const queryNeedles = needles.length ? needles : [query];
  const contexts = candidates.map(item => {
    const hitSnippets = item.hits.slice(0, 2).map(hit => {
      const lines = labeledExcerpt(hit, queryNeedles, 200);
      return lines.map(line => `${line.speaker || "話者不明"}: ${line.text}`).join(" ");
    });
    const notesSnippet = !hitSnippets.length && item.show_notes
      ? excerpt(item.show_notes, queryNeedles, 260) : "";
    return {
      text: [item.title, item.speakerMatch ? `話者: ${item.speakerMatch}` : "",
        String(item.description || "").slice(0, 240),
        notesSnippet, ...hitSnippets].filter(Boolean).join("\n").slice(0, 750),
    };
  });
  try {
    const questions = Object.fromEntries(contexts.map((_, index) => [`candidate_${index}`, {
      type: "noul",
      instructions: `検索語に対して候補 ${index} は関連するポッドキャスト回ですか？`,
      criteria: {
        true: "検索した人がこの回を聴きたい可能性が高い（検索文に話者名が含まれる場合は、その話者が出演し話題にも触れている）",
        false: "検索意図と話題が異なる、または指定された話者が出演していない",
      },
    }]));
    const result = await timed(timings, "jev", () => env.AI.run("typesafe/jev", {
      state: { query, candidates: contexts.map((context, index) => ({ index, text: context.text })) },
      questions,
    }));
    const answers = result?.answers ?? result?.result?.answers ?? result?.result?.result?.answers;
    const scores = contexts.map((_, index) => answers?.[`candidate_${index}`]?.noul);
    if (addRerankScores(candidates, scores, 0.2, 0.05)) return "jev";
  } catch (error) {
    console.error("Jev reranking unavailable", error);
  }
  try {
    const result = await timed(timings, "bge", () => env.AI.run("@cf/baai/bge-reranker-base", {
      query,
      contexts,
      top_k: candidates.length,
    }));
    const scores = Array(candidates.length).fill(NaN);
    result.response.forEach(row => { scores[row.id] = row.score; });
    const sorted = [...scores].sort((a, b) => a - b);
    if (sorted.at(-1) >= Math.max(0.001, sorted[Math.floor(sorted.length / 2)] * 2)
      && addRerankScores(candidates, scores)) return "bge";
  } catch (error) {
    console.error("BGE reranking unavailable", error);
  }
  return null;
}

async function search(env, query, timings = {}) {
  const prepareStart = performance.now();
  const normalized = normalize(query);
  const parsed = await parseNaturalQuery(env, query, timings);
  let meaning = parsed?.topic ? semanticQuery(parsed.topic) : semanticQuery(query);
  const aliasRows = await env.DB.prepare(
    "SELECT term,replacement FROM search_aliases WHERE lower(term)=? OR lower(replacement)=? LIMIT 4"
  ).bind(normalized, normalized).all();
  const spelling = [];
  for (const token of [...new Set(normalized.match(/[a-z0-9][a-z0-9.+#-]{1,31}/g) || [])].slice(0, 5)) {
    const vocabulary = await env.DB.prepare(
      `SELECT term,frequency FROM search_vocabulary
       WHERE length(term) BETWEEN ? AND ? AND (substr(term,1,1)=? OR substr(term,-1)=?)
       ORDER BY frequency DESC, rowid ASC LIMIT 500`
    ).bind(Math.max(2, token.length - 1), token.length + 1, token[0], token.at(-1)).all();
    if (vocabulary.results.some(row => row.term === token)) continue;
    const corrections = vocabulary.results.map(row => ({ ...row, distance: editDistance(token, row.term) }))
      .filter(row => row.distance <= (token.length <= 4 ? 1 : 2))
      .sort((a, b) => a.distance - b.distance || b.frequency - a.frequency)
      .slice(0, 3);
    spelling.push(...corrections.map(row => normalized.replace(token, row.term)));
  }
  if (spelling.length && !parsed?.topic) meaning = semanticQuery(spelling[0]);
  const parsedKeywords = parsed?.keywords || [];
  const variants = [...new Set([query, ...parsedKeywords, ...spelling.slice(0, 3), ...aliasRows.results.flatMap(row => [row.term, row.replacement])])].slice(0, 6);
  timings.prepare = performance.now() - prepareStart;
  const lexicalStart = performance.now();
  const groups = new Map();
  const group = row => {
    if (!groups.has(row.episode)) groups.set(row.episode, {
      episode: row.episode, title: row.title, slug: row.slug, published_at: row.published_at,
      actors: row.actors, description: row.description || "", show_notes: row.show_notes || "",
      score: 0, reasons: new Set(), hits: [], lexicalSegmentHits: 0, matchedTokens: new Set(),
    });
    const item = groups.get(row.episode);
    if (!item.show_notes && row.show_notes) item.show_notes = row.show_notes;
    return item;
  };
  const recordHit = (item, hit) => {
    const existing = item.hits.find(entry => entry.start === hit.start);
    if (existing) {
      if ((hit.hitScore || 0) > (existing.hitScore || 0)) existing.hitScore = hit.hitScore;
      return;
    }
    item.hits.push(hit);
  };

  const addLexicalVariant = async (variant, weight = 1, tokenKey = null) => {
    const term = variant.length < 3 ? `%${escapeLike(variant)}%` : quoted(variant);
    const episodeSql = variant.length < 3
      ? `SELECT id episode,title,slug,published_at,actors,description,show_notes FROM episodes
         WHERE title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\' OR show_notes LIKE ? ESCAPE '\\' LIMIT 100`
      : `SELECT e.id episode,e.title,e.slug,e.published_at,e.actors,e.description,e.show_notes
         FROM episodes_fts f JOIN episodes e ON e.rowid=f.rowid
         WHERE episodes_fts MATCH ? ORDER BY bm25(episodes_fts,10.0,5.0,3.0) LIMIT 100`;
    const episodeQuery = env.DB.prepare(episodeSql);
    const episodeRows = await (variant.length < 3
      ? episodeQuery.bind(term, term, term).all()
      : episodeQuery.bind(term).all());
    episodeRows.results.forEach((row, index) => {
      const item = group(row), needle = normalize(variant);
      if (tokenKey) item.matchedTokens.add(tokenKey);
      if (normalize(row.title).includes(needle)) { item.score += weight * 4 / (60 + index + 1); item.reasons.add("タイトル一致"); }
      else if (normalize(row.description).includes(needle)) { item.score += weight * 2 / (60 + index + 1); item.reasons.add("概要一致"); }
      else { item.score += weight * 1 / (60 + index + 1); item.reasons.add("ショーノート一致"); }
    });

    // These common short queries retain the same first 200 segment rowids as LIKE.
    // Uncached 2-char queries skip full-table LIKE scans on segments to stay within D1's daily row-read budget;
    // episode metadata, speaker search, and semantic vector search still cover them.
    const cacheTerm = variant.toLowerCase() === "ai" ? "AI" : variant;
    const useShortCache = variant.length < 3 && SHORT_SEGMENT_TERMS.has(cacheTerm);
    if (variant.length < 3 && !useShortCache) return;
    const segmentSql = useShortCache
      ? `SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
         FROM short_segment_hits h JOIN segments s ON s.rowid=h.segment_rowid JOIN episodes e ON e.id=s.episode
         WHERE h.term=? ORDER BY h.ordinal LIMIT 200`
      : `SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
         FROM segments_fts f JOIN segments s ON s.rowid=f.rowid JOIN episodes e ON e.id=s.episode
         WHERE segments_fts MATCH ? ORDER BY bm25(segments_fts) LIMIT 200`;
    const segmentRows = await env.DB.prepare(segmentSql).bind(useShortCache ? cacheTerm : term).all();
    segmentRows.results.forEach((row, index) => {
      const item = group(row);
      if (tokenKey) item.matchedTokens.add(tokenKey);
      item.lexicalSegmentHits += 1;
      const decay = item.lexicalSegmentHits === 1 ? 1 : item.lexicalSegmentHits === 2 ? 0.35 : item.lexicalSegmentHits <= 5 ? 0.15 : 0;
      const hitScore = weight * 1.5 / (60 + index + 1);
      item.score += hitScore * decay;
      item.reasons.add("文字起こし一致");
      recordHit(item, { ...row, fuzzy: false, hitScore });
    });
  };

  for (const variant of variants) await addLexicalVariant(variant);
  const tokens = normalized.split(/\s+/).filter(token => token.length >= 2).slice(0, 4);
  if (tokens.length >= 2) {
    const ftsTokens = tokens.filter(token => token.length >= 3);
    if (ftsTokens.length >= 2) {
      const andExpr = ftsTokens.map(quoted).join(" AND ");
      const [andEpisodes, andSegments] = await Promise.all([
        env.DB.prepare(
          `SELECT e.id episode,e.title,e.slug,e.published_at,e.actors,e.description,e.show_notes
           FROM episodes_fts f JOIN episodes e ON e.rowid=f.rowid
           WHERE episodes_fts MATCH ? ORDER BY bm25(episodes_fts,10.0,5.0,3.0) LIMIT 50`
        ).bind(andExpr).all(),
        env.DB.prepare(
          `SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
           FROM segments_fts f JOIN segments s ON s.rowid=f.rowid JOIN episodes e ON e.id=s.episode
           WHERE segments_fts MATCH ? ORDER BY bm25(segments_fts) LIMIT 100`
        ).bind(andExpr).all(),
      ]);
      andEpisodes.results.forEach((row, index) => {
        const item = group(row);
        ftsTokens.forEach(token => item.matchedTokens.add(token));
        item.score += 3 / (60 + index + 1);
        item.reasons.add("複数語一致");
      });
      andSegments.results.forEach((row, index) => {
        const item = group(row);
        ftsTokens.forEach(token => item.matchedTokens.add(token));
        const hitScore = 2.5 / (60 + index + 1);
        item.score += hitScore * 0.6;
        item.reasons.add("複数語一致");
        recordHit(item, { ...row, fuzzy: false, hitScore });
      });
    }
    for (const token of tokens) await addLexicalVariant(token, 0.7, token);
  } else if (!groups.size) {
    const split = query.match(/^(.{2,})[と、・\s]+(.{2,})$/u);
    if (split) {
      for (const part of [split[1], split[2]]) await addLexicalVariant(part.trim(), 0.8, normalize(part));
    }
  }

  const speakerCandidates = [...new Set([
    normalized, ...tokens, ...extractSpeakerHints(normalized),
    ...(parsed?.speaker ? [normalize(parsed.speaker)] : []),
  ])].filter(token => token.length >= 2).slice(0, 5);
  const scopedSpeakerEpisodes = new Set();
  for (const speakerTerm of speakerCandidates) {
    const speakerRows = await env.DB.prepare(
      `SELECT e.id episode,e.title,e.slug,e.published_at,e.actors,e.description,e.show_notes
       FROM episodes e WHERE EXISTS (
         SELECT 1 FROM episode_speakers s WHERE s.episode=e.id AND instr(lower(s.speaker), ?) > 0
       ) LIMIT 250`
    ).bind(speakerTerm).all();
    speakerRows.results.forEach((row, index) => {
      const item = group(row);
      const isExact = speakerTerm === normalized;
      item.score += (isExact ? 5 : 2.5) / (60 + index + 1);
      item.speakerMatch = item.speakerMatch ? `${item.speakerMatch}・${speakerTerm}` : speakerTerm;
      item.matchedTokens.add(speakerTerm);
      item.reasons.add("話者名一致");
      if (!isExact) scopedSpeakerEpisodes.add(row.episode);
    });
  }
  // When a speaker is identified alongside topic keywords, run speaker-scoped FTS5 so common topics aren't drowned out.
  const topicKeywords = [...new Set([...tokens, ...parsedKeywords.map(normalize)])]
    .filter(term => term.length >= 3 && !speakerCandidates.includes(term)).slice(0, 3);
  if (scopedSpeakerEpisodes.size > 0 && scopedSpeakerEpisodes.size <= 80 && topicKeywords.length) {
    const epList = [...scopedSpeakerEpisodes];
    const placeholders = epList.map(() => "?").join(",");
    for (const kw of topicKeywords) {
      const scopedRows = await env.DB.prepare(
        `SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
         FROM segments_fts f JOIN segments s ON s.rowid=f.rowid JOIN episodes e ON e.id=s.episode
         WHERE segments_fts MATCH ? AND s.episode IN (${placeholders}) ORDER BY bm25(segments_fts) LIMIT 50`
      ).bind(quoted(kw), ...epList).all();
      scopedRows.results.forEach((row, index) => {
        const item = group(row);
        item.matchedTokens.add(kw);
        const hitScore = 2.5 / (60 + index + 1);
        item.score += hitScore * (index === 0 ? 1 : 0.3);
        item.reasons.add("話者＋話題一致");
        recordHit(item, { ...row, fuzzy: false, hitScore });
      });
    }
  }
  if (tokens.length >= 2) {
    for (const item of groups.values()) {
      if (item.matchedTokens.size >= 2) {
        item.score += 0.08 * (item.matchedTokens.size / tokens.length);
        item.reasons.add("複数語一致");
      }
    }
  }

  timings.lexical = performance.now() - lexicalStart;
  const semanticStart = performance.now();
  try {
    const embedding = await timed(timings, "embedding", () => env.AI.run(EMBEDDING_MODEL, {
      queries: [meaning],
      instruction: "日本語ポッドキャストから、質問と関連する話題を検索してください",
    }));
    const vector = embedding.data[0].slice(0, EMBEDDING_DIMENSIONS);
    // Reserve candidate pools for episode overviews, questions, and (when a speaker is specified) that speaker's episodes.
    const vectorQueries = [
      env.VECTORS.query(vector, { topK: 50, returnMetadata: "all" }),
      env.VECTORS.query(vector, { topK: 20, returnMetadata: "all", filter: { kind: "episode" } }),
      env.VECTORS.query(vector, { topK: 20, returnMetadata: "all", filter: { kind: "question" } }),
    ];
    if (scopedSpeakerEpisodes.size > 0 && scopedSpeakerEpisodes.size <= 20) {
      vectorQueries.push(env.VECTORS.query(vector, {
        topK: 20, returnMetadata: "all", filter: { episode: { $in: [...scopedSpeakerEpisodes] } },
      }));
    }
    const [allResult, episodeResult, questionResult, scopedVectorResult] = await timed(timings, "vector", () => Promise.allSettled(vectorQueries));
    if (allResult.status === "rejected" && episodeResult.status === "rejected") {
      throw allResult.reason;
    }
    if (episodeResult.status === "rejected") console.error("episode vector search unavailable", episodeResult.reason);
    const matches = [];
    const seen = new Set();
    const pools = [
      [questionResult, 1.6],
      [episodeResult, 1.5],
      [allResult, 1.25],
      ...(scopedVectorResult ? [[scopedVectorResult, 1.8]] : []),
    ];
    for (const [result, weight] of pools) {
      if (result.status !== "fulfilled") continue;
      result.value.matches.forEach((match, index) => {
        if (!seen.has(match.id)) {
          seen.add(match.id);
          matches.push({ ...match, semanticScore: weight / (60 + index + 1) });
        }
      });
    }
    const statements = matches.map(match => {
      if (match.metadata.kind === "episode") {
        return env.DB.prepare(`SELECT id episode,title,slug,published_at,actors,description,show_notes
                               FROM episodes WHERE id=?`).bind(match.metadata.episode);
      }
      if (match.metadata.kind === "question") {
        return env.DB.prepare(`SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
                               FROM segments s JOIN episodes e ON e.id=s.episode
                               WHERE s.episode=? AND s.part=? AND s.start <= ? ORDER BY s.start DESC LIMIT 1`)
          .bind(match.metadata.episode, match.metadata.part || 1, (match.metadata.start || 0) + 15);
      }
      return env.DB.prepare(`SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
                             FROM segments s JOIN episodes e ON e.id=s.episode
                             WHERE s.episode=? AND s.segment_id=?`).bind(match.metadata.episode, match.metadata.segment_id);
    });
    const rows = statements.length ? await timed(timings, "hydrate", () => env.DB.batch(statements)) : [];
    // Repeated chunk hits from one episode should not drown out other episodes.
    const semanticScores = new Map();
    rows.forEach((result, index) => result.results.forEach(row => {
      const item = group(row);
      const semScore = matches[index].semanticScore;
      semanticScores.set(item.episode, Math.max(
        semanticScores.get(item.episode) || 0, semScore
      ));
      item.reasons.add(matches[index].metadata.kind === "question" ? "問い一致" : "意味一致");
      if (row.text) {
        recordHit(item, { ...row, semantic: true, hitScore: semScore });
      }
    }));
    for (const [episode, score] of semanticScores) {
      const item = groups.get(episode);
      item.score += score;
      // Speaker + semantic topic match (e.g. "ピジェさんがAIについて話していた回") gets a combo boost.
      if (item.speakerMatch && tokens.length >= 1 && item.speakerMatch !== normalized) {
        item.score += 0.05;
      }
    }
  } catch (error) {
    // Lexical search remains useful while AI or the vector index is unavailable.
    console.error("semantic search unavailable", error);
  }
  timings.semantic = performance.now() - semanticStart;
  const fuzzyStart = performance.now();

  if (groups.size < 10 && Array.from(normalized).length >= 4) {
    const grams = trigrams(query);
    const candidates = fuzzyTrigrams(query);
    const fuzzyTerm = candidates.map(quoted).join(" OR ");
    const fuzzyRows = await env.DB.prepare(
      `SELECT s.episode,e.title,e.slug,e.published_at,e.actors,e.description,s.spotify_id,s.part,s.start,s.speaker,s.text,s.speaker_turns
       FROM segments_fts f JOIN segments s ON s.rowid=f.rowid JOIN episodes e ON e.id=s.episode
       WHERE segments_fts MATCH ? ORDER BY bm25(segments_fts) LIMIT 200`
    ).bind(fuzzyTerm).all();
    fuzzyRows.results.forEach(row => {
      const text = normalize(row.text);
      const exactMatches = grams.filter(gram => text.includes(gram)).length;
      const candidateMatches = candidates.filter(gram => text.includes(gram)).length;
      const required = grams.length <= 3 ? 1 : Math.ceil(grams.length * 0.45);
      if (Math.max(exactMatches, candidateMatches) < required) return;
      const coverage = Math.max(exactMatches / grams.length, candidateMatches / candidates.length);
      const item = group(row);
      const hitScore = (0.5 + coverage) / 60;
      item.score += hitScore;
      item.reasons.add("あいまい一致");
      recordHit(item, { ...row, fuzzy: true, coverage, hitScore });
    });
  }

  timings.fuzzy = performance.now() - fuzzyStart;
  const metadataGrams = trigrams(query.replace(/[?？!！]/g, ""));
  if (metadataGrams.length >= 2) {
    for (const item of groups.values()) {
      const metadata = normalize([item.title, item.actors, item.description].join(" "));
      const hits = metadataGrams.filter(gram => metadata.includes(gram)).length;
      const coverage = hits / metadataGrams.length;
      if (hits >= 2 && coverage >= 0.35) {
        item.score += 0.10 * coverage * coverage;
        item.reasons.add("概要一致");
      }
    }
  }

  const needles = [...new Set([query, ...tokens, ...variants, ...trigrams(query)])];
  const highlightTerms = [...new Set([query, ...tokens, ...variants])]
    .filter(term => term.length >= 2).slice(0, 8);
  for (const item of groups.values()) {
    item.hits.sort((a, b) => (b.hitScore || 0) - (a.hitScore || 0) || a.start - b.start);
  }
  const ranked = [...groups.values()]
    .sort((a, b) => b.score - a.score || b.published_at.localeCompare(a.published_at));
  const candidates = ranked.slice(0, 30);
  if (candidates.length > 1) {
    if (await timed(timings, "rerank", () => rerankCandidates(env, meaning, candidates, timings, needles))) {
      ranked.sort((a, b) => b.score - a.score || b.published_at.localeCompare(a.published_at));
    }
  }

  return {
    terms: highlightTerms,
    results: ranked
      .slice(0, 20)
      .map(item => ({
        ...item, reasons: undefined, score: undefined, description: undefined, show_notes: undefined,
        speakerMatch: undefined, lexicalSegmentHits: undefined, matchedTokens: undefined,
        reason: [...item.reasons].join("・"),
        url: `https://www.arkbfm.com/episode/${item.slug}`,
        hits: item.hits.slice(0, 3)
          .map(({ description, speaker_turns, hitScore, ...hit }) => {
            const lines = labeledExcerpt({ ...hit, speaker_turns }, needles);
            const start = lines[0]?.start ?? hit.start;
            // The listening feed plays this moment with captions; a couple of seconds early so the line is not clipped.
            const from = Math.max(0, Math.floor(start) - 2);
            const listen = `https://www.arkbfm.com/listen/?ep=${encodeURIComponent(item.slug)}&t=${from}` +
              (hit.part > 1 ? `&p=${hit.part}` : "") + "&from=search";
            return { ...hit, start, timestamp: timestamp(start), lines, listen,
              text: lines.map(line => line.text).join(" ") };
          }),
      })),
  };
}

// Captions for the listening feed (www.arkbfm.com/listen/ and the home page's question of the day): one
// clip's lines per request, cut from the rows scripts/build_captions.py writes (captions.sql). Those rows
// hold only published answers' spans, so no request can reach past them or into a hidden question.
const CAPTION_ORIGINS = new Set([
  "https://www.arkbfm.com", "https://arkbfm.com", "http://localhost:4000", "http://127.0.0.1:4000",
]);
// Must match BUCKET_SECONDS and MARGIN_SECONDS in scripts/build_captions.py.
const CAPTION_BUCKET_SECONDS = 300;
const CAPTION_LEAD_SECONDS = 5;
// The longest moment (?ep=&t=&e=) served at once; the page asks for a longer one in pieces.
const CAPTION_MAX_SPAN_SECONDS = 300;
const CAPTION_CACHE_TTL_SECONDS = 86400;
const CAPTION_BROWSER_TTL_SECONDS = 3600;
const CAPTION_MISSING_TTL_SECONDS = 300;
// The generation is read from D1 at most this often per isolate, so a cache hit costs no D1 query.
const CAPTION_VERSION_TTL_MS = 60000;
// Slugs are like "166", "101_5" or "118.5".
const CLIP_ID = /^[0-9A-Za-z_.-]{1,40}\.c?\d{1,4}$/;
const EPISODE_SLUG = /^[0-9A-Za-z_.-]{1,40}$/;
let captionVersion = { value: null, at: -Infinity };
let searchVersion = { value: null, at: -Infinity };

function captionHeaders(origin, cacheControl) {
  return {
    "content-type": "application/json; charset=utf-8",
    "cache-control": cacheControl,
    "access-control-allow-origin": origin,
    "access-control-allow-methods": "GET",
    vary: "Origin",
    "x-content-type-options": "nosniff",
    "x-robots-tag": "noindex, nofollow, noarchive",
  };
}

// Returns { clip } or { episode, part, start, end } (part 0-based, seconds), or { error }.
function parseCaptionRequest(params) {
  const clip = params.get("c");
  const episode = params.get("ep");
  if (clip !== null && episode !== null) return { error: "c と ep は同時に指定できません" };
  if (clip !== null) return CLIP_ID.test(clip) ? { clip } : { error: "クリップIDが不正です" };
  if (episode === null) return { error: "c または ep を指定してください" };
  if (!EPISODE_SLUG.test(episode)) return { error: "エピソードが不正です" };
  const integer = (name, fallback) => {
    const value = params.get(name);
    if (value === null && fallback !== undefined) return fallback;
    return /^\d{1,6}$/.test(value ?? "") ? Number(value) : NaN;
  };
  const part = integer("p", 1), start = integer("t"), end = integer("e");
  if (!(part >= 1 && part <= 9) || !(start <= 86400) || !(end <= 86400)) return { error: "時刻またはパートが不正です" };
  if (end <= start || end - start > CAPTION_MAX_SPAN_SECONDS) {
    return { error: `区間は${CAPTION_MAX_SPAN_SECONDS}秒以内で指定してください` };
  }
  return { episode, part: part - 1, start, end };
}

// The page's own rule (js/listen.js): lines and voice changes of the clip's part from a little before its
// start to its end, the voice already talking at that point, and only the speakers those name.
// rows: the part's buckets that overlap the clip, in order.
function sliceCaptions(rows, speakers, { part, start, end }) {
  const from = start - CAPTION_LEAD_SECONDS;
  const inClip = entry => entry[0] === part && entry[1] >= from && entry[1] < end;
  const lines = [], turns = [];
  let before = null;
  rows.forEach((row, index) => {
    const rowTurns = JSON.parse(row.turns);
    if (index === 0) {
      before = row.carry ? JSON.parse(row.carry) : null;
      for (const turn of rowTurns) if (turn[1] < from) before = turn;
    }
    lines.push(...JSON.parse(row.lines).filter(inClip));
    turns.push(...rowTurns.filter(inClip));
  });
  if (!lines.length) return null;
  if (before) turns.unshift(before);
  const used = new Set([...lines.map(line => line[2]), ...turns.map(turn => turn[2])]);
  const shown = Object.fromEntries(Object.entries(speakers).filter(([key]) => used.has(key)));
  return turns.length ? { speakers: shown, lines, turns } : { speakers: shown, lines };
}

async function captionCacheVersion(env) {
  if (Date.now() - captionVersion.at < CAPTION_VERSION_TTL_MS) return captionVersion.value;
  try {
    const row = await env.DB.prepare("SELECT version FROM caption_cache_version WHERE id=1").first();
    captionVersion = { value: row?.version || null, at: Date.now() };
  } catch (error) {
    // Serve from D1 uncached rather than fail; try again on the next request.
    console.error("caption cache version unavailable", error);
    return null;
  }
  return captionVersion.value;
}

async function lookupCaptions(env, wanted) {
  let span = wanted;
  if (wanted.clip) {
    const clip = await env.DB.prepare("SELECT episode,part,start,end FROM caption_clips WHERE id=?")
      .bind(wanted.clip).first();
    if (!clip) return null;
    span = clip;
  }
  const first = Math.max(0, Math.floor((span.start - CAPTION_LEAD_SECONDS) / CAPTION_BUCKET_SECONDS));
  const last = Math.max(first, Math.floor((span.end - 0.001) / CAPTION_BUCKET_SECONDS));
  const [chunks, episode] = await env.DB.batch([
    env.DB.prepare(`SELECT bucket,lines,turns,carry FROM caption_chunks
                    WHERE episode=? AND part=? AND bucket BETWEEN ? AND ? ORDER BY bucket`)
      .bind(span.episode, span.part, first, last),
    env.DB.prepare("SELECT speakers FROM caption_episodes WHERE episode=?").bind(span.episode),
  ]);
  const speakers = episode.results[0] ? JSON.parse(episode.results[0].speakers) : {};
  return sliceCaptions(chunks.results, speakers, span);
}

async function captions(request, env, ctx) {
  const origin = request.headers.get("origin");
  // Only the site's own pages may ask; scripted downloads without a browser's Origin are turned away.
  if (!CAPTION_ORIGINS.has(origin)) {
    return new Response(JSON.stringify({ error: "許可されていない参照元です" }), { status: 403,
      headers: { ...headers, vary: "Origin" } });
  }
  const reply = (data, status, cacheControl = "no-store", extraHeaders = {}) =>
    new Response(typeof data === "string" ? data : JSON.stringify(data),
      { status, headers: { ...captionHeaders(origin, cacheControl), ...extraHeaders } });
  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: captionHeaders(origin, "public, max-age=86400") });
  }
  if (request.method !== "GET") return reply({ error: "GETのみ利用できます" }, 405, "no-store", { allow: "GET, OPTIONS" });

  // Its own budget, so listening never uses up searches (and the other way round).
  const rate = await env.CAPTION_RATE_LIMIT.limit({ key: request.headers.get("cf-connecting-ip") || "unknown" });
  if (!rate.success) return reply({ error: "字幕の取得が多すぎます。1分後にお試しください" }, 429, "no-store", { "retry-after": "60" });

  const wanted = parseCaptionRequest(new URL(request.url).searchParams);
  if (wanted.error) return reply({ error: wanted.error }, 400);

  const version = await captionCacheVersion(env);
  const cache = version ? globalThis.caches?.default : undefined;
  const cacheUrl = new URL(request.url);
  cacheUrl.pathname = "/__caption_cache/v1";
  cacheUrl.search = new URLSearchParams(wanted.clip ? { v: version, c: wanted.clip }
    : { v: version, ep: wanted.episode, p: wanted.part, t: wanted.start, e: wanted.end }).toString();
  const cacheKey = new Request(cacheUrl.toString(), { method: "GET" });
  let cached;
  try { cached = await cache?.match(cacheKey); }
  catch (error) { console.error("caption cache read unavailable", error); }
  if (cached) {
    return reply(await cached.text(), cached.status,
      `public, max-age=${cached.status === 200 ? CAPTION_BROWSER_TTL_SECONDS : CAPTION_MISSING_TTL_SECONDS}`,
      { "x-caption-cache": "HIT" });
  }

  let found;
  try {
    found = await lookupCaptions(env, wanted);
  } catch (error) {
    // Most likely the tables are being swapped by captions.sql; the page plays on without captions.
    console.error("captions unavailable", error);
    return reply({ error: "字幕を読み込めませんでした" }, 503, "no-store", { "retry-after": "60" });
  }
  const status = found ? 200 : 404;
  const body = JSON.stringify(found || { error: "字幕が見つかりません" });
  if (cache && ctx?.waitUntil) {
    const entry = new Response(body, { status, headers: { "content-type": "application/json; charset=utf-8",
      "cache-control": `public, max-age=${found ? CAPTION_CACHE_TTL_SECONDS : CAPTION_MISSING_TTL_SECONDS}` } });
    ctx.waitUntil(cache.put(cacheKey, entry).catch(error => console.error("caption cache write unavailable", error)));
  }
  return reply(body, status,
    `public, max-age=${found ? CAPTION_BROWSER_TTL_SECONDS : CAPTION_MISSING_TTL_SECONDS}`, { "x-caption-cache": "MISS" });
}

async function searchCacheVersion(env) {
  if (Date.now() - searchVersion.at < CAPTION_VERSION_TTL_MS) return searchVersion.value;
  try {
    const row = await env.DB.prepare("SELECT version FROM search_cache_version WHERE id=1").first();
    searchVersion = { value: row?.version || null, at: Date.now() };
  } catch (error) {
    console.error("search cache version unavailable", error);
    return null;
  }
  return searchVersion.value;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/api/captions") return captions(request, env, ctx);
    if (request.method === "GET" && url.pathname === "/") {
      return new Response(HTML, { headers: { ...headers, "content-type": "text/html; charset=utf-8" } });
    }
    if (request.method !== "POST" || url.pathname !== "/api/search") {
      return new Response("Not found", { status: 404, headers: { "content-type": "text/plain; charset=utf-8" } });
    }

    const origin = request.headers.get("origin");
    if (origin && origin !== url.origin) {
      return json({ error: "許可されていない参照元です" }, 403);
    }
    if (!request.headers.get("content-type")?.toLowerCase().startsWith("application/json")) {
      return json({ error: "Content-Type は application/json が必要です" }, 415);
    }

    const rate = await env.SEARCH_RATE_LIMIT.limit({ key: request.headers.get("cf-connecting-ip") || "unknown" });
    if (!rate.success) return json({ error: "検索回数が多すぎます。1分後にお試しください" }, 429);

    let query;
    try {
      query = String((await request.json()).q || "").trim();
    } catch {
      return json({ error: "JSONが不正です" }, 400);
    }
    if (query.length < 2 || query.length > 100) {
      return json({ error: "検索語は2〜100文字で入力してください" }, 400);
    }

    // A D1 generation change makes old entries unreachable across data centers.
    const cacheVersion = await searchCacheVersion(env);
    const cache = cacheVersion ? globalThis.caches?.default : undefined;
    const cacheUrl = new URL(request.url);
    cacheUrl.pathname = "/__search_cache/v2";
    cacheUrl.search = new URLSearchParams({ v: cacheVersion, q: normalize(query) }).toString();
    const cacheKey = new Request(cacheUrl.toString(), { method: "GET" });
    const cacheStart = performance.now();
    let cached;
    try { cached = await cache?.match(cacheKey); }
    catch (error) { console.error("search cache read unavailable", error); }
    if (cached) {
      return new Response(cached.body, { status: cached.status,
        headers: { ...headers, "server-timing": `cache;dur=${(performance.now() - cacheStart).toFixed(1)}`,
          "x-search-cache": "HIT" } });
    }

    try {
      const start = performance.now();
      const timings = {};
      const { results, terms } = await search(env, query, timings);
      timings.total = performance.now() - start;
      const serverTiming = Object.entries(timings)
        .map(([name, duration]) => `${name};dur=${duration.toFixed(1)}`).join(", ");
      const response = json({ results, terms }, 200,
        { "server-timing": serverTiming, "x-search-cache": "MISS" });
      if (cache && ctx?.waitUntil) {
        const entry = new Response(response.clone().body, { status: 200,
          headers: { "content-type": "application/json; charset=utf-8",
            "cache-control": `public, max-age=${SEARCH_CACHE_TTL_SECONDS}` } });
        ctx.waitUntil(cache.put(cacheKey, entry)
          .catch(error => console.error("search cache write unavailable", error)));
      }
      return response;
    } catch (error) {
      console.error(error);
      return json({ error: "検索に失敗しました" }, 500);
    }
  },
};

export { normalize, semanticQuery, extractSpeakerHints, isNaturalSentence, parseNaturalQuery, trigrams, fuzzyTrigrams, editDistance, rerankCandidates, labeledExcerpt,
  parseCaptionRequest, sliceCaptions };
