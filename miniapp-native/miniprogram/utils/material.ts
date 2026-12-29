// 资料分析题面切分：材料 + 「问题：」小题干（对齐 H5 utils/material.js 与后端 db._material_key 语义）

export interface SplitMaterialResult {
  material: string;
  stem: string;
  key: string;
}

export function splitMaterial(text: string | null | undefined, hasMatHash?: string | boolean | null): SplitMaterialResult | null {
  let t = String(text || '');
  let pre = '';
  const mk = t.indexOf('【资料】');
  if (mk !== -1) {
    pre = t.slice(0, mk + 4);
    t = t.slice(mk + 4);
  }
  const m = t.match(/问题\s*[：:]/);
  if (m && m.index != null) {
    const material = t.slice(0, m.index);
    const stem = t.slice(m.index);
    const key = material.replace(/\s+/g, '');
    if (key.length < 120) return null;
    return { material: pre + material, stem, key: key.slice(0, 400) };
  }
  if (hasMatHash || /^[（(]材料/.test(t)) {
    const i = t.lastIndexOf('\n');
    if (i > 0) {
      const material = t.slice(0, i);
      const stem = t.slice(i + 1);
      const key = material.replace(/\s+/g, '');
      if (key.length >= 120 && stem.trim()) {
        return { material: pre + material, stem, key: key.slice(0, 400) };
      }
    }
  }
  return null;
}

export function sameMaterial(
  a: string | null | undefined,
  b: string | null | undefined,
  ha?: string | null,
  hb?: string | null
): boolean {
  if (ha && hb) return ha === hb;
  const sa = splitMaterial(a);
  const sb = splitMaterial(b);
  return !!(sa && sb && sa.key === sb.key);
}
