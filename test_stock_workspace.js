'use strict';
const assert = require('node:assert/strict');
const { quoteModel } = require('./web/stock-workspace.js');

const signal = { signal_date: '2026-11-25', close: 44000 };
const quote = { price: 44600, price_as_of: '2026-11-28T00:14:00+07:00', change: 600, change_pct: 0.0136 };
const now = Date.parse('2026-11-28T00:14:10+07:00');

assert.equal(quoteModel(signal, {}, [], quote, now, false).source, 'SSI · Giá gần nhất');
assert.equal(quoteModel(signal, {}, [], quote, now, true).source, 'SSI · Giá khớp trong phiên');
assert.equal(quoteModel(signal, {}, [], quote, now + 60_000, true).source, 'SSI · Giá gần nhất');
console.log('stock workspace quote semantics: ok');
