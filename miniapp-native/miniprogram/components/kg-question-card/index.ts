// KgQuestionCard 小程序版：题卡（题头 序号/模块/多选标签/来源 + 折叠材料 + 旧法提示 + 题干 + 多配图 + 选项 slot + 尾部 slot）
// 事件：mark（点击标记）
import { moduleLabel } from '../../utils/module-meta';
import { formatDisplayStem } from '../../utils/q-imgs';

function mergeImgs(images: unknown, image: string): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  const push = (v: unknown) => {
    const s = typeof v === 'string' ? v.trim() : '';
    if (s && !seen.has(s)) {
      seen.add(s);
      out.push(s);
    }
  };
  if (Array.isArray(images)) images.forEach(push);
  push(image);
  return out;
}

Component({
  options: { multipleSlots: true },
  properties: {
    /** 1-based 题号 */
    index: { type: Number, value: 0 },
    total: { type: Number, value: 0 },
    module: { type: String, value: '' },
    submodule: { type: String, value: '' },
    /** 来源/年份地区等小字 */
    meta: { type: String, value: '' },
    material: { type: String, value: '' },
    question: { type: String, value: '' },
    image: { type: String, value: '' },
    images: { type: Array, value: [] },
    /** 保留属性兼容旧调用方，卡片不再喧宾夺主展示图源 */
    imageCredit: { type: String, value: '' },
    multiple: { type: Boolean, value: false },
    lawStatus: { type: String, value: '' },
    /** 是否显示标记按钮（模考） */
    markable: { type: Boolean, value: false },
    marked: { type: Boolean, value: false },
    /** 题干字号（px，0 = 跟随 --fs-body） */
    fontSize: { type: Number, value: 0 },
    variant: { type: String, value: 'raised' },
  },
  data: {
    modName: '',
    displayQuestion: '',
    imgList: [] as string[],
    matOpen: true,
    isDeprecatedLaw: false,
  },
  observers: {
    module(m: string) {
      this.setData({ modName: m ? moduleLabel(m) : '' });
    },
    'question, module'(q: string, m: string) {
      this.setData({ displayQuestion: formatDisplayStem(q, m) });
    },
    'images, image'(images: unknown, image: string) {
      this.setData({ imgList: mergeImgs(images, image) });
    },
    material() {
      this.setData({ matOpen: true });
    },
    lawStatus(s: string) {
      this.setData({ isDeprecatedLaw: s === 'deprecated' });
    },
  },
  methods: {
    onMark() {
      this.triggerEvent('mark');
    },
    onToggleMat() {
      this.setData({ matOpen: !this.data.matOpen });
    },
    onPreview(e: WechatMiniprogram.TouchEvent) {
      const idx = Number(e.currentTarget.dataset.idx) || 0;
      const urls = this.data.imgList;
      if (urls.length) {
        wx.previewImage({ current: urls[idx] || urls[0], urls });
      }
    },
  },
});
