/// 资料分析题面切分：材料 + 「问题：」小题干（镜像 frontend-uni/src/utils/material.js）。
/// xt 导入格式为 `（材料 N）材料\n题干` 或无编号 `材料\n题干`，
/// 以 material_hash 存在/（材料前缀判定含材料，取最后一个换行符作材料|题干边界。
class MaterialSplit {
  const MaterialSplit({
    required this.material,
    required this.stem,
    required this.key,
  });

  final String material;
  final String stem;
  final String key;
}

final _questionAnchorRe = RegExp(r'问题\s*[：:]');
final _materialPrefixRe = RegExp(r'^[（(]材料');
final _wsRe = RegExp(r'\s+');

MaterialSplit? splitMaterial(String? text, {bool hasMatHash = false}) {
  var t = text ?? '';
  if (t.isEmpty) return null;
  var pre = '';
  final mk = t.indexOf('【资料】');
  if (mk != -1) {
    pre = t.substring(0, mk + 4);
    t = t.substring(mk + 4);
  }
  for (final m in _questionAnchorRe.allMatches(t)) {
    final material = t.substring(0, m.start);
    final stem = t.substring(m.start);
    final key = material.replaceAll(_wsRe, '');
    if (key.length >= 120) {
      return MaterialSplit(
        material: '$pre$material',
        stem: stem,
        key: key.length > 400 ? key.substring(0, 400) : key,
      );
    }
  }
  if (hasMatHash || _materialPrefixRe.hasMatch(t)) {
    final i = t.lastIndexOf('\n');
    if (i > 0) {
      final material = t.substring(0, i);
      final stem = t.substring(i + 1);
      final key = material.replaceAll(_wsRe, '');
      if (key.length >= 120 && stem.trim().isNotEmpty) {
        return MaterialSplit(
          material: '$pre$material',
          stem: stem,
          key: key.length > 400 ? key.substring(0, 400) : key,
        );
      }
    }
  }
  return null;
}

bool sameMaterial(String? a, String? b, {String? ha, String? hb}) {
  if (ha != null && ha.isNotEmpty && hb != null && hb.isNotEmpty) {
    return ha == hb;
  }
  final sa = splitMaterial(a);
  final sb = splitMaterial(b);
  return sa != null && sb != null && sa.key == sb.key;
}
