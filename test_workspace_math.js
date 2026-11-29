const assert=require('node:assert/strict');
const {performance}=require('./web/workspace-math.js');
assert.equal(performance([100,120,90,110]).maxDrawdown,-.25);
assert.ok(Math.abs(performance([100,120,90,110]).totalReturn-.1)<1e-12);
assert.equal(performance([100,120]).volatility,null);
assert.equal(performance([100,NaN]).totalReturn,null);
assert.equal(performance(Array(22).fill(100)).volatility,0);
assert.equal(performance([0,100]).maxDrawdown,null);
console.log('Comparison metrics: aligned prices, drawdown, sample threshold and missing values passed.');
