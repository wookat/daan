// 错题本 PDF 导出、题目纠错、批量掌握/删除与单题删除（book.vue 抽离，方法 this 仍指组件实例）

import { request, anonUid, exportPdf } from '../../api/api.js';
import { toastOk, toastErrFrom } from '../../utils/toast.js';
import { exportNote, exportNotesMap } from '../../book/book-export.js';
import { extractLetter } from '../../review/review-opts.js';

const MOD_NAMES = {
  ziliao: '资料分析',
  shuliang: '数量关系',
  yanyu: '言语理解',
  panduan: '判断推理',
  changshi: '常识判断',
  shenlun: '申论',
};

export const batchOps = {
    openExportSel() {
      if (!this.selCount) return;
      this.exportSel = true;
      this.exportConfirm = true;
    },
    closeExport() {
      this.exportConfirm = false;
      this.exportSel = false;
    },
    async exportMistakes(opts) {
      if (this.exporting) return;
      this.exporting = true;
      try {
        const list = this.exportList.slice(0, 100);
        if (!list.length) throw new Error(this.exportSel ? '没有选中的错题' : '当前筛选没有错题');
        const { with_notes: withNotes, ...pdfOpts } = opts || {};
        const note = (m) => (withNotes ? exportNote(m) : {});
        const ids = list.filter((m) => m.question_id).map((m) => m.question_id);
        const mistakes = exportNotesMap(list, withNotes);
        const items = list
          .filter((m) => !m.question_id && (m.question_text || '').trim())
          .map((m) => ({
            module: MOD_NAMES[m.module] || m.module || '',
            question: m.question_text,
            answer: extractLetter(m.correct_answer) || '',
            analysis: m.explanation || '',
            ...note(m),
          }));
        const d = new Date();
        const title = '错题重练卷 ' + (d.getMonth() + 1) + '月' + d.getDate() + '日';
        await exportPdf({
          title,
          question_ids: ids,
          items,
          ...(mistakes ? { mistakes } : {}),
          ...pdfOpts,
        });
        this.exportConfirm = false;
        this.exportSel = false;
        toastOk('PDF 已开始下载');
      } catch (e) {
        toastErrFrom(e, '导出失败，请稍后重试');
      }
      this.exporting = false;
    },
    openReport(m) {
      if (!m.question_id) return;
      this.reportTarget = m;
      this.reportType = '';
      this.reportDetail = '';
      this.reportOpen = true;
    },
    async submitReport() {
      const m = this.reportTarget;
      if (!m || !this.reportType || this.reportBusy) return;
      this.reportBusy = true;
      try {
        await request('/api/question_report', {
          method: 'POST',
          data: { question_id: m.question_id, uid: anonUid(), type: this.reportType, detail: this.reportDetail.slice(0, 500) },
        });
        m._reported = true;
        this.reportOpen = false;
        uni.showToast({ title: '感谢反馈，我们会尽快核查', icon: 'none' });
      } catch (e) {
        toastErrFrom(e, '提交失败，请稍后重试');
      } finally {
        this.reportBusy = false;
      }
    },
    toggleBatch() {
      this.batchMode = !this.batchMode;
      this.selIds = {};
    },
    toggleSel(m) {
      if (this.selIds[m.id]) delete this.selIds[m.id];
      else this.selIds[m.id] = true;
      this.selIds = { ...this.selIds };
    },
    selAll() {
      if (this.selCount === this.shownPage.length) {
        this.selIds = {};
      } else {
        const s = {};
        this.shownPage.forEach((m) => { s[m.id] = true; });
        this.selIds = s;
      }
    },
    async batchMaster(on) {
      if (!this.selCount || this.batchBusy) return;
      this.batchBusy = true;
      try {
        await Promise.all(Object.keys(this.selIds).map((id) =>
          request('/api/mistakes/' + id, { method: 'PATCH', data: { uid: anonUid(), mastered: on ? 1 : 0 } })
        ));
        toastOk((on ? '已掌握 ' : '已恢复复习 ') + this.selCount + ' 题');
        this.selIds = {};
        this.load();
      } catch (e) {
        toastErrFrom(e, '部分操作失败，请稍后重试');
        this.load();
      } finally {
        this.batchBusy = false;
      }
    },
    batchDel() {
      if (!this.selCount || this.batchBusy) return;
      const n = this.selCount;
      const ids = Object.keys(this.selIds);
      this.confirmSheet = {
        title: '删除选中的 ' + n + ' 道错题？',
        desc: '删除后不可恢复，也不再进入复习队列',
        confirmText: '删除这 ' + n + ' 题',
        cancelText: '再想想',
        danger: true,
        onConfirm: async () => {
          this.batchBusy = true;
          try {
            await Promise.all(ids.map((id) =>
              request('/api/mistakes/' + id + '?uid=' + encodeURIComponent(anonUid()), { method: 'DELETE' })
            ));
            toastOk('已删除 ' + n + ' 题');
          } catch (e) {
            toastErrFrom(e, '部分删除失败，请稍后重试');
          } finally {
            this.selIds = {};
            this.batchBusy = false;
            this.load();
          }
        },
      };
    },
    del(m) {
      this.confirmSheet = {
        title: '删除这道错题？',
        content: m.mastered ? '删除后不可恢复' : '删除后不可恢复，也不再进入复习队列；只是暂时不想复习可选「标为已掌握」',
        confirmText: '删除',
        cancelText: '先保留',
        danger: true,
        onConfirm: async () => {
          try {
            await request('/api/mistakes/' + m.id + '?uid=' + encodeURIComponent(anonUid()), { method: 'DELETE' });
            toastOk('已删除');
          } catch (e) {
            uni.showToast({ title: '删除失败：' + (e.message || '请稍后重试'), icon: 'none' });
            return;
          }
          this.load();
        },
      };
    },
};
