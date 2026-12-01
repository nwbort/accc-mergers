// Australia Merged's usage counters (POST /event), run against the Worker's
// own fetch handler with D1 and KV faked: which names it accepts, and that
// an accepted one is a bare count against the name and the day.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

function kv() {
  const store = new Map();
  return { get: async (k) => store.get(k) ?? null, put: async (k, v) => void store.set(k, v) };
}

let env;
let writes;

beforeEach(() => {
  writes = [];
  const db = {
    prepare: (sql) => ({
      bind: (...args) => ({
        run: async () => {
          writes.push({ sql, args });
          return {};
        },
      }),
    }),
  };
  env = { ENVIRONMENT: "production", RATE_LIMIT_KV: kv(), DB: db, FEEDBACK_DB: db };
});

const ping = (type) =>
  worker.fetch(
    new Request("https://signup.mergers.fyi/event", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "1.2.3.4" },
      body: JSON.stringify({ type }),
    }),
    env,
  );

for (const type of [
  "merged_open",
  "merged_start",
  "merged_complete",
  "merged_answer_quiz-weekday_Friday",
  "merged_answer_quiz-questions_16",
  "merged_answer_quiz-longest_MN-01072",
  "merged_answer_quiz-parties_eqt-fund-management-s-r-l",
  "merged_score_3_of_4",
  "merged_score_0_of_4",
  "merged_share_copy",
  "merged_share_native",
  "merged_share_linkedin",
  "merged_share_bluesky",
  "merged_share_email",
]) {
  test(`counts ${type}`, async () => {
    const res = await ping(type);
    assert.equal(res.status, 200);
    assert.equal(writes.length, 1);
    // The name and the day, and nothing else.
    assert.equal(writes[0].args[0], type);
    assert.equal(writes[0].args.length, 2);
  });
}

for (const type of [
  "merged_finish",
  "merged_share_facebook",
  "merged_answer_quiz-weekday_",
  "merged_answer_weekday_Friday",
  "merged_answer_quiz-weekday_Fri day",
  "merged_answer_quiz-weekday_<script>",
  "merged_score_3_of_",
  "merged_score_100_of_4",
]) {
  test(`refuses ${JSON.stringify(type)}`, async () => {
    const res = await ping(type);
    assert.equal(res.status, 400);
    assert.equal(writes.length, 0);
  });
}
