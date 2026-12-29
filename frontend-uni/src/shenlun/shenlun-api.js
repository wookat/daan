// 申论批改 2.0 API 适配层（SSE流式 / 手写OCR / 立意提纲速审 / 自由题流式批改 / 套卷模拟估分）
import * as apiClient from '../api/client';
import { BASE_URL, request, anonUid, getAccessCode, authHeader, withAuthRetry } from '../api/client';
import { filePathToB64 } from '../api/ai';
import { fetchNet, readNet } from '../api/net';
import { netFailMessage, parseSseEvents } from '../api/api-policy';

const DEFAULT_IDLE_TIMEOUT_MS = 90000;

/** 批改成功后清理申论读缓存与本地快照，防止 3s 内切「作答记录」或估分条读到旧列表。 */
function invalidateShenlunReadCache() {
  const clearFn = apiClient['clearGetCache'];
  if (typeof clearFn === 'function') {
    try { clearFn(); } catch (e) { /* ignore */ }
  }
  try {
    const idx = uni.getStorageSync('apiSnapIndex');
    if (Array.isArray(idx) && idx.length) {
      const keep = [];
      for (const key of idx) {
        if (typeof key === 'string' && /^\/api\/shenlun\/(history|stats|paper_summary)(?:\?|$)/.test(key)) {
          uni.removeStorageSync('apiSnap:' + key);
        } else {
          keep.push(key);
        }
      }
      if (keep.length !== idx.length) uni.setStorageSync('apiSnapIndex', keep);
    }
  } catch (e) { /* 尽力清理快照 */ }
}

function makeHttpError(status, detail, headers) {
  const err = new Error(detail || `HTTP ${status}`);
  err.status = status;
  if (headers && typeof headers.get === 'function') {
    const ra = headers.get('Retry-After');
    if (ra) {
      const sec = Number(ra);
      if (Number.isFinite(sec) && sec > 0) err.retryAfter = Math.ceil(sec);
    }
  }
  return err;
}

function runShenlunSseStream({
  streamPath,
  payload,
  fallbackFn,
  signal,
  idleTimeoutMs = DEFAULT_IDLE_TIMEOUT_MS,
  onPrecheck,
  onThinking,
  onReport,
}) {
  let runner = null;
  // #ifdef H5
  runner = () =>
    withAuthRetry(async () => {
      if (signal && signal.aborted) {
        const ae = new Error('Aborted');
        ae.name = 'AbortError';
        throw ae;
      }
      const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      let timedOut = false;
      let idleTimer = null;
      let reader = null;
      const onExtAbort = () => {
        if (ctrl) ctrl.abort();
      };
      if (signal && ctrl) {
        if (signal.aborted) ctrl.abort();
        else signal.addEventListener('abort', onExtAbort, { once: true });
      }
      const resetWatchdog = () => {
        if (idleTimer) clearTimeout(idleTimer);
        if (idleTimeoutMs > 0) {
          idleTimer = setTimeout(() => {
            timedOut = true;
            if (ctrl) ctrl.abort();
          }, idleTimeoutMs);
        }
      };
      const cleanup = () => {
        if (idleTimer) {
          clearTimeout(idleTimer);
          idleTimer = null;
        }
        if (signal && ctrl) signal.removeEventListener('abort', onExtAbort);
      };

      resetWatchdog();
      try {
        const resp = await fetchNet(BASE_URL + streamPath, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Access-Code': getAccessCode(), ...authHeader() },
          body: JSON.stringify(payload),
          signal: ctrl ? ctrl.signal : signal,
        });
        resetWatchdog();
        if (!resp.ok) {
          // 灰度兼容：若远端尚未部署流式端点，回退非流式接口
          if ((resp.status === 404 || resp.status === 405) && typeof fallbackFn === 'function') {
            cleanup();
            const d = await fallbackFn();
            onReport && onReport(d);
            invalidateShenlunReadCache();
            return d;
          }
          let detail = `HTTP ${resp.status}`;
          try {
            const j = await resp.json();
            if (j && j.detail) detail = j.detail;
          } catch (e) { /* ignore */ }
          throw makeHttpError(resp.status, detail, resp.headers);
        }
        if (!resp.body || typeof resp.body.getReader !== 'function') {
          if (typeof fallbackFn === 'function') {
            cleanup();
            const d = await fallbackFn();
            onReport && onReport(d);
            invalidateShenlunReadCache();
            return d;
          }
          throw new Error('当前浏览器不支持流式批改');
        }
        reader = resp.body.getReader();
        const dec = new TextDecoder();
        let buf = '';
        let finalPayload = null;
        const consume = (chunk) => {
          const { rest, events } = parseSseEvents(buf + chunk);
          buf = rest;
          for (const { type, data } of events) {
            if (type === 'precheck') {
              onPrecheck && onPrecheck(data);
            } else if (type === 'thinking') {
              const rawSecs = typeof data === 'number' ? data : Number(data && (data.secs !== undefined ? data.secs : data.elapsed));
              const secs = Number.isFinite(rawSecs) ? Math.max(0, Math.round(rawSecs)) : 0;
              onThinking && onThinking(secs, data);
            } else if (type === 'report') {
              finalPayload = data;
              onReport && onReport(data);
            } else if (type === 'error') {
              throw new Error((data && data.message) || '批改失败');
            }
          }
        };
        for (;;) {
          const { done, value } = await readNet(reader);
          resetWatchdog();
          if (done) break;
          consume(dec.decode(value, { stream: true }));
        }
        const tail = dec.decode();
        if (tail) consume(tail);
        if (!finalPayload) throw new Error('批改失败：未收到报告');
        invalidateShenlunReadCache();
        return finalPayload;
      } catch (e) {
        if (reader) {
          try { reader.cancel(); } catch (err) { /* ignore */ }
        }
        if (timedOut) {
          const secs = Math.round(idleTimeoutMs / 1000);
          throw new Error(`AI 阅卷超时（超过 ${secs} 秒无响应），请稍后点击重新批改`);
        }
        throw e;
      } finally {
        cleanup();
      }
    });
  // #endif
  // #ifndef H5
  runner = async () => {
    const d = await fallbackFn();
    onReport && onReport(d);
    invalidateShenlunReadCache();
    return d;
  };
  // #endif
  return runner();
}

export function streamShenlunGrade({
  qid,
  answer,
  parentId,
  signal,
  idleTimeoutMs = DEFAULT_IDLE_TIMEOUT_MS,
  onPrecheck,
  onThinking,
  onReport,
}) {
  const payload = {
    uid: anonUid(),
    qid,
    answer,
    parent_id: parentId || undefined,
  };
  return runShenlunSseStream({
    streamPath: '/api/shenlun/grade/stream',
    payload,
    fallbackFn: () =>
      request('/api/shenlun/grade', {
        method: 'POST',
        data: payload,
      }),
    signal,
    idleTimeoutMs,
    onPrecheck,
    onThinking,
    onReport,
  });
}

export function streamShenlunGradeFree(payloadArg = {}, cbs = {}) {
  const { qtype, question, material, answer, maxScore, wordLimit } = payloadArg || {};
  const {
    signal,
    idleTimeoutMs = DEFAULT_IDLE_TIMEOUT_MS,
    onPrecheck,
    onThinking,
    onReport,
  } = { ...payloadArg, ...cbs };
  const payload = {
    uid: anonUid(),
    qtype: qtype || '归纳概括',
    question: question || '',
    material: material || '',
    answer: answer || '',
    max_score: maxScore || undefined,
    word_limit: wordLimit || undefined,
  };
  return runShenlunSseStream({
    streamPath: '/api/shenlun/grade_free/stream',
    payload,
    fallbackFn: () =>
      request('/api/shenlun/grade_free', {
        method: 'POST',
        data: payload,
      }),
    signal,
    idleTimeoutMs,
    onPrecheck,
    onThinking,
    onReport,
  });
}

export function uploadShenlunOcr({ files, filePaths }) {
  let runner = null;
  // #ifdef H5
  runner = () =>
    withAuthRetry(async () => {
      const fd = new FormData();
      fd.append('uid', anonUid());
      if (files && files.length) {
        files.slice(0, 4).forEach((f) => fd.append('image', f));
      } else if (filePaths && filePaths.length) {
        const extras = [];
        for (const p of filePaths.slice(0, 4)) {
          const it = await filePathToB64(p);
          if (it && it.data) extras.push(it);
        }
        if (!extras.length) throw new Error('读取手写图片失败');
        fd.append('images_b64', JSON.stringify(extras));
      } else {
        throw new Error('请先选择手写答题纸照片');
      }
      const resp = await fetchNet(BASE_URL + '/api/shenlun/ocr', {
        method: 'POST',
        headers: { 'X-Access-Code': getAccessCode(), ...authHeader() },
        body: fd,
      });
      if (!resp.ok) {
        let detail = `HTTP ${resp.status}`;
        try { detail = (await resp.json()).detail || detail; } catch (e) { /* ignore */ }
        throw new Error(detail);
      }
      return resp.json();
    });
  // #endif
  // #ifndef H5
  runner = () => {
    const paths = (filePaths || []).slice(0, 4);
    if (!paths.length) return Promise.reject(new Error('请先选择手写答题纸照片'));
    return withAuthRetry(
      () =>
        new Promise((resolve, reject) => {
          (async () => {
            const formData = { uid: anonUid() };
            const extras = [];
            for (const p of paths.slice(1)) {
              const it = await filePathToB64(p);
              if (it && it.data) extras.push(it);
            }
            if (extras.length) formData.images_b64 = JSON.stringify(extras.slice(0, 3));
            uni.uploadFile({
              url: BASE_URL + '/api/shenlun/ocr',
              filePath: paths[0],
              name: 'image',
              formData,
              header: { 'X-Access-Code': getAccessCode(), ...authHeader() },
              timeout: 120000,
              success: (res) => {
                try {
                  const data = JSON.parse(res.data);
                  if (res.statusCode >= 200 && res.statusCode < 300) resolve(data);
                  else reject(new Error(data.detail || `HTTP ${res.statusCode}`));
                } catch (e) {
                  reject(e);
                }
              },
              fail: (err) => reject(new Error(netFailMessage(err && err.errMsg, '手写识别失败，请重试'))),
            });
          })().catch(reject);
        })
    );
  };
  // #endif
  return runner();
}

export function checkShenlunOutline({ qid, title, thesis, subTheses }) {
  return request('/api/shenlun/outline_check', {
    method: 'POST',
    data: { uid: anonUid(), qid, title: title || '', thesis: thesis || '', sub_theses: subTheses || [] },
  });
}

export function gradeShenlunFree({ qtype, question, material, answer, maxScore, wordLimit }) {
  return request('/api/shenlun/grade_free', {
    method: 'POST',
    data: {
      uid: anonUid(),
      qtype: qtype || '归纳概括',
      question: question || '',
      material: material || '',
      answer: answer || '',
      max_score: maxScore || undefined,
      word_limit: wordLimit || undefined,
    },
  });
}

export function fetchShenlunPaperSummary(paper) {
  return request('/api/shenlun/paper_summary?uid=' + encodeURIComponent(anonUid()) + '&paper=' + encodeURIComponent(paper || ''));
}
