'use strict';

/**
 * Homepage feedback endpoint.
 *
 * POST /api/feedback
 *   body: { issue_type, chapter, description, turnstile_token, page_url? }
 *   - validates every field
 *   - verifies the Cloudflare Turnstile token server-side (siteverify)
 *   - rate limits per IP and per instance
 *   - sends the report through EmailJS (recipient lives in the EmailJS template)
 *
 * GET /api/feedback
 *   returns the public Turnstile site key so the static page can render the widget.
 *
 * Required environment variables (Vercel -> Settings -> Environment Variables):
 *   TURNSTILE_SITE_KEY, TURNSTILE_SECRET_KEY
 *   EMAILJS_SERVICE_ID, EMAILJS_TEMPLATE_ID, EMAILJS_PUBLIC_KEY, EMAILJS_PRIVATE_KEY
 */

const ISSUE_TYPES = [
  'Answer is wrong',
  'Question is wrong',
  'Something is missing',
  'Other feedback',
];

const MIN_DESCRIPTION = 10;
const MAX_DESCRIPTION = 2000;
const MAX_BODY_BYTES = 16 * 1024;

const RATE_WINDOW_MS = 10 * 60 * 1000;   // 10 minutes
const RATE_MAX_PER_IP = 3;               // 3 reports / 10 min / IP
const RATE_MAX_PER_INSTANCE = 60;        // 60 reports / hour / warm instance

const TURNSTILE_VERIFY_URL =
  'https://challenges.cloudflare.com/turnstile/v0/siteverify';
const EMAILJS_SEND_URL = 'https://api.emailjs.com/api/v1.0/email/send';

const hitsByIp = new Map();
let instanceHits = [];

function sendJson(res, status, payload) {
  res.statusCode = status;
  res.setHeader('content-type', 'application/json; charset=utf-8');
  res.setHeader('cache-control', 'no-store');
  res.end(JSON.stringify(payload));
}

function clientIp(req) {
  const forwarded = req.headers['x-forwarded-for'];
  if (typeof forwarded === 'string' && forwarded.trim()) {
    return forwarded.split(',')[0].trim();
  }
  const real = req.headers['x-real-ip'];
  if (typeof real === 'string' && real.trim()) return real.trim();
  return (req.socket && req.socket.remoteAddress) || 'unknown';
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    if (req.body && typeof req.body === 'object' && !Buffer.isBuffer(req.body)) {
      return resolve(req.body);
    }
    if (Buffer.isBuffer(req.body)) {
      try {
        return resolve(JSON.parse(req.body.toString('utf8')));
      } catch (err) {
        return reject(Object.assign(new Error('invalid json'), { code: 'BAD_JSON' }));
      }
    }
    let raw = '';
    let bytes = 0;
    req.on('data', (chunk) => {
      bytes += chunk.length;
      if (bytes > MAX_BODY_BYTES) {
        req.destroy();
        reject(Object.assign(new Error('body too large'), { code: 'TOO_LARGE' }));
        return;
      }
      raw += chunk;
    });
    req.on('end', () => {
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (err) {
        reject(Object.assign(new Error('invalid json'), { code: 'BAD_JSON' }));
      }
    });
    req.on('error', reject);
  });
}

function pruneRateState(now) {
  instanceHits = instanceHits.filter((t) => now - t < 60 * 60 * 1000);
  for (const [ip, list] of hitsByIp) {
    const fresh = list.filter((t) => now - t < RATE_WINDOW_MS);
    if (fresh.length) hitsByIp.set(ip, fresh);
    else hitsByIp.delete(ip);
  }
}

function rateLimitReason(ip) {
  const now = Date.now();
  pruneRateState(now);
  if (instanceHits.length >= RATE_MAX_PER_INSTANCE) return 'instance';
  const recent = hitsByIp.get(ip) || [];
  if (recent.length >= RATE_MAX_PER_IP) return 'ip';
  return '';
}

function recordHit(ip) {
  const now = Date.now();
  const recent = hitsByIp.get(ip) || [];
  recent.push(now);
  hitsByIp.set(ip, recent);
  instanceHits.push(now);
}

function validate(payload) {
  const errors = {};

  const issueType =
    typeof payload.issue_type === 'string' ? payload.issue_type.trim() : '';
  if (!ISSUE_TYPES.includes(issueType)) {
    errors.issue_type = 'Choose an issue type.';
  }

  const chapter = Number(payload.chapter);
  if (!Number.isInteger(chapter) || chapter < 1 || chapter > 26) {
    errors.chapter = 'Choose a chapter between 1 and 26.';
  }

  let questionNumber = null;
  if (
    payload.question_number !== undefined &&
    payload.question_number !== null &&
    payload.question_number !== ''
  ) {
    const n = Number(payload.question_number);
    if (!Number.isInteger(n) || n < 1 || n > 99) {
      errors.question_number = 'Question number must be between 1 and 99.';
    } else {
      questionNumber = n;
    }
  }

  const description =
    typeof payload.description === 'string' ? payload.description.trim() : '';
  if (!description) {
    errors.description = 'Please describe the issue.';
  } else if (description.length < MIN_DESCRIPTION) {
    errors.description = 'Please add at least ' + MIN_DESCRIPTION + ' characters.';
  } else if (description.length > MAX_DESCRIPTION) {
    errors.description = 'Keep the description under ' + MAX_DESCRIPTION + ' characters.';
  }

  const turnstileToken =
    typeof payload.turnstile_token === 'string' ? payload.turnstile_token.trim() : '';
  if (!turnstileToken) {
    errors.turnstile = 'Complete the spam check.';
  }

  return { errors, issueType, chapter, questionNumber, description, turnstileToken };
}

function oneLine(value, max) {
  return String(value == null ? '' : value)
    .replace(/[\r\n\t]+/g, ' ')
    .trim()
    .slice(0, max);
}

async function verifyTurnstile(secret, token, ip) {
  const body = new URLSearchParams();
  body.set('secret', secret);
  body.set('response', token);
  if (ip && ip !== 'unknown') body.set('remoteip', ip);

  const res = await fetch(TURNSTILE_VERIFY_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: body.toString(),
  });
  if (!res.ok) {
    throw new Error('turnstile siteverify http ' + res.status);
  }
  const data = await res.json();
  return data && data.success === true;
}

async function sendWithEmailJs(env, params) {
  const payload = {
    service_id: env.EMAILJS_SERVICE_ID,
    template_id: env.EMAILJS_TEMPLATE_ID,
    user_id: env.EMAILJS_PUBLIC_KEY,
    accessToken: env.EMAILJS_PRIVATE_KEY,
    template_params: params,
  };
  const res = await fetch(EMAILJS_SEND_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const text = await res.text();
  if (!res.ok) {
    const err = new Error('emailjs http ' + res.status + ': ' + text.slice(0, 200));
    err.status = res.status;
    throw err;
  }
  return text;
}

function emailConfigProblem(env) {
  if (!env.TURNSTILE_SITE_KEY) return 'TURNSTILE_SITE_KEY is missing.';
  if (!env.TURNSTILE_SECRET_KEY) return 'TURNSTILE_SECRET_KEY is missing.';
  if (!env.EMAILJS_SERVICE_ID) return 'EMAILJS_SERVICE_ID is missing.';
  if (!env.EMAILJS_TEMPLATE_ID) return 'EMAILJS_TEMPLATE_ID is missing.';
  if (!env.EMAILJS_PUBLIC_KEY) return 'EMAILJS_PUBLIC_KEY is missing.';
  if (!env.EMAILJS_PRIVATE_KEY) return 'EMAILJS_PRIVATE_KEY is missing.';
  return '';
}

function formatSubmittedAt(date) {
  const formatted = new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'UTC',
  }).format(date);
  return formatted.replace(',', '') + ' UTC';
}

module.exports = async function handler(req, res) {
  res.setHeader('cache-control', 'no-store');
  res.setHeader('x-content-type-options', 'nosniff');

  if (req.method === 'GET') {
    const problem = emailConfigProblem(process.env);
    return sendJson(res, 200, {
      ok: !problem,
      configured: !problem,
      siteKey: process.env.TURNSTILE_SITE_KEY || '',
    });
  }

  if (req.method !== 'POST') {
    res.setHeader('allow', 'GET, POST');
    return sendJson(res, 405, { ok: false, error: 'Method not allowed.' });
  }

  const problem = emailConfigProblem(process.env);
  if (problem) {
    console.error('[feedback] not configured:', problem);
    return sendJson(res, 503, {
      ok: false,
      error: 'Feedback is not available right now. Please try again later.',
    });
  }

  let payload;
  try {
    payload = await readJsonBody(req);
  } catch (err) {
    const tooLarge = err && err.code === 'TOO_LARGE';
    return sendJson(res, tooLarge ? 413 : 400, {
      ok: false,
      error: tooLarge
        ? 'That description is too long.'
        : 'Could not read the feedback. Please try again.',
    });
  }

  const { errors, issueType, chapter, questionNumber, description, turnstileToken } =
    validate(payload || {});
  if (Object.keys(errors).length) {
    return sendJson(res, 400, {
      ok: false,
      error: 'Please check the highlighted fields.',
      fields: errors,
    });
  }

  const ip = clientIp(req);
  const limited = rateLimitReason(ip);
  if (limited) {
    return sendJson(res, 429, {
      ok: false,
      error: 'You have sent several reports recently. Please try again in a few minutes.',
    });
  }

  let human = false;
  try {
    human = await verifyTurnstile(process.env.TURNSTILE_SECRET_KEY, turnstileToken, ip);
  } catch (err) {
    console.error('[feedback] turnstile verification failed:', err && err.message);
    return sendJson(res, 502, {
      ok: false,
      error: 'The spam check could not be verified. Please try again.',
    });
  }
  if (!human) {
    return sendJson(res, 400, {
      ok: false,
      error: 'The spam check failed. Please complete it again and resubmit.',
    });
  }

  recordHit(ip);

  const now = new Date();
  const templateParams = {
    issue_type: issueType,
    chapter: 'Chapter ' + chapter,
    chapter_number: chapter,
    question_number: questionNumber === null ? '' : questionNumber,
    question: questionNumber === null ? 'not specified' : 'Q' + questionNumber,
    description,
    submitted_at: formatSubmittedAt(now),
    submitted_at_iso: now.toISOString(),
    page_url: oneLine(payload.page_url, 300),
  };

  try {
    await sendWithEmailJs(process.env, templateParams);
  } catch (err) {
    console.error('[feedback] email delivery failed:', err && err.message);
    return sendJson(res, 502, {
      ok: false,
      error: 'The feedback could not be sent right now. Please try again in a moment.',
    });
  }

  return sendJson(res, 200, { ok: true });
};

module.exports.ISSUE_TYPES = ISSUE_TYPES;
module.exports._internal = {
  validate,
  rateLimitReason,
  recordHit,
  formatSubmittedAt,
  emailConfigProblem,
  hitsByIp,
  resetRateState() {
    hitsByIp.clear();
    instanceHits = [];
  },
};
