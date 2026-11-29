const assert = require('node:assert/strict');
const vi = require('./web/vi.js');
// Repeated DOM mutation translation must converge rather than freeze the UI.
for (const text of ['Sharpe','Bollinger','UNAVAILABLE','STALE','LIVE','DEMO_LIVE_ESTIMATE','Historical VaR','SSI market data','ASSUMED_90D_REPORTING_LAG','PREMIUM','DISCOUNT','CONVERGING','DIVERGING','UNDERLYING_MISMATCH','Derivatives','DATA_REVIEW','MISSING_TA']) {
  const translated = vi.tr(text);
  assert.equal(vi.tr(translated), translated, text);
}
assert.equal(vi.tr('DATA_REVIEW'), 'Chưa đủ lịch sử (< 252P)');
assert.ok(!vi.tr('DATA_REVIEW').includes('rà soát'));
const report = vi.localize({research_valid:false, execution:'Next session open', final_equity:120000000, missing:null, ticket:'private'});
assert.equal(report[vi.key('research_valid')], 'Không');
assert.equal(report[vi.key('final_equity')], '120.000.000');
assert.ok(!JSON.stringify(report).includes('private'));
assert.ok(!Object.hasOwn(report,'missing'));
assert.deepEqual(vi.localize(['STALE','UNAVAILABLE']),[vi.tr('STALE'),vi.tr('UNAVAILABLE')]);
console.log('Vietnamese rendering: stable repeated translations, explicit false research status, numeric formatting and private ticket exclusion passed.');
