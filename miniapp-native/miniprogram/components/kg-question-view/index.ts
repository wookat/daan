// KgQuestionView：只读题目视图（题干 + 多配图 + 选项配图与判定标记 + 解析），供搜索详情 / 练习历史 / 按卷查看等复用。
import { imgUrl } from '../../utils/request';
import { formatDisplayStem, optionImages, questionImages, sanitizeTuDisplay } from '../../utils/q-imgs';

interface OptRow {
  k: string;
  v: string;
  imgs: string[];
  cls: string;
  isRight: boolean;
  isWrong: boolean;
}

function keySet(s: string): Set<string> {
  return new Set(
    String(s || '')
      .toUpperCase()
      .replace(/[^A-Z]/g, '')
      .split('')
      .filter(Boolean)
  );
}

Component({
  options: { styleIsolation: 'apply-shared' },
  properties: {
    module: { type: String, value: '' },
    question: { type: String, value: '' },
    image: { type: String, value: '' },
    images: { type: Array, value: [] },
    optionImgs: { type: Object, value: null as unknown as Record<string, string | string[]> },
    options: { type: Object, value: {} as Record<string, string> },
    answer: { type: String, value: '' },
    picked: { type: String, value: '' },
    explanation: { type: String, value: '' },
    hsExplanation: { type: String, value: '' },
    lawStatus: { type: String, value: '' },
    showExplanation: { type: Boolean, value: true },
    dense: { type: Boolean, value: false },
  },
  data: {
    displayQuestion: '',
    imgList: [] as string[],
    optList: [] as OptRow[],
    cleanExpl: '',
    cleanHsExpl: '',
    isDeprecatedLaw: false,
  },
  observers: {
    'question, module'(q: string, m: string) {
      this.setData({ displayQuestion: formatDisplayStem(q, m) });
    },
    'image, images'(image: string, images: string[]) {
      const list = questionImages({ image, images }).map((u) => imgUrl(u));
      this.setData({ imgList: list });
    },
    'options, optionImgs, answer, picked'(
      o: Record<string, string> | null,
      oi: Record<string, string | string[]> | null,
      answer: string,
      picked: string
    ) {
      const src = o && typeof o === 'object' ? o : {};
      const aSet = keySet(answer);
      const pSet = keySet(picked);
      this.setData({
        optList: Object.keys(src)
          .sort()
          .map((k) => {
            const up = k.toUpperCase();
            const isRight = aSet.has(up);
            const isWrong = pSet.has(up) && !isRight;
            const imgs = optionImages({ option_imgs: oi }, k).map((u) => imgUrl(u));
            return {
              k,
              v: src[k],
              imgs,
              cls: isRight ? 'right' : isWrong ? 'wrong' : '',
              isRight,
              isWrong,
            };
          }),
      });
    },
    explanation(e: string) {
      this.setData({ cleanExpl: sanitizeTuDisplay(e) });
    },
    hsExplanation(e: string) {
      this.setData({ cleanHsExpl: sanitizeTuDisplay(e) });
    },
    lawStatus(s: string) {
      this.setData({ isDeprecatedLaw: s === 'deprecated' });
    },
  },
  methods: {
    onPreviewQImg(e: WechatMiniprogram.TouchEvent) {
      const idx = Number(e.currentTarget.dataset.idx) || 0;
      const urls = this.data.imgList;
      if (urls.length) wx.previewImage({ current: urls[idx] || urls[0], urls });
    },
    onPreviewOptImg(e: WechatMiniprogram.TouchEvent) {
      const url = String(e.currentTarget.dataset.url || '');
      if (url) wx.previewImage({ current: url, urls: [url] });
    },
  },
});
