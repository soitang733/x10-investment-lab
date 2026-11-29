(() => {
  const TF_LABELS = { '1d': 'Ngày', '1w': 'Tuần', '1M': 'Tháng' };
  const DEFAULT_TIMEFRAMES = ['1d', '1w', '1M'];

  const INDICATOR_DEFS = [
    { key: 'ma10', label: 'MA (10)', group: 'Xu hướng', pane: 'main', color: '#38bdf8' },
    { key: 'ma20', label: 'MA (20)', group: 'Xu hướng', pane: 'main', color: '#2962ff' },
    { key: 'ma50', label: 'MA (50)', group: 'Xu hướng', pane: 'main', color: '#f59e0b' },
    { key: 'ma100', label: 'MA (100)', group: 'Xu hướng', pane: 'main', color: '#ec4899' },
    { key: 'ma200', label: 'MA (200)', group: 'Xu hướng', pane: 'main', color: '#a855f7' },
    { key: 'ema12', label: 'EMA (12)', group: 'Xu hướng', pane: 'main', color: '#06b6d4' },
    { key: 'ema20', label: 'EMA (20)', group: 'Xu hướng', pane: 'main', color: '#14b8a6' },
    { key: 'ema50', label: 'EMA (50)', group: 'Xu hướng', pane: 'main', color: '#fb923c' },
    { key: 'vwap', label: 'VWAP (20)', group: 'Xu hướng', pane: 'main', color: '#eab308' },
    { key: 'ichimoku', label: 'Ichimoku (9,26,52)', group: 'Xu hướng', pane: 'main', color: '#0ea5e9' },
    { key: 'psar', label: 'Parabolic SAR', group: 'Xu hướng', pane: 'main', color: '#f43f5e' },
    { key: 'supertrend', label: 'SuperTrend (10,3)', group: 'Xu hướng', pane: 'main', color: '#10b981' },
    { key: 'bb', label: 'Bollinger Bands (20,2)', group: 'Biến động / Kênh giá', pane: 'main', color: '#6366f1' },
    { key: 'kc', label: 'Keltner Channel (20,1.5)', group: 'Biến động / Kênh giá', pane: 'main', color: '#8b5cf6' },
    { key: 'dc', label: 'Donchian Channel (20)', group: 'Biến động / Kênh giá', pane: 'main', color: '#0284c7' },
    { key: 'rsi', label: 'RSI (14)', group: 'Dao động & Dòng tiền', pane: 'rsi', color: '#8b5cf6' },
    { key: 'macd', label: 'MACD (12,26,9)', group: 'Dao động & Dòng tiền', pane: 'macd', color: '#2962ff' },
    { key: 'stoch', label: 'Stochastic (14,3,3)', group: 'Dao động & Dòng tiền', pane: 'stoch', color: '#0ea5e9' },
    { key: 'atr', label: 'ATR (14)', group: 'Dao động & Dòng tiền', pane: 'atr', color: '#f97316' },
    { key: 'obv', label: 'OBV', group: 'Dao động & Dòng tiền', pane: 'obv', color: '#14b8a6' },
    { key: 'mfi', label: 'MFI (14)', group: 'Dao động & Dòng tiền', pane: 'mfi', color: '#ec4899' },
    { key: 'cci', label: 'CCI (20)', group: 'Dao động & Dòng tiền', pane: 'cci', color: '#eab308' },
    { key: 'adx', label: 'ADX (14)', group: 'Dao động & Dòng tiền', pane: 'adx', color: '#10b981' },
  ];

  const SUBPANE_KEYS = ['rsi', 'macd', 'stoch', 'atr', 'obv', 'mfi', 'cci', 'adx'];
  const GROUP_ORDER = ['Xu hướng', 'Biến động / Kênh giá', 'Dao động & Dòng tiền'];

  const isFin = (v) => typeof v === 'number' && Number.isFinite(v);

  function toNum(v, fallback = null) {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  }

  function svgEl(tag, attrs = {}) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
  }

  function h(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function isLightTheme() {
    return document.body.classList.contains('light');
  }

  function getChartColors() {
    const light = isLightTheme();
    return {
      bg: light ? '#ffffff' : '#131722',
      text: light ? '#131722' : '#d1d4dc',
      muted: light ? '#6a7180' : '#787b86',
      grid: light ? 'rgba(42, 46, 57, 0.06)' : 'rgba(255, 255, 255, 0.05)',
      border: light ? '#e0e3eb' : '#2a2e39',
      crosshair: light ? '#9598a1' : '#758696',
      up: '#089981',
      down: '#f23645',
      volUp: 'rgba(8, 153, 129, 0.36)',
      volDown: 'rgba(242, 54, 69, 0.36)',
      areaTop: 'rgba(41, 98, 255, 0.28)',
      areaBottom: 'rgba(41, 98, 255, 0.02)',
    };
  }

  function fmtPrice(v, digits = 2) {
    if (!isFin(v)) return '—';
    return v.toLocaleString('vi-VN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  function fmtVol(v) {
    if (!isFin(v) || v <= 0) return '—';
    if (v >= 1e9) return `${(v / 1e9).toFixed(2)} tỷ`;
    if (v >= 1e6) return `${(v / 1e6).toFixed(2)} tr`;
    if (v >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
    return Math.round(v).toLocaleString('vi-VN');
  }

  function fmtBarTime(t, interval) {
    if (typeof t === 'string') {
      if (interval === '1M' && t.length >= 7) return `${t.slice(5, 7)}/${t.slice(0, 4)}`;
      if (t.length >= 10) return `${t.slice(8, 10)}/${t.slice(5, 7)}/${t.slice(0, 4)}`;
      return t;
    }
    if (typeof t === 'number') {
      return new Date(t * 1000).toLocaleString('vi-VN', {
        timeZone: 'Asia/Ho_Chi_Minh',
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      });
    }
    return '—';
  }

  function normalizeTimeValue(t) {
    if (typeof t === 'number' && Number.isFinite(t)) return t;
    if (typeof t === 'string') {
      const trimmed = t.trim();
      if (/^\d{4}-\d{2}-\d{2}/.test(trimmed)) return trimmed.slice(0, 10);
      const parsed = Date.parse(trimmed);
      if (Number.isFinite(parsed)) return Math.floor(parsed / 1000);
    }
    return null;
  }

  function extractVnDay(asOf) {
    if (typeof asOf === 'string') {
      const s = asOf.trim();
      if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
      const ms = Date.parse(s);
      if (Number.isFinite(ms)) return new Date(ms).toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' });
    } else if (typeof asOf === 'number' && Number.isFinite(asOf)) {
      const ms = asOf > 1e12 ? asOf : asOf * 1000;
      return new Date(ms).toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' });
    }
    return new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' });
  }

  function barKeyForInterval(asOf, interval) {
    const day = extractVnDay(asOf);
    if (interval === '1w') {
      const [y, m, d] = day.split('-').map(Number);
      const dt = new Date(Date.UTC(y, m - 1, d));
      const wd = (dt.getUTCDay() + 6) % 7;
      dt.setUTCDate(dt.getUTCDate() - wd);
      return dt.toISOString().slice(0, 10);
    }
    if (interval === '1M') {
      return `${day.slice(0, 7)}-01`;
    }
    return day;
  }

  function normalizeBars(rawBars) {
    if (!Array.isArray(rawBars)) return [];
    const map = new Map();
    for (const row of rawBars) {
      if (!row) continue;
      const time = normalizeTimeValue(row.time ?? row.date);
      const close = toNum(row.close ?? row.value);
      if (time == null || close == null || close <= 0) continue;
      const open = toNum(row.open, close);
      const high = Math.max(toNum(row.high, close), open, close);
      const low = Math.min(toNum(row.low, close), open, close);
      if (!isFin(open) || !isFin(high) || !isFin(low) || low <= 0) continue;
      const volume = Math.max(0, toNum(row.volume, 0) || 0);
      map.set(time, { time, open, high, low, close, volume });
    }
    return [...map.values()].sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
  }

  function wrapWs(bars, values) {
    return bars.map((b, i) => {
      const v = values[i];
      return isFin(v) ? { time: b.time, value: v } : { time: b.time };
    });
  }

  function wrapFiltered(bars, values) {
    const out = [];
    for (let i = 0; i < bars.length; i++) {
      if (isFin(values[i])) out.push({ time: bars[i].time, value: values[i] });
    }
    return out;
  }

  function calcSMA(vals, period) {
    const out = new Array(vals.length).fill(null);
    let sum = 0;
    for (let i = 0; i < vals.length; i++) {
      sum += vals[i];
      if (i >= period) sum -= vals[i - period];
      if (i >= period - 1) out[i] = sum / period;
    }
    return out;
  }

  function calcEMA(vals, period) {
    const out = new Array(vals.length).fill(null);
    if (vals.length < period) return out;
    let seed = 0;
    for (let i = 0; i < period; i++) seed += vals[i];
    let ema = seed / period;
    out[period - 1] = ema;
    const k = 2 / (period + 1);
    for (let i = period; i < vals.length; i++) {
      ema = vals[i] * k + ema * (1 - k);
      out[i] = ema;
    }
    return out;
  }

  function calcWilderATR(bars, period) {
    const n = bars.length;
    const tr = new Array(n).fill(0);
    const atr = new Array(n).fill(null);
    for (let i = 0; i < n; i++) {
      const hVal = bars[i].high;
      const lVal = bars[i].low;
      if (i === 0) tr[i] = hVal - lVal;
      else {
        const pc = bars[i - 1].close;
        tr[i] = Math.max(hVal - lVal, Math.abs(hVal - pc), Math.abs(lVal - pc));
      }
    }
    if (n < period) return atr;
    let sum = 0;
    for (let i = 0; i < period; i++) sum += tr[i];
    let prev = sum / period;
    atr[period - 1] = prev;
    for (let i = period; i < n; i++) {
      prev = (prev * (period - 1) + tr[i]) / period;
      atr[i] = prev;
    }
    return atr;
  }

  function calcBB(bars, period = 20, mult = 2) {
    const closes = bars.map((b) => b.close);
    const mid = calcSMA(closes, period);
    const upper = new Array(bars.length).fill(null);
    const lower = new Array(bars.length).fill(null);
    for (let i = period - 1; i < closes.length; i++) {
      let sq = 0;
      const m = mid[i];
      for (let j = i - period + 1; j <= i; j++) {
        const d = closes[j] - m;
        sq += d * d;
      }
      const sd = Math.sqrt(sq / period);
      upper[i] = m + mult * sd;
      lower[i] = m - mult * sd;
    }
    return { mid, upper, lower };
  }

  function calcKC(bars, period = 20, mult = 1.5) {
    const closes = bars.map((b) => b.close);
    const mid = calcEMA(closes, period);
    const atr = calcWilderATR(bars, period);
    const upper = new Array(bars.length).fill(null);
    const lower = new Array(bars.length).fill(null);
    for (let i = 0; i < bars.length; i++) {
      if (isFin(mid[i]) && isFin(atr[i])) {
        upper[i] = mid[i] + mult * atr[i];
        lower[i] = mid[i] - mult * atr[i];
      }
    }
    return { mid, upper, lower };
  }

  function calcDonchian(bars, period = 20) {
    const n = bars.length;
    const upper = new Array(n).fill(null);
    const lower = new Array(n).fill(null);
    const mid = new Array(n).fill(null);
    for (let i = period - 1; i < n; i++) {
      let hi = -Infinity;
      let lo = Infinity;
      for (let j = i - period + 1; j <= i; j++) {
        if (bars[j].high > hi) hi = bars[j].high;
        if (bars[j].low < lo) lo = bars[j].low;
      }
      upper[i] = hi;
      lower[i] = lo;
      mid[i] = (hi + lo) / 2;
    }
    return { upper, mid, lower };
  }

  function calcRollingVWAP(bars, period = 20) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    for (let i = 0; i < n; i++) {
      const start = Math.max(0, i - period + 1);
      let pv = 0;
      let vol = 0;
      let tpSum = 0;
      let cnt = 0;
      for (let j = start; j <= i; j++) {
        const tp = (bars[j].high + bars[j].low + bars[j].close) / 3;
        const v = bars[j].volume > 0 ? bars[j].volume : 0;
        pv += tp * v;
        vol += v;
        tpSum += tp;
        cnt++;
      }
      out[i] = vol > 0 ? pv / vol : cnt > 0 ? tpSum / cnt : null;
    }
    return out;
  }

  function calcIchimoku(bars) {
    const n = bars.length;
    const midRange = (idx, len) => {
      if (idx < len - 1) return null;
      let hi = -Infinity;
      let lo = Infinity;
      for (let j = idx - len + 1; j <= idx; j++) {
        if (bars[j].high > hi) hi = bars[j].high;
        if (bars[j].low < lo) lo = bars[j].low;
      }
      return (hi + lo) / 2;
    };
    const tenkan = bars.map((_, i) => midRange(i, 9));
    const kijun = bars.map((_, i) => midRange(i, 26));
    const rawSpanA = bars.map((_, i) => (isFin(tenkan[i]) && isFin(kijun[i]) ? (tenkan[i] + kijun[i]) / 2 : null));
    const rawSpanB = bars.map((_, i) => midRange(i, 52));
    const spanA = new Array(n).fill(null);
    const spanB = new Array(n).fill(null);
    for (let i = 26; i < n; i++) {
      spanA[i] = rawSpanA[i - 26];
      spanB[i] = rawSpanB[i - 26];
    }
    return { tenkan, kijun, spanA, spanB };
  }

  function calcPSAR(bars, step = 0.02, maxStep = 0.2) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    if (n < 2) return out;
    let bull = bars[1].close >= bars[0].close;
    let sar = bull ? bars[0].low : bars[0].high;
    let ep = bull ? bars[1].high : bars[1].low;
    let af = step;
    out[0] = sar;
    for (let i = 1; i < n; i++) {
      const bar = bars[i];
      const prev = bars[i - 1];
      sar = sar + af * (ep - sar);
      if (bull) {
        sar = Math.min(sar, prev.low, i > 1 ? bars[i - 2].low : prev.low);
        if (bar.low < sar) {
          bull = false;
          sar = ep;
          ep = bar.low;
          af = step;
        } else if (bar.high > ep) {
          ep = bar.high;
          af = Math.min(maxStep, af + step);
        }
      } else {
        sar = Math.max(sar, prev.high, i > 1 ? bars[i - 2].high : prev.high);
        if (bar.high > sar) {
          bull = true;
          sar = ep;
          ep = bar.high;
          af = step;
        } else if (bar.low < ep) {
          ep = bar.low;
          af = Math.min(maxStep, af + step);
        }
      }
      out[i] = sar;
    }
    return out;
  }

  function calcSuperTrend(bars, period = 10, mult = 3) {
    const n = bars.length;
    const atr = calcWilderATR(bars, period);
    const out = [];
    let finalUpper = 0;
    let finalLower = 0;
    let dir = 1;
    let initialized = false;
    for (let i = 0; i < n; i++) {
      if (!isFin(atr[i])) continue;
      const hl2 = (bars[i].high + bars[i].low) / 2;
      const basicUpper = hl2 + mult * atr[i];
      const basicLower = hl2 - mult * atr[i];
      if (!initialized) {
        finalUpper = basicUpper;
        finalLower = basicLower;
        dir = bars[i].close >= hl2 ? 1 : -1;
        initialized = true;
      } else {
        const pc = bars[i - 1].close;
        finalUpper = basicUpper < finalUpper || pc > finalUpper ? basicUpper : finalUpper;
        finalLower = basicLower > finalLower || pc < finalLower ? basicLower : finalLower;
        if (dir === 1 && bars[i].close < finalLower) dir = -1;
        else if (dir === -1 && bars[i].close > finalUpper) dir = 1;
      }
      out.push({
        time: bars[i].time,
        value: dir === 1 ? finalLower : finalUpper,
        color: dir === 1 ? '#089981' : '#f23645',
      });
    }
    return out;
  }

  function calcRSI(bars, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    if (n <= period) return out;
    let gains = 0;
    let losses = 0;
    for (let i = 1; i <= period; i++) {
      const diff = bars[i].close - bars[i - 1].close;
      if (diff >= 0) gains += diff;
      else losses -= diff;
    }
    let avgG = gains / period;
    let avgL = losses / period;
    out[period] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
    for (let i = period + 1; i < n; i++) {
      const diff = bars[i].close - bars[i - 1].close;
      avgG = (avgG * (period - 1) + (diff > 0 ? diff : 0)) / period;
      avgL = (avgL * (period - 1) + (diff < 0 ? -diff : 0)) / period;
      out[i] = avgL === 0 ? 100 : 100 - 100 / (1 + avgG / avgL);
    }
    return out;
  }

  function calcMACD(bars, fast = 12, slow = 26, sig = 9) {
    const closes = bars.map((b) => b.close);
    const n = closes.length;
    const emaF = calcEMA(closes, fast);
    const emaS = calcEMA(closes, slow);
    const macd = new Array(n).fill(null);
    const valid = [];
    const validIdx = [];
    for (let i = 0; i < n; i++) {
      if (isFin(emaF[i]) && isFin(emaS[i])) {
        macd[i] = emaF[i] - emaS[i];
        valid.push(macd[i]);
        validIdx.push(i);
      }
    }
    const sigSub = calcEMA(valid, sig);
    const signal = new Array(n).fill(null);
    const hist = new Array(n).fill(null);
    for (let j = 0; j < validIdx.length; j++) {
      if (isFin(sigSub[j])) {
        const idx = validIdx[j];
        signal[idx] = sigSub[j];
        hist[idx] = macd[idx] - sigSub[j];
      }
    }
    return { macd, signal, hist };
  }

  function calcStoch(bars, kPeriod = 14, smoothK = 3, dPeriod = 3) {
    const n = bars.length;
    const rawK = new Array(n).fill(null);
    for (let i = kPeriod - 1; i < n; i++) {
      let hi = -Infinity;
      let lo = Infinity;
      for (let j = i - kPeriod + 1; j <= i; j++) {
        if (bars[j].high > hi) hi = bars[j].high;
        if (bars[j].low < lo) lo = bars[j].low;
      }
      rawK[i] = hi === lo ? 50 : ((bars[i].close - lo) / (hi - lo)) * 100;
    }
    const kLine = new Array(n).fill(null);
    for (let i = kPeriod - 1 + smoothK - 1; i < n; i++) {
      let s = 0;
      let ok = true;
      for (let j = i - smoothK + 1; j <= i; j++) {
        if (!isFin(rawK[j])) { ok = false; break; }
        s += rawK[j];
      }
      if (ok) kLine[i] = s / smoothK;
    }
    const dLine = new Array(n).fill(null);
    for (let i = 0; i < n; i++) {
      if (i < dPeriod - 1) continue;
      let s = 0;
      let ok = true;
      for (let j = i - dPeriod + 1; j <= i; j++) {
        if (!isFin(kLine[j])) { ok = false; break; }
        s += kLine[j];
      }
      if (ok) dLine[i] = s / dPeriod;
    }
    return { kLine, dLine };
  }

  function calcOBV(bars) {
    const out = new Array(bars.length).fill(null);
    if (!bars.length) return out;
    let obv = 0;
    out[0] = 0;
    for (let i = 1; i < bars.length; i++) {
      const vol = bars[i].volume || 0;
      if (bars[i].close > bars[i - 1].close) obv += vol;
      else if (bars[i].close < bars[i - 1].close) obv -= vol;
      out[i] = obv;
    }
    return out;
  }

  function calcMFI(bars, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    if (n <= period) return out;
    const tp = bars.map((b) => (b.high + b.low + b.close) / 3);
    const pos = new Array(n).fill(0);
    const neg = new Array(n).fill(0);
    for (let i = 1; i < n; i++) {
      const mf = tp[i] * Math.max(0, bars[i].volume || 0);
      if (tp[i] > tp[i - 1]) pos[i] = mf;
      else if (tp[i] < tp[i - 1]) neg[i] = mf;
    }
    for (let i = period; i < n; i++) {
      let pSum = 0;
      let nSum = 0;
      for (let j = i - period + 1; j <= i; j++) {
        pSum += pos[j];
        nSum += neg[j];
      }
      if (pSum === 0 && nSum === 0) out[i] = 50;
      else if (nSum === 0) out[i] = 100;
      else out[i] = 100 - 100 / (1 + pSum / nSum);
    }
    return out;
  }

  function calcCCI(bars, period = 20) {
    const n = bars.length;
    const out = new Array(n).fill(null);
    const tp = bars.map((b) => (b.high + b.low + b.close) / 3);
    const sma = calcSMA(tp, period);
    for (let i = period - 1; i < n; i++) {
      let mad = 0;
      const mean = sma[i];
      for (let j = i - period + 1; j <= i; j++) mad += Math.abs(tp[j] - mean);
      mad /= period;
      out[i] = mad === 0 ? 0 : (tp[i] - mean) / (0.015 * mad);
    }
    return out;
  }

  function calcADX(bars, period = 14) {
    const n = bars.length;
    const adx = new Array(n).fill(null);
    const plusDI = new Array(n).fill(null);
    const minusDI = new Array(n).fill(null);
    if (n <= period * 2) return { adx, plusDI, minusDI };
    const tr = new Array(n).fill(0);
    const dmP = new Array(n).fill(0);
    const dmM = new Array(n).fill(0);
    for (let i = 1; i < n; i++) {
      const hDiff = bars[i].high - bars[i - 1].high;
      const lDiff = bars[i - 1].low - bars[i].low;
      dmP[i] = hDiff > lDiff && hDiff > 0 ? hDiff : 0;
      dmM[i] = lDiff > hDiff && lDiff > 0 ? lDiff : 0;
      const pc = bars[i - 1].close;
      tr[i] = Math.max(bars[i].high - bars[i].low, Math.abs(bars[i].high - pc), Math.abs(bars[i].low - pc));
    }
    let sTR = 0;
    let sP = 0;
    let sM = 0;
    for (let i = 1; i <= period; i++) {
      sTR += tr[i];
      sP += dmP[i];
      sM += dmM[i];
    }
    const dx = new Array(n).fill(null);
    for (let i = period; i < n; i++) {
      if (i > period) {
        sTR = sTR - sTR / period + tr[i];
        sP = sP - sP / period + dmP[i];
        sM = sM - sM / period + dmM[i];
      }
      const pDI = sTR === 0 ? 0 : (sP / sTR) * 100;
      const mDI = sTR === 0 ? 0 : (sM / sTR) * 100;
      plusDI[i] = pDI;
      minusDI[i] = mDI;
      const denom = pDI + mDI;
      dx[i] = denom === 0 ? 0 : (Math.abs(pDI - mDI) / denom) * 100;
    }
    let dxSum = 0;
    for (let i = period; i < period * 2; i++) dxSum += dx[i] || 0;
    let prevAdx = dxSum / period;
    adx[period * 2 - 1] = prevAdx;
    for (let i = period * 2; i < n; i++) {
      prevAdx = (prevAdx * (period - 1) + (dx[i] || 0)) / period;
      adx[i] = prevAdx;
    }
    return { adx, plusDI, minusDI };
  }

  function makeSvgIcon(kind) {
    const s = svgEl('svg', { width: '16', height: '16', viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.9', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    if (kind === 'crosshair') {
      s.append(svgEl('line', { x1: 12, y1: 3, x2: 12, y2: 21 }), svgEl('line', { x1: 3, y1: 12, x2: 21, y2: 12 }), svgEl('circle', { cx: 12, cy: 12, r: 2 }));
    } else if (kind === 'trendline') {
      s.append(svgEl('line', { x1: 4, y1: 19, x2: 20, y2: 5 }), svgEl('circle', { cx: 5, cy: 18, r: 2 }), svgEl('circle', { cx: 19, cy: 6, r: 2 }));
    } else if (kind === 'hline') {
      s.append(svgEl('line', { x1: 3, y1: 12, x2: 21, y2: 12 }), svgEl('circle', { cx: 12, cy: 12, r: 2 }));
    } else if (kind === 'fib') {
      s.append(svgEl('line', { x1: 4, y1: 6, x2: 20, y2: 6 }), svgEl('line', { x1: 4, y1: 12, x2: 20, y2: 12 }), svgEl('line', { x1: 4, y1: 18, x2: 20, y2: 18 }));
    } else if (kind === 'trash') {
      s.append(svgEl('polyline', { points: '3 6 5 6 21 6' }), svgEl('path', { d: 'M8 6V4h8v2' }), svgEl('path', { d: 'M19 6l-1 14H6L5 6' }));
    } else if (kind === 'expand') {
      s.append(svgEl('polyline', { points: '15 3 21 3 21 9' }), svgEl('polyline', { points: '9 21 3 21 3 15' }), svgEl('line', { x1: 21, y1: 3, x2: 14, y2: 10 }), svgEl('line', { x1: 3, y1: 21, x2: 10, y2: 14 }));
    } else if (kind === 'compress') {
      s.append(svgEl('polyline', { points: '4 14 10 14 10 20' }), svgEl('polyline', { points: '20 10 14 10 14 4' }), svgEl('line', { x1: 14, y1: 10, x2: 21, y2: 3 }), svgEl('line', { x1: 3, y1: 21, x2: 10, y2: 14 }));
    }
    return s;
  }

  function mount(host, opts = {}) {
    const lib = window.LightweightCharts;
    if (!host || !lib) {
      if (host) host.replaceChildren(h('div', 'tvp-empty', 'Không tải được thư viện biểu đồ TradingView Lightweight Charts.'));
      return null;
    }

    const timeframes = Array.isArray(opts.timeframes) && opts.timeframes.length ? opts.timeframes.slice() : DEFAULT_TIMEFRAMES.slice();

    const state = {
      ticker: opts.ticker || 'VNINDEX',
      interval: opts.interval || timeframes[0] || '1d',
      digits: Number.isInteger(opts.digits) ? opts.digits : 2,
      bars: normalizeBars(opts.bars || []),
      chartType: 'candles',
      rangeSessions: opts.rangeSessions ?? (opts.compact ? 63 : 253),
      indicators: Object.assign({ ma20: true, ma50: true }, opts.indicators || {}),
      drawTool: 'crosshair',
      drawings: [],
      pendingPoint: null,
      hoverPoint: null,
      indQuery: '',
      fullscreen: false,
      fsPlaceholder: null,
      livePrice: null,
      lastDayCumVol: null,
      lastDayKey: null,
    };

    const shell = h('div', `tvp-shell${opts.compact ? ' is-compact' : ''}`);
    const topbar = h('div', 'tvp-topbar');
    const symBadge = h('div', 'tvp-symbol-badge');
    const symName = h('strong', '', state.ticker);
    const liveDot = h('span', 'tvp-live-dot');
    const symPrice = h('span', 'tvp-live-price', '—');
    symBadge.append(symName, liveDot, symPrice);

    const tfGroup = h('div', 'tvp-group');
    const tfButtons = new Map();
    for (const tf of timeframes) {
      const btn = h('button', `tvp-btn${tf === state.interval ? ' is-active' : ''}`, TF_LABELS[tf] || tf);
      btn.type = 'button';
      btn.dataset.tf = tf;
      btn.addEventListener('click', () => {
        if (state.interval === tf) return;
        state.interval = tf;
        updateTfButtons();
        if (typeof opts.onIntervalChange === 'function') opts.onIntervalChange(tf, api);
      });
      tfGroup.append(btn);
      tfButtons.set(tf, btn);
    }

    const typeGroup = h('div', 'tvp-group');
    const btnCandle = h('button', 'tvp-btn is-active', 'Nến');
    btnCandle.type = 'button';
    const btnArea = h('button', 'tvp-btn', 'Đường');
    btnArea.type = 'button';
    typeGroup.append(btnCandle, btnArea);

    const indWrap = h('div', 'tvp-ind-wrap');
    const indBtn = h('button', 'tvp-btn', '');
    indBtn.type = 'button';
    const indMenu = h('div', 'tvp-ind-menu');
    indMenu.hidden = true;

    const indHead = h('div', 'tvp-ind-head');
    const indTitle = h('span', '', 'Chỉ báo kỹ thuật (23)');
    const indClear = h('button', 'tvp-ind-clear', 'Tắt tất cả');
    indClear.type = 'button';
    indHead.append(indTitle, indClear);

    const indSearch = h('input', 'tvp-ind-search');
    indSearch.type = 'search';
    indSearch.placeholder = 'Tìm chỉ báo (VD: RSI, SuperTrend, EMA…)';
    indSearch.setAttribute('aria-label', 'Tìm chỉ báo kỹ thuật');

    const indList = h('div', 'tvp-ind-list');
    indMenu.append(indHead, indSearch, indList);
    indWrap.append(indBtn, indMenu);

    const topRight = h('div', 'tvp-topbar-right');
    const fitBtn = h('button', 'tvp-btn', 'Khớp khung');
    fitBtn.type = 'button';
    const fsBtn = h('button', 'tvp-btn', 'Toàn màn hình');
    fsBtn.type = 'button';
    topRight.append(fitBtn, fsBtn);

    topbar.append(symBadge, tfGroup, typeGroup, indWrap, topRight);

    const body = h('div', 'tvp-body');
    const leftRail = h('div', 'tvp-left-rail');
    const railDefs = [
      { tool: 'crosshair', icon: 'crosshair', title: 'Con trỏ & crosshair' },
      { tool: 'trendline', icon: 'trendline', title: 'Vẽ đường xu hướng (2 điểm)' },
      { tool: 'hline', icon: 'hline', title: 'Đặt đường giá ngang (1 điểm)' },
      { tool: 'fib', icon: 'fib', title: 'Fibonacci thoái lui (2 điểm)' },
    ];
    const railButtons = new Map();
    for (const def of railDefs) {
      const b = h('button', `tvp-tool-btn${def.tool === 'crosshair' ? ' is-active' : ''}`);
      b.type = 'button';
      b.title = def.title;
      b.setAttribute('aria-label', def.title);
      b.append(makeSvgIcon(def.icon));
      b.addEventListener('click', () => selectDrawTool(def.tool));
      leftRail.append(b);
      railButtons.set(def.tool, b);
    }
    const railSep = h('div', 'tvp-tool-sep');
    const clearDrawBtn = h('button', 'tvp-tool-btn');
    clearDrawBtn.type = 'button';
    clearDrawBtn.title = 'Xóa toàn bộ đường vẽ';
    clearDrawBtn.setAttribute('aria-label', 'Xóa đường vẽ');
    clearDrawBtn.append(makeSvgIcon('trash'));
    leftRail.append(railSep, clearDrawBtn);

    const stage = h('div', 'tvp-stage');
    const mainWrap = h('div', 'tvp-main-wrap');
    const plotEl = h('div', 'tvp-plot');
    const drawSvg = svgEl('svg', { class: 'tvp-draw-svg' });
    const hud = h('div', 'tvp-hud');
    const drawStatus = h('div', 'tvp-draw-status');
    drawStatus.hidden = true;
    mainWrap.append(plotEl, drawSvg, hud, drawStatus);

    const subpanesHost = h('div', 'tvp-subpanes');
    subpanesHost.hidden = true;

    stage.append(mainWrap, subpanesHost);
    body.append(leftRail, stage);
    shell.append(topbar, body);
    host.replaceChildren(shell);

    let mainChart = null;
    let mainSeries = null;
    let volSeries = null;
    const overlaySeries = [];
    const activeSubpanes = new Map();
    let priceLine = null;
    let syncingRange = false;
    let destroyed = false;

    function updateIndButtonLabel() {
      const count = INDICATOR_DEFS.reduce((acc, d) => acc + (state.indicators[d.key] ? 1 : 0), 0);
      indBtn.textContent = count > 0 ? `fx Chỉ báo (${count})` : 'fx Chỉ báo';
      indBtn.classList.toggle('is-active', count > 0);
    }

    function renderIndicatorMenu() {
      const q = state.indQuery.trim().toLowerCase();
      const frag = document.createDocumentFragment();
      let matchedAny = false;
      for (const group of GROUP_ORDER) {
        const items = INDICATOR_DEFS.filter((d) => d.group === group && (!q || d.label.toLowerCase().includes(q) || d.key.includes(q)));
        if (!items.length) continue;
        matchedAny = true;
        frag.append(h('div', 'tvp-ind-group', group));
        for (const def of items) {
          const item = h('label', 'tvp-ind-item');
          const left = h('span', 'tvp-ind-item-meta');
          const swatch = h('span', 'tvp-ind-swatch');
          swatch.style.background = def.color;
          const labelSpan = h('span', '', def.label);
          left.append(swatch, labelSpan);
          if (def.pane !== 'main') left.append(h('span', 'tvp-ind-tag', 'Pane'));
          const cb = document.createElement('input');
          cb.type = 'checkbox';
          cb.checked = !!state.indicators[def.key];
          cb.dataset.indKey = def.key;
          cb.addEventListener('change', () => {
            state.indicators[def.key] = cb.checked;
            updateIndButtonLabel();
            rebuildIndicators();
            syncAllSubpaneRanges();
            requestAnimationFrame(resizeAllCharts);
          });
          item.append(left, cb);
          frag.append(item);
        }
      }
      if (!matchedAny) frag.append(h('div', 'tvp-ind-empty', 'Không tìm thấy chỉ báo phù hợp.'));
      indList.replaceChildren(frag);
    }

    indSearch.addEventListener('input', () => {
      state.indQuery = indSearch.value;
      renderIndicatorMenu();
    });

    indClear.addEventListener('click', (e) => {
      e.stopPropagation();
      for (const def of INDICATOR_DEFS) state.indicators[def.key] = false;
      updateIndButtonLabel();
      renderIndicatorMenu();
      rebuildIndicators();
      requestAnimationFrame(resizeAllCharts);
    });

    updateIndButtonLabel();
    renderIndicatorMenu();

    function syncAllSubpaneRanges() {
      if (!mainChart || syncingRange) return;
      const lr = mainChart.timeScale().getVisibleLogicalRange();
      if (!lr) return;
      syncingRange = true;
      try {
        for (const sp of activeSubpanes.values()) sp.chart.timeScale().setVisibleLogicalRange(lr);
      } finally {
        syncingRange = false;
      }
    }

    function createCharts() {
      const c = getChartColors();
      const width = Math.max(plotEl.clientWidth || host.clientWidth || 640, 240);
      const height = Math.max(mainWrap.clientHeight || 340, 260);
      mainChart = lib.createChart(plotEl, {
        width,
        height,
        layout: { background: { type: lib.ColorType.Solid, color: c.bg }, textColor: c.text, fontSize: 11 },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        crosshair: {
          mode: lib.CrosshairMode.Normal,
          vertLine: { color: c.crosshair, labelBackgroundColor: '#2962ff' },
          horzLine: { color: c.crosshair, labelBackgroundColor: '#2962ff' },
        },
        rightPriceScale: { borderColor: c.border, scaleMargins: { top: 0.08, bottom: 0.22 } },
        timeScale: { borderColor: c.border, timeVisible: false, secondsVisible: false, rightOffset: 4, barSpacing: opts.compact ? 8 : 9 },
        localization: { priceFormatter: (v) => fmtPrice(v, state.digits) },
      });

      mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
        if (!syncingRange && range) {
          syncingRange = true;
          try {
            for (const sp of activeSubpanes.values()) sp.chart.timeScale().setVisibleLogicalRange(range);
          } finally {
            syncingRange = false;
          }
        }
        renderDrawings();
      });

      mainChart.subscribeCrosshairMove((param) => {
        if (!param || !param.time) {
          updateHud(state.bars.at(-1));
          return;
        }
        const bar = state.bars.find((b) => b.time === param.time) || state.bars.at(-1);
        updateHud(bar);
      });
    }

    function applyTheme() {
      const c = getChartColors();
      const optsObj = {
        layout: { background: { type: lib.ColorType.Solid, color: c.bg }, textColor: c.text },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        rightPriceScale: { borderColor: c.border },
        timeScale: { borderColor: c.border },
      };
      if (mainChart) mainChart.applyOptions(optsObj);
      for (const sp of activeSubpanes.values()) sp.chart.applyOptions(optsObj);
      renderDrawings();
    }

    function updateTfButtons() {
      for (const [tf, b] of tfButtons.entries()) b.classList.toggle('is-active', tf === state.interval);
    }

    function updateHud(bar) {
      if (!bar) {
        hud.replaceChildren(h('b', '', state.ticker), h('span', '', 'Đang nạp nến…'));
        return;
      }
      const prevIdx = Math.max(0, state.bars.indexOf(bar) - 1);
      const prev = state.bars[prevIdx];
      const chg = prev && prev.close > 0 ? (bar.close - prev.close) / prev.close : null;
      const cls = bar.close >= bar.open ? 'is-up' : 'is-down';
      const frag = document.createDocumentFragment();
      frag.append(h('b', '', `${state.ticker} · ${TF_LABELS[state.interval] || state.interval}`));
      frag.append(h('span', '', fmtBarTime(bar.time, state.interval)));
      const spanO = h('span', cls); spanO.append('O ', h('i', '', fmtPrice(bar.open, state.digits)));
      const spanH = h('span', cls); spanH.append('H ', h('i', '', fmtPrice(bar.high, state.digits)));
      const spanL = h('span', cls); spanL.append('L ', h('i', '', fmtPrice(bar.low, state.digits)));
      const spanC = h('span', cls); spanC.append('C ', h('i', '', fmtPrice(bar.close, state.digits) + (chg == null ? '' : ` (${chg >= 0 ? '+' : ''}${(chg * 100).toFixed(2)}%)`)));
      const spanV = h('span'); spanV.append('KL ', h('i', '', fmtVol(bar.volume)));
      frag.append(spanO, spanH, spanL, spanC, spanV);
      hud.replaceChildren(frag);
    }

    function clearMainPriceSeries() {
      if (mainChart && mainSeries) { mainChart.removeSeries(mainSeries); mainSeries = null; priceLine = null; }
      if (mainChart && volSeries) { mainChart.removeSeries(volSeries); volSeries = null; }
    }

    function rebuildMainSeries() {
      if (!mainChart) return;
      clearMainPriceSeries();
      const c = getChartColors();
      const bars = state.bars;
      if (!bars.length) { updateHud(null); return; }

      if (state.chartType === 'area') {
        mainSeries = mainChart.addSeries(lib.AreaSeries, {
          lineColor: '#2962ff', topColor: c.areaTop, bottomColor: c.areaBottom, lineWidth: 2,
          priceLineVisible: false, lastValueVisible: true,
        });
        mainSeries.setData(bars.map((b) => ({ time: b.time, value: b.close })));
      } else {
        mainSeries = mainChart.addSeries(lib.CandlestickSeries, {
          upColor: c.up, downColor: c.down, borderUpColor: c.up, borderDownColor: c.down, wickUpColor: c.up, wickDownColor: c.down,
          priceLineVisible: false, lastValueVisible: true,
        });
        mainSeries.setData(bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close })));
      }

      volSeries = mainChart.addSeries(lib.HistogramSeries, {
        priceFormat: { type: 'volume' }, priceScaleId: 'vol', lastValueVisible: false, priceLineVisible: false,
      });
      mainChart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.80, bottom: 0 } });
      volSeries.setData(bars.map((b) => ({ time: b.time, value: b.volume || 0, color: b.close >= b.open ? c.volUp : c.volDown })));

      const last = bars.at(-1);
      if (last) {
        priceLine = mainSeries.createPriceLine({
          price: last.close,
          color: last.close >= last.open ? c.up : c.down,
          lineWidth: 1,
          lineStyle: lib.LineStyle?.Dashed ?? 2,
          axisLabelVisible: true,
        });
        symPrice.textContent = fmtPrice(last.close, state.digits);
        symPrice.style.color = last.close >= last.open ? c.up : c.down;
      }
      updateHud(last);
    }

    function destroyAllSubpanes() {
      for (const sp of activeSubpanes.values()) {
        try { sp.chart.remove(); } catch {}
      }
      activeSubpanes.clear();
      subpanesHost.replaceChildren();
      subpanesHost.hidden = true;
    }

    function createSubpane(key, title, formatter) {
      const c = getChartColors();
      const wrap = h('div', 'tvp-subpane');
      wrap.dataset.subpane = key;
      const labelEl = h('div', 'tvp-subpane-label', title);
      const plot = h('div', 'tvp-plot');
      wrap.append(labelEl, plot);
      subpanesHost.append(wrap);
      subpanesHost.hidden = false;

      const width = Math.max(plotEl.clientWidth || host.clientWidth || 640, 240);
      const chartHeight = state.fullscreen
        ? Math.max(78, wrap.clientHeight || 92)
        : (opts.compact ? 92 : 104);

      const chart = lib.createChart(plot, {
        width,
        height: chartHeight,
        layout: { background: { type: lib.ColorType.Solid, color: c.bg }, textColor: c.text, fontSize: 10 },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        rightPriceScale: { borderColor: c.border, scaleMargins: { top: 0.14, bottom: 0.12 } },
        timeScale: { borderColor: c.border, visible: false, rightOffset: 4, barSpacing: opts.compact ? 8 : 9 },
        crosshair: { mode: lib.CrosshairMode.Normal },
        localization: { priceFormatter: formatter || ((v) => (isFin(v) ? v.toFixed(2) : '—')) },
      });

      chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
        if (syncingRange || !range) return;
        syncingRange = true;
        try {
          if (mainChart) mainChart.timeScale().setVisibleLogicalRange(range);
          for (const [k, other] of activeSubpanes.entries()) {
            if (k !== key) other.chart.timeScale().setVisibleLogicalRange(range);
          }
        } finally {
          syncingRange = false;
        }
      });

      const entry = { wrap, plot, chart };
      activeSubpanes.set(key, entry);
      return entry;
    }

    function addRefLine(series, price, color) {
      series.createPriceLine({
        price,
        color,
        lineWidth: 1,
        lineStyle: lib.LineStyle?.Dotted ?? 1,
        axisLabelVisible: false,
      });
    }

    function addLineOverlay(bars, values, color, lineWidth = 1.6, lineStyle = 0, useWhitespace = false) {
      const s = mainChart.addSeries(lib.LineSeries, {
        color,
        lineWidth,
        lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      s.setData(useWhitespace ? wrapWs(bars, values) : wrapFiltered(bars, values));
      overlaySeries.push(s);
      return s;
    }

    function rebuildIndicators() {
      if (!mainChart) return;
      for (const s of overlaySeries) mainChart.removeSeries(s);
      overlaySeries.length = 0;
      destroyAllSubpanes();

      const bars = state.bars;
      if (!bars.length) return;
      const closes = bars.map((b) => b.close);
      const ind = state.indicators;

      // 1-5: SMA 10, 20, 50, 100, 200
      for (const [key, period, color] of [
        ['ma10', 10, '#38bdf8'],
        ['ma20', 20, '#2962ff'],
        ['ma50', 50, '#f59e0b'],
        ['ma100', 100, '#ec4899'],
        ['ma200', 200, '#a855f7'],
      ]) {
        if (ind[key]) addLineOverlay(bars, calcSMA(closes, period), color, 1.6);
      }

      // 6-8: EMA 12, 20, 50
      for (const [key, period, color] of [
        ['ema12', 12, '#06b6d4'],
        ['ema20', 20, '#14b8a6'],
        ['ema50', 50, '#fb923c'],
      ]) {
        if (ind[key]) addLineOverlay(bars, calcEMA(closes, period), color, 1.6);
      }

      // 9: VWAP (20)
      if (ind.vwap) {
        addLineOverlay(bars, calcRollingVWAP(bars, 20), '#eab308', 1.8);
      }

      // 10: Ichimoku (9, 26, 52)
      if (ind.ichimoku) {
        const ichi = calcIchimoku(bars);
        addLineOverlay(bars, ichi.tenkan, '#0ea5e9', 1.3);
        addLineOverlay(bars, ichi.kijun, '#e11d48', 1.3);
        addLineOverlay(bars, ichi.spanA, 'rgba(16, 185, 129, 0.85)', 1.2, lib.LineStyle?.Dashed ?? 2);
        addLineOverlay(bars, ichi.spanB, 'rgba(244, 63, 94, 0.85)', 1.2, lib.LineStyle?.Dashed ?? 2);
      }

      // 11: Parabolic SAR
      if (ind.psar) {
        addLineOverlay(bars, calcPSAR(bars), '#f43f5e', 2, lib.LineStyle?.Dotted ?? 1);
      }

      // 12: SuperTrend (10, 3)
      if (ind.supertrend) {
        const stData = calcSuperTrend(bars, 10, 3);
        const s = mainChart.addSeries(lib.LineSeries, {
          color: '#10b981',
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        });
        s.setData(stData);
        overlaySeries.push(s);
      }

      // 13: Bollinger Bands (20, 2)
      if (ind.bb) {
        const bb = calcBB(bars, 20, 2);
        addLineOverlay(bars, bb.upper, 'rgba(99, 102, 241, 0.78)', 1.2);
        addLineOverlay(bars, bb.mid, 'rgba(99, 102, 241, 0.45)', 1.1, lib.LineStyle?.Dashed ?? 2);
        addLineOverlay(bars, bb.lower, 'rgba(99, 102, 241, 0.78)', 1.2);
      }

      // 14: Keltner Channel (20, 1.5)
      if (ind.kc) {
        const kc = calcKC(bars, 20, 1.5);
        addLineOverlay(bars, kc.upper, 'rgba(139, 92, 246, 0.78)', 1.2);
        addLineOverlay(bars, kc.mid, 'rgba(139, 92, 246, 0.45)', 1.1, lib.LineStyle?.Dashed ?? 2);
        addLineOverlay(bars, kc.lower, 'rgba(139, 92, 246, 0.78)', 1.2);
      }

      // 15: Donchian Channel (20)
      if (ind.dc) {
        const dc = calcDonchian(bars, 20);
        addLineOverlay(bars, dc.upper, 'rgba(2, 132, 199, 0.80)', 1.2);
        addLineOverlay(bars, dc.mid, 'rgba(2, 132, 199, 0.42)', 1.1, lib.LineStyle?.Dashed ?? 2);
        addLineOverlay(bars, dc.lower, 'rgba(2, 132, 199, 0.80)', 1.2);
      }

      // 16-23: Dynamic Oscillator & Flow Sub-panes (1:1 whitespace padded!)
      for (const key of SUBPANE_KEYS) {
        if (!ind[key]) continue;
        if (key === 'rsi') {
          const sp = createSubpane('rsi', 'RSI (14)');
          const s = sp.chart.addSeries(lib.LineSeries, { color: '#8b5cf6', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          s.setData(wrapWs(bars, calcRSI(bars, 14)));
          addRefLine(s, 70, 'rgba(242, 54, 69, 0.45)');
          addRefLine(s, 30, 'rgba(8, 153, 129, 0.45)');
        } else if (key === 'macd') {
          const sp = createSubpane('macd', 'MACD (12, 26, 9)');
          const m = calcMACD(bars);
          const histS = sp.chart.addSeries(lib.HistogramSeries, { priceLineVisible: false, lastValueVisible: false });
          histS.setData(bars.map((b, i) => (isFin(m.hist[i])
            ? { time: b.time, value: m.hist[i], color: m.hist[i] >= 0 ? 'rgba(8, 153, 129, 0.65)' : 'rgba(242, 54, 69, 0.65)' }
            : { time: b.time })));
          const macdS = sp.chart.addSeries(lib.LineSeries, { color: '#2962ff', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
          macdS.setData(wrapWs(bars, m.macd));
          const sigS = sp.chart.addSeries(lib.LineSeries, { color: '#f59e0b', lineWidth: 1.3, priceLineVisible: false, lastValueVisible: false });
          sigS.setData(wrapWs(bars, m.signal));
        } else if (key === 'stoch') {
          const sp = createSubpane('stoch', 'Stochastic (14, 3, 3)');
          const st = calcStoch(bars, 14, 3, 3);
          const kS = sp.chart.addSeries(lib.LineSeries, { color: '#0ea5e9', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true });
          kS.setData(wrapWs(bars, st.kLine));
          const dS = sp.chart.addSeries(lib.LineSeries, { color: '#f59e0b', lineWidth: 1.3, priceLineVisible: false, lastValueVisible: false });
          dS.setData(wrapWs(bars, st.dLine));
          addRefLine(kS, 80, 'rgba(242, 54, 69, 0.42)');
          addRefLine(kS, 20, 'rgba(8, 153, 129, 0.42)');
        } else if (key === 'atr') {
          const sp = createSubpane('atr', 'ATR (14)', (v) => fmtPrice(v, state.digits));
          const s = sp.chart.addSeries(lib.LineSeries, { color: '#f97316', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          s.setData(wrapWs(bars, calcWilderATR(bars, 14)));
        } else if (key === 'obv') {
          const sp = createSubpane('obv', 'OBV', (v) => fmtVol(Math.abs(v)) === '—' ? '0' : `${v < 0 ? '-' : ''}${fmtVol(Math.abs(v))}`);
          const s = sp.chart.addSeries(lib.LineSeries, { color: '#14b8a6', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          s.setData(wrapWs(bars, calcOBV(bars)));
        } else if (key === 'mfi') {
          const sp = createSubpane('mfi', 'MFI (14)');
          const s = sp.chart.addSeries(lib.LineSeries, { color: '#ec4899', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          s.setData(wrapWs(bars, calcMFI(bars, 14)));
          addRefLine(s, 80, 'rgba(242, 54, 69, 0.42)');
          addRefLine(s, 20, 'rgba(8, 153, 129, 0.42)');
        } else if (key === 'cci') {
          const sp = createSubpane('cci', 'CCI (20)');
          const s = sp.chart.addSeries(lib.LineSeries, { color: '#eab308', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          s.setData(wrapWs(bars, calcCCI(bars, 20)));
          addRefLine(s, 100, 'rgba(242, 54, 69, 0.42)');
          addRefLine(s, -100, 'rgba(8, 153, 129, 0.42)');
        } else if (key === 'adx') {
          const sp = createSubpane('adx', 'ADX (14) · +DI / -DI');
          const a = calcADX(bars, 14);
          const adxS = sp.chart.addSeries(lib.LineSeries, { color: '#10b981', lineWidth: 1.6, priceLineVisible: false, lastValueVisible: true });
          adxS.setData(wrapWs(bars, a.adx));
          const pS = sp.chart.addSeries(lib.LineSeries, { color: '#2962ff', lineWidth: 1.2, priceLineVisible: false, lastValueVisible: false });
          pS.setData(wrapWs(bars, a.plusDI));
          const mS = sp.chart.addSeries(lib.LineSeries, { color: '#f23645', lineWidth: 1.2, priceLineVisible: false, lastValueVisible: false });
          mS.setData(wrapWs(bars, a.minusDI));
          addRefLine(adxS, 25, 'rgba(148, 163, 184, 0.45)');
        }
      }
      syncAllSubpaneRanges();
    }

    function applyRange() {
      if (!mainChart || !state.bars.length) return;
      const total = state.bars.length;
      if (!state.rangeSessions || state.rangeSessions === 'all' || state.rangeSessions >= total) {
        mainChart.timeScale().fitContent();
      } else {
        const from = Math.max(0, total - state.rangeSessions);
        mainChart.timeScale().setVisibleLogicalRange({ from, to: total + 2 });
      }
      syncAllSubpaneRanges();
    }

    function selectDrawTool(tool) {
      state.drawTool = tool;
      state.pendingPoint = null;
      state.hoverPoint = null;
      for (const [k, b] of railButtons.entries()) b.classList.toggle('is-active', k === tool);
      drawSvg.classList.toggle('is-drawing', tool !== 'crosshair');
      const labels = {
        trendline: 'Chọn 2 điểm trên biểu đồ để vẽ đường xu hướng',
        hline: 'Chọn 1 mức giá trên biểu đồ để đặt đường ngang',
        fib: 'Chọn đỉnh và đáy (2 điểm) để vẽ Fibonacci',
      };
      if (labels[tool]) {
        drawStatus.textContent = labels[tool];
        drawStatus.hidden = false;
      } else {
        drawStatus.hidden = true;
      }
      renderDrawings();
    }

    function eventToPoint(ev) {
      if (!mainChart || !mainSeries) return null;
      const rect = drawSvg.getBoundingClientRect();
      const x = ev.clientX - rect.left;
      const y = ev.clientY - rect.top;
      const price = mainSeries.coordinateToPrice(y);
      let time = mainChart.timeScale().coordinateToTime(x);
      if (time == null && state.bars.length) {
        const lr = mainChart.timeScale().getVisibleLogicalRange();
        if (lr) {
          const idx = Math.max(0, Math.min(state.bars.length - 1, Math.round(lr.from + (x / Math.max(rect.width, 1)) * (lr.to - lr.from))));
          time = state.bars[idx]?.time;
        }
      }
      if (time == null || !isFin(price)) return null;
      return { time, price };
    }

    function pointToXY(pt) {
      if (!mainChart || !mainSeries || !pt) return null;
      const y = mainSeries.priceToCoordinate(pt.price);
      const x = mainChart.timeScale().timeToCoordinate(pt.time);
      if (!isFin(x) || !isFin(y)) return null;
      return { x, y };
    }

    function renderDrawings() {
      const frag = document.createDocumentFragment();
      const w = drawSvg.clientWidth || mainWrap.clientWidth || 640;
      const all = state.pendingPoint && state.hoverPoint
        ? [...state.drawings, { type: state.drawTool, a: state.pendingPoint, b: state.hoverPoint, preview: true }]
        : state.drawings;

      for (const d of all) {
        if (d.type === 'hline' && mainSeries) {
          const y = mainSeries.priceToCoordinate(d.price);
          if (!isFin(y)) continue;
          frag.append(svgEl('line', { x1: 0, y1: y, x2: w, y2: y, stroke: '#f59e0b', 'stroke-width': 1.5, 'stroke-dasharray': '5 4' }));
          const t = svgEl('text', { x: 8, y: Math.max(12, y - 4), fill: '#f59e0b', 'font-size': 10, 'font-weight': 700 });
          t.textContent = fmtPrice(d.price, state.digits);
          frag.append(t);
        } else if (d.type === 'trendline') {
          const p1 = pointToXY(d.a);
          const p2 = pointToXY(d.b);
          if (!p1 || !p2) continue;
          frag.append(svgEl('line', { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: '#2962ff', 'stroke-width': 2, 'stroke-dasharray': d.preview ? '4 4' : '' }));
          frag.append(svgEl('circle', { cx: p1.x, cy: p1.y, r: 3.5, fill: '#2962ff' }));
          frag.append(svgEl('circle', { cx: p2.x, cy: p2.y, r: 3.5, fill: '#2962ff' }));
        } else if (d.type === 'fib' && mainSeries) {
          const p1 = pointToXY(d.a);
          const p2 = pointToXY(d.b);
          if (!p1 || !p2) continue;
          const left = Math.min(p1.x, p2.x);
          const right = Math.max(p1.x, p2.x, left + 120);
          const diff = d.a.price - d.b.price;
          for (const lvl of [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1]) {
            const p = d.b.price + diff * lvl;
            const y = mainSeries.priceToCoordinate(p);
            if (!isFin(y)) continue;
            const col = lvl === 0.5 || lvl === 0.618 ? '#f59e0b' : '#089981';
            frag.append(svgEl('line', { x1: left, y1: y, x2: right, y2: y, stroke: col, 'stroke-width': 1.2, 'stroke-opacity': 0.85 }));
            const t = svgEl('text', { x: right - 2, y: y - 3, fill: col, 'font-size': 10, 'font-weight': 700, 'text-anchor': 'end' });
            t.textContent = `${(lvl * 100).toFixed(1)}% · ${fmtPrice(p, state.digits)}`;
            frag.append(t);
          }
        }
      }
      drawSvg.replaceChildren(frag);
    }

    drawSvg.addEventListener('pointerdown', (ev) => {
      if (state.drawTool === 'crosshair') return;
      const pt = eventToPoint(ev);
      if (!pt) return;
      if (state.drawTool === 'hline') {
        state.drawings.push({ type: 'hline', price: pt.price });
        selectDrawTool('crosshair');
        return;
      }
      if (!state.pendingPoint) {
        state.pendingPoint = pt;
        state.hoverPoint = pt;
        drawStatus.textContent = 'Chọn điểm thứ 2 để hoàn tất';
      } else {
        state.drawings.push({ type: state.drawTool, a: state.pendingPoint, b: pt });
        selectDrawTool('crosshair');
      }
      renderDrawings();
    });

    drawSvg.addEventListener('pointermove', (ev) => {
      if (!state.pendingPoint) return;
      state.hoverPoint = eventToPoint(ev);
      renderDrawings();
    });

    clearDrawBtn.addEventListener('click', () => {
      state.drawings = [];
      state.pendingPoint = null;
      renderDrawings();
    });

    btnCandle.addEventListener('click', () => {
      if (state.chartType === 'candles') return;
      state.chartType = 'candles';
      btnCandle.classList.add('is-active');
      btnArea.classList.remove('is-active');
      rebuildMainSeries();
      rebuildIndicators();
      applyRange();
    });

    btnArea.addEventListener('click', () => {
      if (state.chartType === 'area') return;
      state.chartType = 'area';
      btnArea.classList.add('is-active');
      btnCandle.classList.remove('is-active');
      rebuildMainSeries();
      rebuildIndicators();
      applyRange();
    });

    indBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      indMenu.hidden = !indMenu.hidden;
      if (!indMenu.hidden) requestAnimationFrame(() => indSearch.focus());
    });

    indMenu.addEventListener('click', (e) => e.stopPropagation());
    const onDocClick = () => { indMenu.hidden = true; };
    document.addEventListener('click', onDocClick);

    fitBtn.addEventListener('click', () => {
      if (mainChart) mainChart.timeScale().fitContent();
      syncAllSubpaneRanges();
    });

    function toggleFullscreen() {
      const next = !state.fullscreen;
      if (next) {
        if (!state.fsPlaceholder) state.fsPlaceholder = document.createComment('tvp-fs-anchor');
        if (shell.parentNode && shell.parentNode !== document.body) {
          shell.parentNode.insertBefore(state.fsPlaceholder, shell);
        }
        document.body.appendChild(shell);
        shell.classList.add('is-fullscreen');
        document.body.classList.add('tvp-fs-lock');
      } else {
        shell.classList.remove('is-fullscreen');
        document.body.classList.remove('tvp-fs-lock');
        if (state.fsPlaceholder && state.fsPlaceholder.parentNode) {
          state.fsPlaceholder.parentNode.insertBefore(shell, state.fsPlaceholder);
          state.fsPlaceholder.parentNode.removeChild(state.fsPlaceholder);
          state.fsPlaceholder = null;
        }
      }
      state.fullscreen = next;
      fsBtn.textContent = next ? 'Thu nhỏ' : 'Toàn màn hình';
      fsBtn.classList.toggle('is-active', next);
      requestAnimationFrame(resizeAllCharts);
    }

    fsBtn.addEventListener('click', toggleFullscreen);

    const onKeyDown = (e) => {
      if (e.key === 'Escape' && state.fullscreen) toggleFullscreen();
    };
    document.addEventListener('keydown', onKeyDown);

    function resizeAllCharts() {
      if (destroyed || !mainChart) return;
      const w = Math.max(plotEl.clientWidth || stage.clientWidth || 280, 220);
      const mh = Math.max(mainWrap.clientHeight || 300, 220);
      mainChart.resize(w, mh);
      for (const sp of activeSubpanes.values()) {
        const sh = Math.max(sp.wrap.clientHeight || (opts.compact ? 92 : 104), 72);
        sp.chart.resize(w, sh);
      }
      syncAllSubpaneRanges();
      renderDrawings();
    }

    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => resizeAllCharts()) : null;
    if (ro) ro.observe(shell);

    const themeObs = new MutationObserver(() => applyTheme());
    themeObs.observe(document.body, { attributes: true, attributeFilter: ['class'] });

    createCharts();
    rebuildMainSeries();
    rebuildIndicators();
    applyRange();

    const api = {
      setData(rawBars, meta = {}) {
        if (meta.ticker && meta.ticker !== state.ticker) {
          state.ticker = meta.ticker;
          state.drawings = [];
          state.pendingPoint = null;
          state.lastDayCumVol = null;
          state.lastDayKey = null;
          symName.textContent = state.ticker;
        }
        if (meta.interval) { state.interval = meta.interval; updateTfButtons(); }
        if (Number.isInteger(meta.digits)) state.digits = meta.digits;
        if (meta.rangeSessions !== undefined) state.rangeSessions = meta.rangeSessions;
        state.bars = normalizeBars(rawBars);
        if (mainChart) mainChart.applyOptions({ localization: { priceFormatter: (v) => fmtPrice(v, state.digits) } });
        rebuildMainSeries();
        rebuildIndicators();
        applyRange();
        renderDrawings();
        requestAnimationFrame(resizeAllCharts);
      },
      updateLiveTick(price, cumVol, asOf) {
        const px = toNum(price);
        if (!isFin(px) || px <= 0 || !mainSeries || !state.bars.length) return;
        state.livePrice = px;
        const barKey = barKeyForInterval(asOf, state.interval);
        const dayKey = extractVnDay(asOf);
        const c = getChartColors();
        const cv = toNum(cumVol);
        let volDelta = 0;
        if (isFin(cv) && cv >= 0) {
          if (state.lastDayKey === dayKey && isFin(state.lastDayCumVol)) {
            volDelta = Math.max(0, cv - state.lastDayCumVol);
          }
          state.lastDayKey = dayKey;
          state.lastDayCumVol = cv;
        }

        const last = state.bars.at(-1);
        let targetBar = last;
        if (last.time === barKey) {
          last.high = Math.max(last.high, px);
          last.low = Math.min(last.low, px);
          last.close = px;
          if (state.interval === '1d' && isFin(cv) && cv > 0) {
            last.volume = Math.max(last.volume || 0, cv);
          } else if (volDelta > 0) {
            last.volume = (last.volume || 0) + volDelta;
          }
          if (state.chartType === 'area') mainSeries.update({ time: last.time, value: px });
          else mainSeries.update({ time: last.time, open: last.open, high: last.high, low: last.low, close: px });
          if (volSeries) volSeries.update({ time: last.time, value: last.volume || 0, color: last.close >= last.open ? c.volUp : c.volDown });
        } else if (barKey > last.time) {
          targetBar = {
            time: barKey,
            open: px,
            high: px,
            low: px,
            close: px,
            volume: state.interval === '1d' && isFin(cv) && cv > 0 ? cv : volDelta,
          };
          state.bars.push(targetBar);
          if (state.chartType === 'area') mainSeries.update({ time: targetBar.time, value: px });
          else mainSeries.update({ time: targetBar.time, open: targetBar.open, high: targetBar.high, low: targetBar.low, close: px });
          if (volSeries) volSeries.update({ time: targetBar.time, value: targetBar.volume || 0, color: c.volUp });
          rebuildIndicators();
        }
        if (priceLine) {
          priceLine.applyOptions({ price: px, color: targetBar.close >= targetBar.open ? c.up : c.down });
        }
        symPrice.textContent = fmtPrice(px, state.digits);
        symPrice.style.color = targetBar.close >= targetBar.open ? c.up : c.down;
        updateHud(targetBar);
      },
      updateQuote(q) {
        if (!q || typeof q !== 'object') return;
        const px = toNum(q.price ?? q.close ?? q.last);
        if (!isFin(px) || px <= 0) return;
        api.updateLiveTick(px, q.volume, q.price_as_of || q.as_of);
      },
      updateSessionCandle(candle) {
        if (!candle || typeof candle !== 'object') return;
        const close = toNum(candle.close);
        if (!isFin(close) || close <= 0) return;
        api.updateLiveTick(close, candle.volume, candle.date || candle.time);
      },
      setRange(sessions) {
        state.rangeSessions = sessions;
        applyRange();
      },
      setRangeSessions(sessions) {
        state.rangeSessions = sessions;
        applyRange();
      },
      toggleFullscreen,
      getInterval() { return state.interval; },
      getIndicatorDefs() { return INDICATOR_DEFS.slice(); },
      getActiveIndicators() { return INDICATOR_DEFS.filter((d) => !!state.indicators[d.key]).map((d) => d.key); },
      destroy() {
        destroyed = true;
        if (state.fullscreen) toggleFullscreen();
        document.removeEventListener('click', onDocClick);
        document.removeEventListener('keydown', onKeyDown);
        if (ro) ro.disconnect();
        themeObs.disconnect();
        destroyAllSubpanes();
        if (mainChart) mainChart.remove();
        host.replaceChildren();
      },
    };
    return api;
  }

  window.X10TVProChart = {
    mount,
    TIMEFRAMES: DEFAULT_TIMEFRAMES,
    INDICATORS: INDICATOR_DEFS,
  };
})();
