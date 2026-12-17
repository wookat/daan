<template>
  <view class="wrap" :class="{ 'has-bar': !noQid }">
    <kg-empty-state
      v-if="noQid"
      icon="message-circle"
      title="链接缺少题目参数"
      desc="请从题目解析页进入讨论，或去讨论广场看看大家在聊什么"
      cta-text="去讨论广场"
      @cta="goPlaza"
    />
    <kg-two-col v-else aside-first tablet>
      <template v-if="q" #aside>
        <!-- 题目摘要卡 -->
        <kg-card class="qcard">
          <view class="qtags">
            <kg-tag tone="module" :module="q.module">{{ modName(q.module) }}</kg-tag>
            <kg-tag v-if="q.is_real" tone="neutral">{{ [q.exam_year, q.exam_region, '真题'].filter(Boolean).join(' ') }}</kg-tag>
            <kg-tag v-if="q.attempt_count >= 5 && q.correct_ratio != null" tone="neutral">正确率 {{ q.correct_ratio }}%</kg-tag>
          </view>
          <text class="qtx q-text">{{ q.question }}</text>
          <view v-if="qImgs.length" class="q-imgs">
            <kg-fit-img v-for="(im, ii) in qImgs" :key="ii" :src="imgUrl(im)" mode="widthFix" class="optimg" @click="previewImgs(qImgs, ii)" />
          </view>
          <view v-if="q.options" class="q-opts">
            <view v-for="(v, k) in q.options" :key="k" class="q-opt-row">
              <text class="q-opt q-text" :class="{ ans: (q.answer || '').indexOf(k) !== -1 }">{{ k }}. {{ v }}</text>
              <kg-fit-img v-for="(im, ii) in oImgs(k)" :key="ii" :src="imgUrl(im)" mode="widthFix" class="optimg" @click="previewImgs(oImgs(k), ii)" />
            </view>
          </view>
          <text class="qans">正确答案 {{ q.answer }}</text>
        </kg-card>
      </template>
      <template #main>
        <!-- 排序 -->
        <view class="toolbar">
          <wd-segmented ref="seg" :value="sortLabel" :options="sortOpts" size="small" @change="onSortChange" />
          <text class="cnt">共 <text class="num">{{ total }}</text> 条</text>
          <view class="msg" role="button" aria-label="消息" @click="goInbox">
            <l-icon name="bell" :size="20" tone="ink-2" />
            <text class="msg-t">消息</text>
            <text v-if="inboxUnread" class="msg-badge num">{{ inboxUnread }}</text>
          </view>
        </view>

        <!-- 评论列表 -->
        <kg-skeleton v-if="loading" preset="lines" />
        <kg-empty-state
          v-else-if="loadErr"
          compact
          icon="wifi-off"
          :title="'加载失败：' + loadErr"
          cta-text="重试"
          @cta="load"
        />
        <kg-empty-state
          v-else-if="!items.length"
          compact
          icon="message-square"
          title="还没有讨论"
          desc="说说你的解法、避坑经验，帮到下一位考友"
        />
        <kg-card v-else class="cmlist" :padding="12">
          <view v-for="c in items" :key="c.id" class="cm">
            <view class="avatar" :class="'av-' + avatarTone(c.nickname)" aria-hidden="true">{{ c.nickname.slice(0, 1) }}</view>
            <view class="cm-body">
              <view class="cm-hd">
                <text class="nm">{{ c.nickname }}</text>
                <kg-tag v-if="c.likes >= 10" tone="warn">高赞</kg-tag>
                <text class="tm">{{ fmtTime(c.created_at) }}</text>
              </view>
              <text class="tx q-text">{{ c.content }}</text>
              <view class="ft">
                <view class="op up" :class="{ on: c.liked }" role="button" aria-label="点赞" @click="like(c)">
                  <l-icon :key="c.id + '-lk-' + (c.liked ? 1 : 0)" :class="{ 'kg-icon-pop': c.liked }" name="thumbs-up" :size="16" :tone="c.liked ? 'brand-text' : 'muted'" />
                  <text class="num">{{ c.likes || '赞' }}</text>
                </view>
                <text class="op" role="button" @click="startReply(c)">回复{{ c.replies.length ? ' ' + c.replies.length : '' }}</text>
                <text v-if="c.mine" class="op del" role="button" @click="removeOwn(c)">删除</text>
                <text v-else class="op" role="button" @click="report(c)">举报</text>
              </view>
              <view v-for="r in c.replies" :key="r.id" class="reply">
                <text class="rtx q-text"><text class="rnm">{{ r.nickname }}：</text>{{ r.content }}</text>
                <view class="rft">
                  <view class="op sm up" :class="{ on: r.liked }" role="button" aria-label="点赞" @click="like(r)">
                    <l-icon :key="r.id + '-lk-' + (r.liked ? 1 : 0)" :class="{ 'kg-icon-pop': r.liked }" name="thumbs-up" :size="16" :tone="r.liked ? 'brand-text' : 'muted'" />
                    <text class="num">{{ r.likes || '赞' }}</text>
                  </view>
                  <text class="op sm" role="button" @click="startReply(c, r)">回复</text>
                  <text v-if="r.mine" class="op sm del" role="button" @click="removeOwn(r, c)">删除</text>
                  <text v-else class="op sm" role="button" @click="report(r, c)">举报</text>
                </view>
              </view>
            </view>
          </view>
        </kg-card>

        <view class="pin">
          <l-icon name="info" :size="16" tone="brand-text" />
          <text class="pin-t">社区公约：讨论解题思路，不传播付费课程内容；违规内容将被删除。</text>
        </view>

        <!-- 输入栏 -->
        <kg-action-bar layout="input" class="ibar">
          <view class="ibar-in">
            <view v-if="replyTo" class="replying">
              <text class="replying-t">回复 {{ replyTo.nickname }}</text>
              <view class="rx" role="button" aria-label="取消回复" @click="replyTo = null"><l-icon name="x" :size="16" tone="muted" /></view>
            </view>
            <view class="inputrow">
              <textarea
                v-model="draft"
                class="ipt"
                :placeholder="logged ? '说说你的解法 / 吐槽这道题…' : '登录后参与讨论'"
                placeholder-style="color: var(--ink-4)"
                :maxlength="500"
                :focus="autoFocus"
                :auto-height="true"
                @focus="ensureLogin"
              />
              <kg-button variant="primary" size="lg" icon="send" :disabled="busy || !draft.trim()" :loading="busy" @click="submit">发布</kg-button>
            </view>
          </view>
        </kg-action-bar>
      </template>
    </kg-two-col>

    <kg-sheet v-model="reportOpen" title="选择举报原因">
      <view class="rpt-opts">
        <view v-for="reason in reportReasons" :key="reason" class="rpt-opt" role="button" @click="confirmReport(reason)">
          <text class="rpt-opt-t">{{ reason }}</text>
        </view>
      </view>
    </kg-sheet>

    <kg-confirm-sheet
      :model-value="!!delTarget"
      title="删除这条讨论？"
      desc="删除后将无法恢复"
      confirm-text="删除"
      danger
      :loading="delLoading"
      @confirm="confirmDeleteOwn"
      @cancel="delTarget = null"
    />
  </view>
</template>

<script>
import { fmtAgo } from '../../utils/fmt.js';
import { BASE_URL, deleteOwnComment, fetchCommentInbox, fetchComments, getToken, likeComment, postComment, reportComment, request } from '../../api/api.js';
import { optionImages, questionImages } from '../../utils/q-imgs.js';
import { MODULES, moduleLabel } from '../../utils/module-meta.js';
import { segResizeMixin } from '../../utils/seg-resize.js';
import { toastOk, toastInfo, toastErrFrom } from '../../utils/toast.js';

const SORT_OPTS = [
  { label: '最热', value: 'hot' },
  { label: '最新', value: 'new' },
];

const REPORT_REASONS = ['广告导流', '人身攻击', '违法违规', '色情低俗', '其他'];
const AV_TONES = ['warn', 'ok', 'brand', 'bad', 'info'];

export default {
  mixins: [segResizeMixin],
  data() {
    return {
      qid: null,
      noQid: false,
      q: null,
      items: [],
      total: 0,
      sort: 'hot',
      loading: true,
      loadErr: '',
      draft: '',
      busy: false,
      replyTo: null,
      logged: !!getToken(),
      autoFocus: false,
      inboxUnread: 0,
      reportReasons: REPORT_REASONS,
      reportOpen: false,
      reportTarget: null,
      delTarget: null,
      delLoading: false,
    };
  },
  computed: {
    sortOpts() {
      return SORT_OPTS.map((o) => o.label);
    },
    sortLabel() {
      return (SORT_OPTS.find((o) => o.value === this.sort) || SORT_OPTS[0]).label;
    },
    qImgs() {
      return questionImages(this.q);
    },
  },
  watch: {
    draft(v) {
      if (!this.qid) return;
      const k = 'dcDraft:' + this.qid;
      if (v) uni.setStorageSync(k, v);
      else uni.removeStorageSync(k);
    },
  },
  onShow() {
    this.syncLogged();
    this.loadInbox();
  },
  onLoad(opts) {
    const rawId = Number((opts && opts.qid) || 0);
    this.qid = Number.isInteger(rawId) && rawId > 0 ? rawId : 0;
    if (!this.qid) {
      this.noQid = true;
      this.loading = false;
      return;
    }
    this.draft = uni.getStorageSync('dcDraft:' + this.qid) || '';
    if (opts && opts.focus === '1') {
      this._wantFocus = true;
      setTimeout(() => this.focusCompose(), 300);
    }
    this.loadQuestion();
    this.load();
    this._onAuth = () => this.syncLogged();
    uni.$on('authChanged', this._onAuth);
  },
  onUnload() {
    if (this._onAuth) uni.$off('authChanged', this._onAuth);
  },
  methods: {
    modName(m) {
      return MODULES[m] ? moduleLabel(m) : m || '';
    },
    imgUrl(p) {
      if (!p) return '';
      return /^https?:/.test(p) ? p : (BASE_URL || (typeof location !== 'undefined' ? location.origin : '')) + p;
    },
    oImgs(k) {
      return optionImages(this.q, k);
    },
    previewImgs(list, idx = 0) {
      const urls = (list || []).map((p) => this.imgUrl(p)).filter(Boolean);
      if (urls.length) uni.previewImage({ current: idx, urls });
    },
    avatarTone(nm) {
      let h = 0;
      for (let i = 0; i < nm.length; i++) h = (h * 31 + nm.charCodeAt(i)) >>> 0;
      return AV_TONES[h % AV_TONES.length];
    },
    onSortChange(opt) {
      const o = SORT_OPTS.find((x) => x.label === (opt && opt.value));
      if (o) this.switchSort(o.value);
    },
    fmtTime(ts) {
      return fmtAgo(ts);
    },
    async loadQuestion() {
      try {
        const d = await request(`/api/question/${this.qid}`);
        this.q = d.item;
      } catch (e) { /* 摘要卡非关键 */ }
    },
    async load() {
      this.loading = true;
      this.loadErr = '';
      try {
        const d = await fetchComments(this.qid, this.sort);
        this.items = d.items;
        this.total = d.total;
      } catch (e) {
        this.loadErr = e.message || '网络异常';
        toastErrFrom(e, '加载讨论失败');
      }
      this.loading = false;
    },
    async loadInbox() {
      if (!this.logged) {
        this.inboxUnread = 0;
        return;
      }
      try {
        const d = await fetchCommentInbox();
        this.inboxUnread = d.unread || 0;
      } catch (e) { /* 非关键路径 */ }
    },
    goPlaza() {
      uni.reLaunch({ url: '/pkgA/social/plaza' });
    },
    goInbox() {
      if (!this.ensureLogin()) return;
      uni.navigateTo({ url: '/pkgA/social/inbox' });
    },
    switchSort(s) {
      if (this.sort === s) return;
      this.sort = s;
      this.load();
    },
    // 登录态以 token 为准：变化时重拉评论（登录后才有 mine/liked）；带着「抢首评」意图登录回来则接上聚焦
    syncLogged() {
      const l = !!getToken();
      if (l === this.logged) return;
      this.logged = l;
      if (this.qid) this.load();
      if (l && this._wantFocus) this.focusCompose();
    },
    // focus=1 落点：登录态直接聚焦输入框；游客弹登录门（与点输入框同一弹层），意图保留到登录回来
    focusCompose() {
      if (!this.ensureLogin()) return;
      this._wantFocus = false;
      this.autoFocus = true;
    },
    ensureLogin() {
      if (this.logged) return true;
      uni.showModal({
        title: '需要登录',
        content: '发言需登录账号，登录后即可参与讨论',
        confirmText: '去登录',
        success: (r) => {
          if (r.confirm) uni.navigateTo({ url: '/pkgA/user/login' });
        },
      });
      return false;
    },
    startReply(top, sub) {
      if (!this.ensureLogin()) return;
      this.replyTo = { id: top.id, nickname: (sub || top).nickname, subNick: sub ? sub.nickname : '' };
    },
    async submit() {
      const raw = this.draft.trim();
      if (!raw || this.busy) return;
      if (!this.ensureLogin()) return;
      const content = this.replyTo && this.replyTo.subNick && !raw.startsWith('@')
        ? `@${this.replyTo.subNick} ${raw}`
        : raw;
      this.busy = true;
      try {
        const d = await postComment(this.qid, content, this.replyTo && this.replyTo.id);
        this.draft = '';
        uni.removeStorageSync('dcDraft:' + this.qid);
        if (this.replyTo) {
          const top = this.items.find((c) => c.id === d.item.parent_id);
          if (top) top.replies.push(d.item);
          this.replyTo = null;
        } else {
          this.items.unshift({ ...d.item, replies: [] });
        }
        this.total += 1;
        toastOk('已发布');
      } catch (e) {
        toastErrFrom(e, '发布失败');
      }
      this.busy = false;
    },
    async like(c) {
      if (!this.ensureLogin()) return;
      try {
        const d = await likeComment(c.id);
        c.liked = d.liked;
        c.likes = d.likes;
      } catch (e) {
        toastErrFrom(e, '操作失败');
      }
    },
    report(c, parent) {
      if (!this.ensureLogin()) return;
      this.reportTarget = { c, parent };
      this.reportOpen = true;
    },
    async confirmReport(reason) {
      const t = this.reportTarget;
      this.reportOpen = false;
      this.reportTarget = null;
      if (!t || !t.c) return;
      try {
        const d = await reportComment(t.c.id, reason);
        if (d.hidden) {
          const dropN = t.parent ? 1 : 1 + ((t.c.replies && t.c.replies.length) || 0);
          if (t.parent) t.parent.replies = t.parent.replies.filter((x) => x.id !== t.c.id);
          else this.items = this.items.filter((x) => x.id !== t.c.id);
          this.total = Math.max(0, this.total - dropN);
        }
        toastInfo(d.already ? '你已举报过这条评论' : '已收到举报，我们会尽快处理');
      } catch (e) {
        toastErrFrom(e, '举报失败');
      }
    },
    removeOwn(c, parent) {
      this.delTarget = { c, parent };
    },
    async confirmDeleteOwn() {
      const t = this.delTarget;
      if (!t || !t.c || this.delLoading) return;
      this.delLoading = true;
      try {
        await deleteOwnComment(t.c.id);
        const dropN = t.parent ? 1 : 1 + ((t.c.replies && t.c.replies.length) || 0);
        if (t.parent) t.parent.replies = t.parent.replies.filter((x) => x.id !== t.c.id);
        else this.items = this.items.filter((x) => x.id !== t.c.id);
        this.total = Math.max(0, this.total - dropN);
        this.delTarget = null;
        toastOk('已删除');
      } catch (e) {
        toastErrFrom(e, '删除失败');
      } finally {
        this.delLoading = false;
      }
    },
  },
};
</script>

<style scoped>
.wrap { padding: var(--sp-16) var(--page-x) var(--sp-48); }
.wrap.has-bar { padding-bottom: calc(88px + env(safe-area-inset-bottom, 0px)); }
.qtags { display: flex; gap: var(--sp-8); margin-bottom: var(--sp-12); flex-wrap: wrap; }
.qtx { display: -webkit-box; font-size: var(--fs-sub); color: var(--ink-2); -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
.qans { display: block; font-size: var(--fs-caption); color: var(--ink-3); margin-top: var(--sp-8); }
.toolbar { display: flex; align-items: center; gap: var(--sp-12); margin-bottom: var(--sp-12); min-width: 0; }
.toolbar :deep(.wd-segmented) { flex: 1 1 0; min-width: 0; width: auto; }
.cnt { font-size: var(--fs-caption); color: var(--ink-3); margin-left: auto; white-space: nowrap; }
.msg { display: inline-flex; align-items: center; gap: var(--sp-4); min-height: var(--hit-min); padding: 0 var(--sp-8); border-radius: var(--r-sm); color: var(--ink-2); flex-shrink: 0; }
.q-imgs { display: flex; flex-direction: column; gap: var(--sp-8); margin-top: var(--sp-8); }
.q-opts { margin-top: var(--sp-8); display: flex; flex-direction: column; gap: var(--sp-4); }
.q-opt { display: block; font-size: var(--fs-sub); color: var(--ink-2); line-height: var(--lh-sub); }
.q-opt.ans { color: var(--ok-strong); font-weight: 600; }
.optimg { max-width: 100%; margin: var(--sp-4) var(--sp-8) 0 0; }
.msg-t { font-size: var(--fs-sub); }
.msg-badge { min-width: 18px; height: 18px; line-height: 18px; text-align: center; border-radius: var(--r-full); background: var(--bad); color: var(--on-brand); font-size: var(--fs-caption); padding: 0 var(--sp-4); box-sizing: border-box; }
.cm { display: flex; gap: var(--sp-12); padding: var(--sp-12) 0; border-bottom: 1px solid var(--line); }
.cm:last-child { border-bottom: none; }
.avatar { width: 32px; height: 32px; border-radius: var(--r-full); display: flex; align-items: center; justify-content: center; font-size: var(--fs-sub); font-weight: 600; flex-shrink: 0; }
.av-warn { background: var(--warn-soft); color: var(--warn); }
.av-ok { background: var(--ok-soft); color: var(--ok); }
.av-brand { background: var(--brand-soft); color: var(--brand-text); }
.av-bad { background: var(--bad-soft); color: var(--bad); }
.av-info { background: var(--info-soft); color: var(--info); }
.cm-body { flex: 1; min-width: 0; }
.cm-hd { display: flex; align-items: center; gap: var(--sp-8); flex-wrap: wrap; }
.nm { font-size: var(--fs-sub); font-weight: 600; color: var(--ink); }
.tm { font-size: var(--fs-caption); color: var(--ink-3); }
.tx { display: block; font-size: var(--fs-body); line-height: var(--lh-body); color: var(--ink); margin-top: var(--sp-4); white-space: pre-wrap; }
.ft { display: flex; gap: var(--sp-8); margin-top: var(--sp-4); align-items: center; flex-wrap: wrap; }
.op { display: inline-flex; align-items: center; gap: var(--sp-4); min-height: var(--hit-min); padding: 0 var(--sp-8); margin-left: calc(-1 * var(--sp-8)); border-radius: var(--r-sm); font-size: var(--fs-sub); color: var(--ink-3); }
.op + .op { margin-left: 0; }
.up.on { color: var(--brand-text); font-weight: 600; }
.op.sm { font-size: var(--fs-caption); }
.op.del { color: var(--bad); }
.reply { background: var(--fill); border-radius: var(--r-sm); padding: var(--sp-8) var(--sp-12); margin-top: var(--sp-8); }
.rtx { display: block; font-size: var(--fs-sub); line-height: var(--lh-sub); color: var(--ink-2); white-space: pre-wrap; }
.rnm { font-weight: 600; color: var(--ink); }
.rft { display: flex; gap: var(--sp-8); align-items: center; flex-wrap: wrap; }
.pin { display: flex; align-items: flex-start; gap: var(--sp-8); margin-top: var(--sp-16); border: 1px solid var(--brand-soft-2); background: var(--brand-soft); border-radius: var(--r-md); padding: var(--sp-12); }
.pin-t { font-size: var(--fs-caption); color: var(--brand-text); line-height: var(--lh-caption); }
.ibar-in { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--sp-8); }
.replying { display: flex; align-items: center; gap: var(--sp-8); }
.replying-t { font-size: var(--fs-caption); color: var(--ink-3); }
.rx { width: var(--hit-min); height: 40px; margin: -6px 0; display: flex; align-items: center; justify-content: center; border-radius: var(--r-sm); }
.inputrow { display: flex; gap: var(--sp-12); align-items: flex-end; }
.ipt { flex: 1; min-width: 0; min-height: var(--input-h); max-height: 120px; overflow-y: auto; border-radius: var(--r-lg); background: var(--fill); color: var(--ink); font-size: var(--fs-sub); line-height: 20px; padding: var(--sp-12) var(--sp-16); box-sizing: border-box; }
.rpt-opts { display: flex; flex-direction: column; }
.rpt-opt { display: flex; align-items: center; min-height: var(--hit-min); padding: var(--sp-8) var(--sp-4); border-bottom: 1px solid var(--line); cursor: pointer; transition: opacity var(--dur-instant) var(--ease-standard); }
.rpt-opt:last-child { border-bottom: none; }
.rpt-opt:active { opacity: 0.65; }
.rpt-opt-t { font-size: var(--fs-body); color: var(--ink); }

/* #ifdef H5 */
@media (min-width: 768px) {
  .wrap { max-width: 680px; margin: 0 auto; }
  .msg:hover, .op:hover, .rx:hover { cursor: pointer; }
  .ibar { max-width: 680px; margin: 0 auto; border: 1px solid var(--line); border-radius: var(--r-md) var(--r-md) 0 0; }
}
@media (min-width: 900px) {
  .wrap { max-width: 1064px !important; margin: 0 auto; }
  .wrap.has-bar { padding-bottom: var(--sp-24); }
  .ibar { max-width: none; margin-top: var(--sp-16); border: 1px solid var(--line); border-radius: var(--r-md); }
}
/* #endif */
</style>
