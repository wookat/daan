// KgOptionGroup 小程序版：单选/多选选项组（刷题 / 模考 / 报告回顾共用）
// 状态：选中 sel；判分揭示 revealed → right/wrong/dim；排除干扰项 excl（长按切换，未作答时呈现）
// 支持选项配图（imgs）与暗黑模式浅底画布（--on-brand）
// 事件：pick{key} / excl{key}
export interface OptionItem {
  k: string;
  v: string;
  imgs?: string[];
}

interface OptionView extends OptionItem {
  imgs: string[];
  cls: string;
  checked: boolean;
  isRight: boolean;
  isWrong: boolean;
  isExcl: boolean;
}

function parseKeys(val: string | string[] | null | undefined): Set<string> {
  const out = new Set<string>();
  if (Array.isArray(val)) {
    val.forEach((x) => {
      String(x || '')
        .toUpperCase()
        .replace(/[^A-Z]/g, '')
        .split('')
        .forEach((c) => c && out.add(c));
    });
    return out;
  }
  String(val || '')
    .toUpperCase()
    .replace(/[^A-Z]/g, '')
    .split('')
    .forEach((c) => c && out.add(c));
  return out;
}

function buildViews(
  options: OptionItem[],
  picked: string,
  pickedList: string[],
  answer: string,
  revealed: boolean,
  excl: string[]
): OptionView[] {
  const ex = Array.isArray(excl) ? excl : [];
  const pSet = Array.isArray(pickedList) && pickedList.length ? parseKeys(pickedList) : parseKeys(picked);
  const aSet = parseKeys(answer);
  const hasAnyPick = pSet.size > 0;
  return (options || []).map((o) => {
    const k = String(o.k || '').toUpperCase();
    const isPicked = pSet.has(k);
    const isAns = aSet.has(k);
    const isExcl = !revealed && !hasAnyPick && ex.includes(o.k);
    let cls = '';
    if (revealed) {
      if (isAns) cls = 'right';
      else if (isPicked) cls = 'wrong';
      else cls = 'dim';
    } else if (isPicked) cls = 'sel';
    else if (isExcl) cls = 'excl';
    return {
      ...o,
      imgs: Array.isArray(o.imgs) ? o.imgs.filter(Boolean) : [],
      cls,
      checked: isPicked,
      isRight: revealed && isAns,
      isWrong: revealed && isPicked && !isAns,
      isExcl,
    };
  });
}

Component({
  properties: {
    options: { type: Array, value: [] },
    picked: { type: String, value: '' },
    pickedList: { type: Array, value: [] },
    answer: { type: String, value: '' },
    revealed: { type: Boolean, value: false },
    disabled: { type: Boolean, value: false },
    multiple: { type: Boolean, value: false },
    /** 允许长按排除干扰项（模考/练习） */
    exclusive: { type: Boolean, value: false },
    excl: { type: Array, value: [] },
    /** 选项正文字号（px，0 = 跟随 --fs-body） */
    fontSize: { type: Number, value: 0 },
  },
  data: { views: [] as OptionView[] },
  observers: {
    'options, picked, pickedList, answer, revealed, excl'(
      options: OptionItem[],
      picked: string,
      pickedList: string[],
      answer: string,
      revealed: boolean,
      excl: string[]
    ) {
      this.setData({ views: buildViews(options, picked, pickedList, answer, revealed, excl) });
    },
  },
  methods: {
    onPick(e: WechatMiniprogram.TouchEvent) {
      if (this.data.disabled || this.data.revealed) return;
      this.triggerEvent('pick', { key: String(e.currentTarget.dataset.key) });
    },
    onLong(e: WechatMiniprogram.TouchEvent) {
      if (!this.data.exclusive || this.data.disabled || this.data.revealed) return;
      this.triggerEvent('excl', { key: String(e.currentTarget.dataset.key) });
    },
    onPreviewImg(e: WechatMiniprogram.TouchEvent) {
      const url = String(e.currentTarget.dataset.url || '');
      const key = String(e.currentTarget.dataset.key || '');
      const target = this.data.views.find((x) => x.k === key);
      const urls = target && target.imgs.length ? target.imgs : url ? [url] : [];
      if (urls.length) {
        wx.previewImage({ current: url || urls[0], urls });
      }
    },
  },
});
