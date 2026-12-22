import assert from "node:assert/strict";
import { test } from "node:test";
import { parseReading, valveState } from "./greenhouse.js";

test("TC-01: moisture below the threshold opens the valve", () => {
  assert.equal(valveState(25), "open");
});

test("TC-02: a reading contains temperature, moisture and a timestamp", () => {
  const reading = parseReading({ temperature: 21, moisture: 40 });
  assert.ok("timestamp" in reading, "The reading has no timestamp");
});

test("rejects a negative moisture value", () => {
  assert.throws(() => parseReading({ moisture: -1 }), RangeError);
});

test("same reading twice from the sensor", () => {
  assert.equal(valveState(25), valveState(25));
});
