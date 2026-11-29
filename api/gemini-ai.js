'use strict';

const crypto = require('node:crypto');

function safeEqual(a, b) {
  const bufA = Buffer.from(String(a || ''), 'utf8');
  const bufB = Buffer.from(String(b || ''), 'utf8');
  if (!bufA.length || bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

function sendJson(res, status, body) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(JSON.stringify(body));
}

function buildModels() {
  const raw = [
    process.env.GEMINI_MODEL || '',
    process.env.GEMINI_FALLBACK_MODEL || '',
    'gemini-3.1-flash-lite',
    'gemini-3.5-flash-lite',
    'gemini-3.6-flash',
    'gemini-3.8-flash',
    'gemini-2.5-flash',
  ];
  const seen = new Set();
  const out = [];
  for (const m of raw) {
    const clean = String(m || '').trim();
    if (clean && !seen.has(clean)) {
      seen.add(clean);
      out.push(clean);
    }
  }
  return out;
}

function buildKeys() {
  const raw = [
    process.env.GEMINI_API_KEY || '',
    ...String(process.env.GEMINI_FALLBACK_API_KEYS || '').split(','),
  ];
  const seen = new Set();
  const out = [];
  for (const k of raw) {
    const clean = String(k || '').trim();
    if (clean && !seen.has(clean)) {
      seen.add(clean);
      out.push(clean);
    }
  }
  return out;
}

async function callGeminiOnce(model, apiKey, prompt, maxTokens, useThinking) {
  const generationConfig = { maxOutputTokens: maxTokens };
  if (useThinking) {
    generationConfig.thinkingConfig = model.startsWith('gemini-2.5-')
      ? { thinkingBudget: 0 }
      : { thinkingLevel: 'minimal' };
  }
  const resp = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`,
    {
      method: 'POST',
      headers: {
        'x-goog-api-key': apiKey,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        contents: [{ parts: [{ text: prompt }] }],
        generationConfig,
      }),
      signal: AbortSignal.timeout(25000),
    }
  );
  const text = await resp.text();
  let data = null;
  try {
    data = JSON.parse(text);
  } catch {
    data = null;
  }
  return { ok: resp.ok, status: resp.status, data };
}

module.exports = async function handler(req, res) {
  if (req.method !== 'POST') {
    return sendJson(res, 405, { error: 'Method not allowed' });
  }

  const expectedSecret = (process.env.X10_AI_RELAY_SECRET || '').trim();
  const providedSecret = req.headers['x-x10-relay-secret'] || '';
  if (!expectedSecret || !safeEqual(providedSecret, expectedSecret)) {
    return sendJson(res, 401, { error: 'Unauthorized relay caller' });
  }

  let body = req.body;
  if (typeof body === 'string') {
    try {
      body = JSON.parse(body);
    } catch {
      return sendJson(res, 400, { error: 'Invalid JSON body' });
    }
  }
  if (!body || typeof body !== 'object') {
    return sendJson(res, 400, { error: 'Missing JSON payload' });
  }

  const prompt = String(body.prompt || '');
  if (!prompt || prompt.length > 120000) {
    return sendJson(res, 400, { error: 'Prompt length must be 1..120000 characters' });
  }
  const rawMax = Number(body.max_tokens);
  const maxTokens = Number.isFinite(rawMax) ? Math.max(64, Math.min(4096, Math.round(rawMax))) : 1900;

  const keys = buildKeys();
  if (!keys.length) {
    return sendJson(res, 503, { error: 'Missing Gemini API key in relay environment', status_code: 503, provider_status: 'MISSING_KEY' });
  }
  const models = buildModels();

  let lastStatus = 502;
  let lastProviderStatus = 'UNAVAILABLE';
  let lastMsg = 'Gemini service unavailable';

  for (const model of models) {
    let switchModel = false;
    for (let kIdx = 0; kIdx < keys.length; kIdx += 1) {
      const apiKey = keys[kIdx];
      let resCall = await callGeminiOnce(model, apiKey, prompt, maxTokens, true);
      if (!resCall.ok && resCall.status === 400) {
        const msg = String(resCall.data?.error?.message || '');
        if (/thinking/i.test(msg)) {
          resCall = await callGeminiOnce(model, apiKey, prompt, maxTokens, false);
        }
      }
      if (resCall.ok) {
        const cand = (resCall.data?.candidates || [])[0];
        const parts = cand?.content?.parts || [];
        const answer = parts.map(p => (typeof p?.text === 'string' ? p.text : '')).join('').trim();
        if (answer) {
          return sendJson(res, 200, {
            answer,
            model,
            region: process.env.VERCEL_REGION || 'sin1',
          });
        }
        lastStatus = 502;
        lastProviderStatus = String(cand?.finishReason || 'EMPTY');
        lastMsg = `Empty Gemini candidate (${lastProviderStatus})`;
        switchModel = true;
        break;
      }

      lastStatus = resCall.status || 502;
      lastProviderStatus = String(resCall.data?.error?.status || '');
      lastMsg = String(resCall.data?.error?.message || `Gemini HTTP ${lastStatus}`).slice(0, 240);

      if (lastStatus === 404 || lastStatus === 503) {
        switchModel = true;
        break;
      }
      if ([401, 403, 429].includes(lastStatus) && kIdx + 1 < keys.length) {
        continue;
      }
      return sendJson(res, lastStatus, {
        error: lastMsg,
        status_code: lastStatus,
        provider_status: lastProviderStatus,
      });
    }
    if (!switchModel) break;
  }

  return sendJson(res, lastStatus, {
    error: lastMsg,
    status_code: lastStatus,
    provider_status: lastProviderStatus,
  });
};
