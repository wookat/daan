// 刷题页侧边 AI 问答纯逻辑：揭晓态判定、按题上下文组装、含图防编造提示、快捷问题、划词清洗与历史裁剪
import { askPrefill } from '../ask/ask-prefill.js';
import { isExplanationCovered } from './exp-dup.js';
import { questionImages, optionImages, sanitizeTuDisplay } from '../utils/q-imgs.js';
import { normAnswerLetters } from '../review/review-opts.js';

const IMAGE_CONTEXT_NOTE =
  '\n\n[注：本题包含配图/图示，当前问答未传入图片，请勿猜测或编造图中图形或数据内容；若问题依赖看图，请如实说明]';

const WRAP_PUNCT_RE =
  /^[\s"'`“”‘’「」『』《》〈〉【】()（）[\]{},，.。!！?？:：;；、·—\-~～]+|[\s"'`“”‘’「」『』《》〈〉【】()（）[\]{},，.。!！?？:：;；、·—\-~～]+$/g;

export function isPracticeAiRevealed({ examMode, deferMode, resultSent, beiMode, picked } = {}) {
  if (examMode) return false;
  if (beiMode) return true;
  if (picked && (!deferMode || resultSent)) return true;
  return false;
}

export function practiceAiQuestionKey(q, idx) {
  if (q && q.id != null && String(q.id).trim() !== '') {
    return 'q:' + String(q.id).trim();
  }
  return 'idx:' + (Number.isInteger(idx) && idx >= 0 ? idx : 0);
}

export function hasQuestionVisuals(q) {
  if (!q || typeof q !== 'object') return false;
  if (questionImages(q).length > 0) return true;
  const opts = q.options && typeof q.options === 'object' ? Object.keys(q.options) : ['A', 'B', 'C', 'D'];
  for (const k of opts) {
    if (optionImages(q, k).length > 0) return true;
  }
  return false;
}

function combineExplanation(q) {
  if (!q || typeof q !== 'object') return '';
  const hs = sanitizeTuDisplay(String(q.hs_explanation || '')).trim();
  const base = sanitizeTuDisplay(String(q.explanation || '')).trim();
  const xp = sanitizeTuDisplay(String(q.xp_explanation || '')).trim();
  const parts = [];
  if (hs) parts.push(hs);
  if (base && (!hs || !isExplanationCovered(hs, base))) parts.push(base);
  if (xp) parts.push(xp);
  return parts.join('\n\n').slice(0, 2500);
}

export function buildSideAiContext(q, { reveal = false, picked = '', beiMode = false, moduleName = '' } = {}) {
  const hasImages = hasQuestionVisuals(q);
  const baseText = q ? askPrefill(q.question, q.options).slice(0, 2400) : '';
  const questionText = hasImages ? baseText + IMAGE_CONTEXT_NOTE : baseText;
  const mod = String(moduleName || '').trim().slice(0, 32);
  if (!reveal || !q) {
    return {
      questionText,
      explanation: '',
      userAnswer: '',
      correctAnswer: '',
      moduleName: mod,
      hasImages,
    };
  }
  return {
    questionText,
    explanation: combineExplanation(q),
    userAnswer: beiMode ? '' : String(picked || '').trim().slice(0, 16),
    correctAnswer: String(q.answer || '').trim().slice(0, 16),
    moduleName: mod,
    hasImages,
  };
}

function isPickCorrect(picked, answer) {
  if (!picked) return false;
  const p = normAnswerLetters(picked);
  const a = normAnswerLetters(answer);
  return a ? p === a : picked === answer;
}

export function sideAiQuickPrompts({ reveal = false, picked = '', answer = '', beiMode = false, hasImages = false } = {}) {
  if (!reveal) {
    if (hasImages) {
      return ['这类图形/图表题一般从哪入手？', '解释题干里的专业名词', '常见解题口诀有哪些？（别剧透）'];
    }
    return ['解释题干里的专业名词', '这道题在考什么考点？', '给点审题思路（别剧透）'];
  }
  if (!beiMode && picked && !isPickCorrect(picked, answer)) {
    return ['为什么我选的项不对？', '用大白话讲讲核心概念', '这道题陷阱在哪？'];
  }
  return ['用大白话讲讲核心概念', '有更快的秒杀思路吗？', '常考易混点有哪些？'];
}

export function sideAiPlaceholder({ revealed = false, offline = false, module = '' } = {}) {
  if (offline) return '离线模式暂不可用';
  if (revealed) return '追问本题解析、易混点…';
  if (module === 'ziliao') return '问术语或公式（如基期、同比）…';
  if (module === 'shuliang') return '问公式或解题切入点…';
  if (module === 'yanyu') return '问成语词义或语境逻辑…';
  if (module === 'panduan') return '问逻辑规则或定义要点…';
  if (module === 'changshi') return '问不懂的术语或背景知识…';
  return '问不懂的概念或审题思路…';
}

export function extractSelectionTerm(rawText) {
  if (typeof rawText !== 'string') return null;
  const collapsed = rawText.replace(/\s+/g, ' ').trim();
  const term = collapsed.replace(WRAP_PUNCT_RE, '').trim();
  if (!term || term.length > 40) return null;
  // 过滤纯数字（1-2 位如题号 6、12）与单个英文字母（如选项 A）
  if (/^\d{1,2}$/.test(term) || /^[A-Za-z]$/.test(term)) return null;
  if (!/[\u4e00-\u9fffA-Za-z0-9]/.test(term)) return null;
  return {
    term,
    query: `这道题里的「${term}」是什么意思？`,
  };
}

export function buildFollowupHistory(messages, maxTurns = 6) {
  if (!Array.isArray(messages) || !messages.length) return [];
  const out = [];
  for (const m of messages) {
    if (!m || typeof m !== 'object') continue;
    if (m.streaming || m.error) continue;
    const text = String(m.content || '').trim();
    if (!text) continue;
    out.push({
      role: m.role === 'user' ? 'user' : 'assistant',
      content: text.slice(0, 1000),
    });
  }
  return maxTurns > 0 ? out.slice(-maxTurns) : out;
}
