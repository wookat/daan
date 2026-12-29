// 错题本手录错题、按卷码录答案与答题卡拍照识别（book.vue 抽离，方法 this 仍指组件实例）

import { request, anonUid, scanSheet, trackEvent } from '../../api/api.js';
import { toastErrFrom } from '../../utils/toast.js';
import { emptyManualEntry, manualEntryError, manualEntryBody, manualSavedToast } from '../../book/book-manual-entry.js';
import { recordScanPage } from '../../exam/paper-scan-pages.js';
import { scanRowJumpable, findScanMistake as _findScanMistake, pageNFor } from '../../exam/paper-scan-jump.js';

function findScanMistake(items, qid) {
  const hit = _findScanMistake(items, qid);
  if (hit) return hit;
  const id = Number(qid) || 0;
  if (!id || !Array.isArray(items)) return null;
  const hits = items.filter((m) => m && (Number(m.question_id) === id || Number(m.canonical_qid) === id));
  return hits.find((m) => !m.mastered) || hits[0] || null;
}

export const manualOps = {
    entryOpenSheet() {
      if (!this.entry.question && !this.entry.correct) this.entry = emptyManualEntry();
      this.entryErr = '';
      this.entryOpen = true;
      trackEvent('manual_entry_open');
    },
    async entrySubmit() {
      if (this.entrySaving) return;
      this.entryErr = manualEntryError(this.entry);
      if (this.entryErr) return;
      this.entrySaving = true;
      try {
        const d = await request('/api/mistakes', { method: 'POST', data: manualEntryBody(this.entry, anonUid()) });
        const tip = manualSavedToast(d && d.id, this.items);
        this.entry = emptyManualEntry();
        this.entryOpen = false;
        uni.showToast({ title: tip, icon: 'none' });
        trackEvent('manual_entry_save');
        await this.load();
      } catch (e) {
        this.entryErr = (e && e.message) || '保存失败，请重试';
      } finally {
        this.entrySaving = false;
      }
    },
    manualOpenSheet() {
      this.recentPapers = uni.getStorageSync('recentPapers') || [];
      this.manualPaper = null;
      this.manualPicks = {};
      this.manualCode = '';
      this.manualOpen = true;
    },
    async manualLookup(code) {
      code = String(code || '').trim().toUpperCase();
      if (!code) return uni.showToast({ title: '请输入卷码', icon: 'none' });
      if (this.manualLoading) return;
      this.manualLoading = true;
      try {
        this.manualPaper = await request('/api/paper/' + encodeURIComponent(code) + '?uid=' + encodeURIComponent(anonUid()));
        this.manualPicks = {};
      } catch (e) {
        uni.showToast({ title: e.message, icon: 'none', duration: 3000 });
      }
      this.manualLoading = false;
    },
    manualPick(no, L) {
      const cur = { ...this.manualPicks };
      if (cur[no] === L) delete cur[no];
      else cur[no] = L;
      this.manualPicks = cur;
    },
    closeScan() {
      if (!this.scanOpen) return;
      this.scanOpen = false;
      this.load();
    },
    // 「✗」行 → 关结果 sheet → 列表重拉后定位并展开同 question_id / canonical_qid 的错题卡（走既有卡片详情，不新造路由）
    scanRowJump(r) {
      if (!scanRowJumpable(this.scanResult, r)) return;
      this._pendingScanQid = r.question_id;
      trackEvent('book_scan_jump', this.scanResult.code || '', String(r.question_id));
      this.closeScan();
    },
    async applyPendingScanJump() {
      const qid = this._pendingScanQid;
      if (!qid) return;
      this._pendingScanQid = 0;
      const m = findScanMistake(this.items, qid);
      if (!m) {
        uni.showToast({ title: '错题本里未找到这道题', icon: 'none' });
        return;
      }
      this.tab = m.mastered ? 'done' : 'todo';
      this.kw = '';
      if (!this.shownItems.includes(m)) {
        this.filterMod = '';
        this.kpFilter = '';
        this.qtFilter = '';
        this.kp3Filter = '';
        this.srcFilter = '';
        this.pidFilter = 0;
        this.rzFilter = '';
      }
      await this.$nextTick();
      this.pageN = pageNFor(this.shownItems.indexOf(m), this.pageN);
      this.kbId = m.id;
      if (!m.open) this.toggleCard(m);
      await this.$nextTick();
      // #ifdef H5
      const el = typeof document !== 'undefined' && document.getElementById('mc-' + m.id);
      if (el) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
      // #endif
      // #ifndef H5
      uni.pageScrollTo({ selector: '#mc-' + m.id, duration: 200 });
      // #endif
    },
    async manualSubmit() {
      if (this.manualSubmitting || !this.manualPickedCount) return;
      this.manualSubmitting = true;
      try {
        const d = await request('/api/paper_answers', {
          method: 'POST',
          data: { uid: anonUid(), code: this.manualPaper.code, picks: this.manualPicks },
        });
        this.manualOpen = false;
        this.scanResult = d;
        this.scanOpen = true;
      } catch (e) {
        toastErrFrom(e, '判分失败，请检查卷码后重试');
      }
      this.manualSubmitting = false;
    },
    scanSheetPick() {
      if (this.scanning) return;
      uni.chooseImage({
        count: 1,
        success: async (res) => {
          this.scanning = true;
          try {
            const d = await scanSheet({ filePath: res.tempFilePaths[0], uid: anonUid() });
            this.scanAcc = recordScanPage(this.scanAcc, d);
            this.scanResult = d;
            this.scanOpen = true;
          } catch (e) {
            toastErrFrom(e, '识别失败，请换一张清晰照片重试');
          }
          this.scanning = false;
        },
      });
    },
};
