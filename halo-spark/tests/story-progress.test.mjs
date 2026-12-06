import test from "node:test";
import assert from "node:assert/strict";
import { calculateStoryProgress } from "../src/story-progress.mjs";

test("finishes the camera story at the configured 67% scroll point", () => {
  const totalScroll = 10000;
  const endScroll = totalScroll * 0.67;
  assert.equal(calculateStoryProgress(0, totalScroll), 0);
  assert.equal(calculateStoryProgress(endScroll, totalScroll), 1);
  assert.equal(calculateStoryProgress(endScroll + 300, totalScroll), 1);
});

test("keeps progress bounded for negative scroll and short pages", () => {
  assert.equal(calculateStoryProgress(-20, 900), 0);
  assert.equal(calculateStoryProgress(2000, 900), 1);
});
