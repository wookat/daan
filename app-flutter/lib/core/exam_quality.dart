/// 试卷完整度判定、排序与模块构成外显（镜像 exam-paper-quality.js / exam-paper-mods.js）。
const _kExamMods = <(String, String)>[
  ('changshi', '常识'),
  ('yanyu', '言语'),
  ('shuliang', '数量'),
  ('panduan', '判断'),
  ('ziliao', '资料'),
];

class PaperQuality {
  const PaperQuality({
    required this.complete,
    required this.merged,
    required this.missingMods,
    required this.tagText,
    required this.tagTone,
  });

  final bool complete;
  final bool merged;
  final List<String> missingMods;
  final String tagText;
  /// '' | 'warn' | 'info'
  final String tagTone;
}

int _asInt(dynamic v) => v is num ? v.toInt() : int.tryParse('${v ?? ''}') ?? 0;

/// 完整卷口径：100 <= n <= 160，且当服务端返回了 mods 构成时五模块均 > 0。
PaperQuality paperCompleteness(Map<String, dynamic> p) {
  final n = _asInt(p['n'] ?? p['question_count']);
  final rawMods = p['mods'];
  final mods = rawMods is Map ? Map<String, dynamic>.from(rawMods) : null;
  final hasAnyMod = mods != null &&
      _kExamMods.any((m) => _asInt(mods[m.$1]) > 0);
  final missingMods = hasAnyMod
      ? [
          for (final m in _kExamMods)
            if (_asInt(mods[m.$1]) <= 0) m.$2,
        ]
      : <String>[];

  if (n > 160) {
    return PaperQuality(
      complete: false,
      merged: true,
      missingMods: missingMods,
      tagText: '合卷收录',
      tagTone: 'info',
    );
  }
  if (missingMods.isNotEmpty) {
    final missLabel = '缺${missingMods.join('/')}';
    return PaperQuality(
      complete: false,
      merged: false,
      missingMods: missingMods,
      tagText: n < 100 ? '$missLabel · 待补全' : missLabel,
      tagTone: 'warn',
    );
  }
  if (n < 100) {
    return const PaperQuality(
      complete: false,
      merged: false,
      missingMods: [],
      tagText: '题量待补全',
      tagTone: 'warn',
    );
  }
  return const PaperQuality(
    complete: true,
    merged: false,
    missingMods: [],
    tagText: '',
    tagTone: '',
  );
}

/// 同年份内优先排列完整真题卷（保持最新年份在前）。
List<Map<String, dynamic>> sortPapersCompleteFirst(
    List<Map<String, dynamic>> items) {
  final out = List<Map<String, dynamic>>.from(items);
  out.sort((a, b) {
    final ya = _asInt(a['year']);
    final yb = _asInt(b['year']);
    if (ya != yb) return yb.compareTo(ya);
    final ca = paperCompleteness(a).complete ? 1 : 0;
    final cb = paperCompleteness(b).complete ? 1 : 0;
    if (ca != cb) return cb.compareTo(ca);
    final na = _asInt(a['n'] ?? a['question_count']);
    final nb = _asInt(b['n'] ?? b['question_count']);
    if (na != nb) return nb.compareTo(na);
    return _asInt(b['id']).compareTo(_asInt(a['id']));
  });
  return out;
}

/// 卷卡模块构成文本：「常识 20 · 言语 40 · … · 缺资料」；无有效数据时返回空串。
String paperModsText(dynamic rawMods) {
  if (rawMods is! Map) return '';
  final have = <String>[];
  final miss = <String>[];
  for (final m in _kExamMods) {
    final n = _asInt(rawMods[m.$1]);
    if (n > 0) {
      have.add('${m.$2} $n');
    } else {
      miss.add(m.$2);
    }
  }
  if (have.isEmpty) return '';
  return have.join(' · ') + (miss.isNotEmpty ? ' · 缺${miss.join('/')}' : '');
}
