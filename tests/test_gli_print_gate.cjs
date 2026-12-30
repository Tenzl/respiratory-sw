const { strict: assert } = require("node:assert");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");
const { join } = require("node:path");

const listeners = {};
const register = (name, callback) => { (listeners[name] ||= []).push(callback); };
const attributes = {
    "gli-selection": {dataset: {reviewKey: "batch:1"}},
    "gli-review-identity": {dataset: {reviewKey: "batch:0"}},
    "svc-card": {hidden: true},
    "svc-graph": {querySelector: () => ({layout: {meta: {reviewKey: "batch:0"}}})},
    "fv-graph": {querySelector: () => ({layout: {meta: {reviewKey: "batch:0"}}})},
    "vt-graph": {querySelector: () => ({layout: {meta: {reviewKey: "batch:0"}}})},
};
let prints = 0;
runInNewContext(readFileSync(join(__dirname, "../dashboard/assets/gli-print.js"), "utf8"), {
    document: {addEventListener: register,
               getElementById: id => attributes[id]},
    window: {addEventListener: register,
             print: () => { prints++; }},
});
const click = () => listeners.click.forEach(listener => listener({target: {id: "gli-print"}}));
click();
assert.equal(prints, 0, "a stale patient panel must not print");
attributes["gli-review-identity"].dataset.reviewKey = "batch:1";
click();
assert.equal(prints, 0, "stale figures must not print with a fresh patient panel");
for (const id of ["fv-graph", "vt-graph"]) {
    attributes[id].querySelector = () => ({layout: {meta: {reviewKey: "batch:1"}}});
}
click();
assert.equal(prints, 1, "a hidden svc figure must not block printing");
attributes["svc-card"].hidden = false;
click();
assert.equal(prints, 1, "a visible stale svc figure must block printing");
attributes["svc-graph"].querySelector = () => ({layout: {meta: {reviewKey: "batch:1"}}});
click();
assert.equal(prints, 2, "a matching selection, review, and all three figures may print");
