#!/usr/bin/env node
// Upsert all vectors from vectors.ndjson to Cloudflare Vectorize in 1,000-line NDJSON batches.
import { readFileSync } from "node:fs";
import { bumpSearchCacheVersion } from "./cache_version.mjs";

const config = Object.fromEntries(readFileSync(new URL(".env", import.meta.url), "utf8").split(/\r?\n/)
  .filter(line => line && !line.startsWith("#")).map(line => line.split(/=(.*)/s).slice(0, 2)));
const account = config.CLOUDFLARE_ACCOUNT_ID;
const token = config.CLOUDFLARE_API_TOKEN;
if (!account || !token) {
  throw new Error("CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are required");
}

const lines = readFileSync(new URL("vectors.ndjson", import.meta.url), "utf8")
  .trim().split("\n").filter(Boolean);
if (!lines.length) throw new Error("vectors.ndjson is empty");

const endpoint = `https://api.cloudflare.com/client/v4/accounts/${account}/vectorize/v2/indexes/arkbfm-search/upsert`;
const batchSize = 1000;

async function upsertBatch(batch, offset) {
  const body = batch.join("\n") + "\n";
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { authorization: `Bearer ${token}`, "content-type": "application/x-ndjson" },
        body,
        signal: AbortSignal.timeout(60000),
      });
      const result = await response.json();
      if (response.ok && result.success) return result.result;
      const errMsg = JSON.stringify(result.errors || result).slice(0, 400);
      if (response.status >= 400 && response.status < 500 && response.status !== 429) {
        throw new Error(`Vectorize upsert failed at ${offset}: ${errMsg}`);
      }
      if (attempt === 4) throw new Error(`Vectorize upsert failed at ${offset}: ${errMsg}`);
    } catch (error) {
      if (attempt === 4 || error.message?.startsWith("Vectorize upsert failed")) throw error;
    }
    await new Promise(resolve => setTimeout(resolve, 1000 * 2 ** attempt));
  }
}

for (let offset = 0; offset < lines.length; offset += batchSize) {
  const batch = lines.slice(offset, offset + batchSize);
  await upsertBatch(batch, offset);
  console.log(`upserted ${Math.min(offset + batchSize, lines.length)}/${lines.length} vectors`);
}

await bumpSearchCacheVersion(account, token);
console.log("invalidated search cache");
