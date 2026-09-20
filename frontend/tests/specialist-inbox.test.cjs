const test = require("node:test");
const assert = require("node:assert/strict");
const ts = require("typescript");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require("node:path").join(__dirname, "../lib/specialist-inbox.ts"), "utf8");
function helper(url) {
  const context = { exports: {}, process: { env: { NEXT_PUBLIC_SPECIALIST_INBOX_URL: url } }, encodeURIComponent };
  vm.runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, context);
  return context.exports.specialistInboxHref;
}
test("only submitted receipt exposes the canonical inbox; URL contains no credential", () => {
  const href = helper("https://specialist.trycarepath.us/hcp");
  assert.equal(href([]), null);
  assert.equal(href([{stage: "verified", data: {}}]), null);
  assert.equal(href([{stage: "submitted", data: {}}]), null);
  assert.equal(href([{stage: "submitted", data: {receipt_id: "safe-receipt", token: "private"}}]), "https://specialist.trycarepath.us/hcp?receipt=safe-receipt");
});
test("intentional fixture flow retains the local route", () => {
  assert.equal(helper(undefined)([{stage: "submitted", data: {receipt_id: "fixture"}}]), "/hcp?receipt=fixture");
});
