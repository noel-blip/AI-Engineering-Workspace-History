const test = require("node:test");
const assert = require("node:assert/strict");
const { calculateTotal } = require("./cart");

test("calculateTotal adds all item prices", () => {
    assert.equal(calculateTotal([10, 20, 5]), 35);
});

test("calculateTotal returns zero for an empty cart", () => {
    assert.equal(calculateTotal([]), 0);
});
