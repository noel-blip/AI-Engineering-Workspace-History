const test = require("node:test");
const assert = require("node:assert/strict");
const { greet } = require("./greet");

test("greets a user", () => {
    assert.equal(greet("Manjith"), "Hello, Manjith!");
});
