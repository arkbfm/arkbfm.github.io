#!/usr/bin/env node
/**
 * Local benchmark evaluation for natural-language & keyword search against import.sql + vector-documents.json.
 * Usage: node cloudflare-search/eval_search.mjs
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

const workerUrl = new URL("worker.js", import.meta.url);
const worker = await import(workerUrl.href);

const importSql = readFileSync(new URL("import.sql", import.meta.url), "utf8");
const vectorDocs = JSON.parse(readFileSync(new URL("vector-documents.json", import.meta.url), "utf8"));

function openD1FromSql(sql) {
  const db = new DatabaseSync(":memory:");
  db.exec(sql);
  const statement = (query, args = []) => ({
    bind: (...values) => statement(query, values),
    first: async () => db.prepare(query).get(...args) ?? null,
    all: async () => ({ results: db.prepare(query).all(...args) }),
  });
  return {
    db,
    prepare: query => statement(query),
    batch: async statements => Promise.all(statements.map(item => item.all())),
  };
}

// Precompute normalized trigram sets for deterministic local semantic retrieval simulation.
const indexedDocs = vectorDocs.map(doc => {
  const norm = worker.normalize(doc.text);
  const grams = new Set(worker.trigrams(norm));
  return { ...doc, norm, grams };
});

function scoreDoc(doc, queryText) {
  const qNorm = worker.normalize(queryText);
  if (!qNorm) return 0;
  let score = 0;
  if (doc.norm.includes(qNorm)) score += 0.5;
  const qGrams = worker.trigrams(qNorm);
  if (qGrams.length) {
    let hits = 0;
    for (const gram of qGrams) if (doc.grams.has(gram)) hits++;
    score += (hits / qGrams.length) * 0.45;
  } else if (qNorm.length >= 2 && doc.norm.includes(qNorm)) {
    score += 0.4;
  }
  if (doc.metadata.kind === "episode") score *= 1.05;
  return score;
}

const SIMULATED_QPARSE = {
  "ピジェさんがオーブンレンジについて話していた回を探して": { speaker: "ピジェ", topic: "オーブンレンジ", keywords: ["オーブンレンジ"] },
  "ピジェさんがクララとお日さまについて話していた回を探して": { speaker: "ピジェ", topic: "クララとお日さま", keywords: ["クララとお日さま", "クララ"] },
  "ピジェさんが立山旅行について話していた回を探して": { speaker: "ピジェ", topic: "立山旅行", keywords: ["立山旅行", "立山"] },
  "ピジェさんがブログについて話していた回を探して": { speaker: "ピジェ", topic: "ブログ", keywords: ["ブログ"] },
  "ピジェさんがハイエクについて話していた回を探して": { speaker: "ピジェ", topic: "ハイエク", keywords: ["ハイエク"] },
  "ピジェさんが刑法について話していた回を探して": { speaker: "ピジェ", topic: "刑法", keywords: ["刑法"] },
  "ピジェさんが転職について話していた回を探して": { speaker: "ピジェ", topic: "転職", keywords: ["転職"] },
  "ピジェさんが餃子について話していた回を探して": { speaker: "ピジェ", topic: "餃子", keywords: ["餃子"] },
  "ピジェさんがAIについて話していた回を探して": { speaker: "ピジェ", topic: "AI", keywords: ["AI"] },
  "ピジェさんが映画について話していた回を探して": { speaker: "ピジェ", topic: "映画", keywords: ["映画"] },
  "ぴじぇさんが餃子について話していた回を探して": { speaker: "ぴじぇ", topic: "餃子", keywords: ["餃子"] },
  "ピジェが刑法について話していた回": { speaker: "ピジェ", topic: "刑法", keywords: ["刑法"] },
  "ピジェさんがLLM評価の仕事について話していた回を探して": { speaker: "ピジェ", topic: "LLM評価の仕事", keywords: ["LLM評価", "LLM"] },
  "ムートさんがラーメンについて話していた回を探して": { speaker: "ムート", topic: "ラーメン", keywords: ["ラーメン"] },
  "空飛ぶムートさんがAIについて話していた回を探して": { speaker: "空飛ぶムート", topic: "AI", keywords: ["AI"] },
  "Marcさんとピジェさんが餃子について話していた回": { speaker: "Marc", topic: "餃子", keywords: ["餃子"] },
  "モラズさんがAIについて話していた回を探して": { speaker: "モラズ", topic: "AI", keywords: ["AI"] },
  "うっしーさんがAIについて話していた回を探して": { speaker: "うっしー", topic: "AI", keywords: ["AI"] },
  "ごま油の話をしてた回": { speaker: "", topic: "ごま油", keywords: ["ごま油"] },
  "本名で活動する話": { speaker: "", topic: "本名で活動", keywords: ["本名", "活動"] },
  "きゅうりについて話していた回": { speaker: "", topic: "きゅうり", keywords: ["きゅうり"] },
};

function createEvalEnv(d1, { enableLlmParser = true } = {}) {
  let currentMeaning = "";
  const traces = { vectorFilters: [], jevQueries: [], jevCandidateSpeakers: [] };

  return {
    traces,
    env: {
      DB: d1,
      AI: {
        run: async (model, input) => {
          if (model === "@cf/meta/llama-3.2-3b-instruct") {
            if (!enableLlmParser) throw new Error("LLM disabled for fallback test");
            const hit = SIMULATED_QPARSE[input.messages?.[1]?.content];
            return { response: hit ? JSON.stringify(hit) : "" };
          }
          if (model === "@cf/qwen/qwen3-embedding-0.6b") {
            currentMeaning = input.queries?.[0] || "";
            return { data: [Array(256).fill(0.05)] };
          }
          if (model === "typesafe/jev") {
            traces.jevQueries.push(input.state.query);
            traces.jevCandidateSpeakers.push(input.state.candidates.some(c => c.text.includes("出演:")));
            const qKana = worker.toKanaNorm(input.state.query);
            const topicPart = worker.stripSpeakerPrefix(
              worker.semanticQuery(worker.normalize(input.state.query)),
              ["ピジェ", "ぴじぇ", "空飛ぶムート", "ムート", "marc", "モラズ", "うっしー"],
            );
            const requestedSpeakers = ["ピジェ", "ムート", "marc", "モラズ", "うっしー"]
              .filter(s => qKana.includes(worker.toKanaNorm(s)));
            const answers = Object.fromEntries(input.state.candidates.map((cand, idx) => {
              const cNorm = worker.normalize(cand.text);
              const cKana = worker.toKanaNorm(cand.text);
              let score = 0.2;
              if (topicPart.length >= 2 && !requestedSpeakers.some(s => worker.toKanaNorm(s) === worker.toKanaNorm(topicPart))
                && cNorm.includes(topicPart)) {
                score += 0.45;
              }
              for (const spk of requestedSpeakers) {
                if (cKana.includes(worker.toKanaNorm(spk))) score += 0.3;
              }
              return [`candidate_${idx}`, { noul: Math.min(0.99, score) }];
            }));
            return { answers };
          }
          if (model === "@cf/baai/bge-reranker-base") {
            return {
              response: input.contexts.map((_, id) => ({ id, score: 0.0001 })),
            };
          }
          throw new Error(`Unexpected AI model: ${model}`);
        },
      },
      VECTORS: {
        query: async (_vector, opts = {}) => {
          traces.vectorFilters.push(opts.filter || null);
          const filter = opts.filter || {};
          const epSet = filter.episode?.$in ? new Set(filter.episode.$in) : null;
          const matches = [];
          for (const doc of indexedDocs) {
            if (filter.kind && doc.metadata.kind !== filter.kind) continue;
            if (epSet && !epSet.has(doc.metadata.episode)) continue;
            const score = scoreDoc(doc, currentMeaning);
            if (score > 0) matches.push({ id: doc.id, score, metadata: doc.metadata });
          }
          matches.sort((a, b) => b.score - a.score);
          return { matches: matches.slice(0, opts.topK || 20) };
        },
      },
    },
  };
}

const CASES = [
  { query: "ピジェさんがオーブンレンジについて話していた回を探して", expectedAny: ["167"], topK: 1, expectSpeaker: "ピジェ", expectScopedBatches: [20, 20, 2] },
  { query: "ピジェさんがクララとお日さまについて話していた回を探して", expectedAny: ["163"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんが立山旅行について話していた回を探して", expectedAny: ["118-1"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんがブログについて話していた回を探して", expectedAny: ["158", "139", "84-2"], topK: 3, expectSpeaker: "ピジェ" },
  { query: "ピジェさんがハイエクについて話していた回を探して", expectedAny: ["151"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんが刑法について話していた回を探して", expectedAny: ["167"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんが転職について話していた回を探して", expectedAny: ["149", "158"], topK: 2, expectSpeaker: "ピジェ" },
  { query: "ピジェさんが餃子について話していた回を探して", expectedAny: ["163"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんがAIについて話していた回を探して", expectedAny: ["167", "163", "158", "151", "149", "129"], topK: 3, expectSpeaker: "ピジェ" },
  { query: "ピジェさんが映画について話していた回を探して", expectedAny: ["95", "158", "72-2", "77", "64_5"], topK: 3, expectSpeaker: "ピジェ" },
  { query: "ぴじぇさんが餃子について話していた回を探して", expectedAny: ["163"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェが刑法について話していた回", expectedAny: ["167"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ピジェさんがLLM評価の仕事について話していた回を探して", expectedAny: ["158"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "ムートさんがラーメンについて話していた回を探して", expectedAny: ["112", "67-2", "140"], topK: 3, expectSpeaker: "ムート" },
  { query: "空飛ぶムートさんがAIについて話していた回を探して", expectedAny: ["164", "158_5", "157", "147_5", "140"], topK: 3, expectSpeaker: "空飛ぶムート" },
  { query: "Marcさんとピジェさんが餃子について話していた回", expectedAny: ["163"], topK: 1, expectSpeaker: "ピジェ" },
  { query: "モラズさんがAIについて話していた回を探して", expectedAny: ["158_5", "147_5", "138_5", "111_5-1"], topK: 3, expectSpeaker: "モラズ" },
  { query: "うっしーさんがAIについて話していた回を探して", expectedAny: ["35", "2"], topK: 2, expectSpeaker: "うっしー" },
  { query: "ピジェ", expectedSpeaker: "ピジェ", topK: 1, speakerOnly: true },
  { query: "ぴじぇさん", expectedSpeaker: "ピジェ", topK: 1, speakerOnly: true },
  { query: "ごま油の話をしてた回", forbidReason: "話者名一致" },
  { query: "本名で活動する話", forbidReason: "話者名一致" },
  { query: "きゅうりについて話していた回", forbidReason: "話者名一致" },
];

const d1 = openD1FromSql(importSql);

for (const mode of [
  { name: "LLM parser active", enableLlmParser: true },
  { name: "LLM parser fallback (null)", enableLlmParser: false },
]) {
  console.log(`\n=== Benchmark: ${mode.name} ===`);
  let top1Hits = 0;
  let top3Hits = 0;
  let rankedTotal = 0;
  let passed = 0;

  for (const tc of CASES) {
    const { env, traces } = createEvalEnv(d1, { enableLlmParser: mode.enableLlmParser });
    const res = await worker.search(env, tc.query);
    const ids = res.results.map(r => r.episode);

    if (tc.forbidReason) {
      const violated = res.results.some(r => r.reason.includes(tc.forbidReason));
      assert(!violated, `[${mode.name}] False positive '${tc.forbidReason}' on "${tc.query}"`);
      passed++;
      console.log(`PASS | trap   | "${tc.query}" -> no '${tc.forbidReason}' (top3=${ids.slice(0, 3).join(",")})`);
      continue;
    }

    rankedTotal++;
    let bestRank;
    if (tc.speakerOnly) {
      const spkEps = new Set(
        d1.db.prepare("SELECT DISTINCT episode FROM episode_speakers WHERE instr(lower(speaker), ?) > 0")
          .all(tc.expectedSpeaker.toLowerCase())
          .map(r => r.episode),
      );
      assert(ids.length > 0 && ids.slice(0, 5).every(id => spkEps.has(id)),
        `[${mode.name}] "${tc.query}" top-5 must all belong to ${tc.expectedSpeaker}, got [${ids.slice(0, 5).join(", ")}]`);
      bestRank = 1;
      top1Hits++;
      top3Hits++;
    } else {
      bestRank = ids.findIndex(id => tc.expectedAny.includes(id)) + 1; // 1-based, 0 if missing
      if (bestRank === 1) top1Hits++;
      if (bestRank >= 1 && bestRank <= 3) top3Hits++;
      assert(bestRank >= 1 && bestRank <= tc.topK,
        `[${mode.name}] "${tc.query}" expected ${tc.expectedAny.join("/")} within top-${tc.topK}, got [${ids.slice(0, 5).join(", ")}]`);
    }

    if (tc.expectSpeaker && res.results.length > 1) {
      assert(traces.jevQueries.some(q => q.includes(tc.expectSpeaker)),
        `[${mode.name}] Jev query missing speaker '${tc.expectSpeaker}' for "${tc.query}": ${traces.jevQueries}`);
      assert(traces.jevCandidateSpeakers.some(Boolean),
        `[${mode.name}] Jev candidate text missing cast for "${tc.query}"`);
    }
    if (tc.expectScopedBatches) {
      const batches = traces.vectorFilters.filter(f => f?.episode?.$in).map(f => f.episode.$in.length);
      assert.deepEqual(batches, tc.expectScopedBatches,
        `[${mode.name}] Scoped vector batches mismatch for "${tc.query}": ${batches}`);
    }

    passed++;
    console.log(`PASS | rank=${bestRank} | "${tc.query}" -> top3=[${ids.slice(0, 3).join(", ")}]`);
  }
  console.log(`Summary (${mode.name}): ${passed}/${CASES.length} assertions passed | Top-1=${top1Hits}/${rankedTotal}, Top-3=${top3Hits}/${rankedTotal}`);
}
