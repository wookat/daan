import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../core/api.dart';
import '../core/exam_quality.dart';
import '../theme.dart';
import '../widgets/export_sheet.dart';

/// 真题卷库：迷你模考置顶 + 真题卷/模考大赛切换 + 完整卷筛选与缺模块标识 +
/// 地区/年份/作答状态筛选 + 按卷练习/导出 PDF/历史成绩。
class ExamListPage extends StatefulWidget {
  const ExamListPage({super.key});

  @override
  State<ExamListPage> createState() => _ExamListPageState();
}

class _ExamListPageState extends State<ExamListPage> {
  List<Map<String, dynamic>> items = [];
  List<int> years = [];
  List<String> regions = [];
  String kind = 'zhenti'; // zhenti | mokao
  String statusFilter = ''; // '' | 'todo' | 'done'
  bool onlyComplete = false;
  int? year;
  String? region;
  List<dynamic> attempts = [];
  bool loading = true;
  String? error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final results = await Future.wait([
        Api.examPapers(kind: kind, year: year, region: region),
        Api.examAttempts(limit: 10).catchError((_) => const <dynamic>[]),
      ]);
      final d = results[0] as Map<String, dynamic>;
      final filters = Map<String, dynamic>.from(d['filters'] ?? {});
      final rawItems = (d['items'] as List<dynamic>? ?? [])
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();
      setState(() {
        items = sortPapersCompleteFirst(rawItems);
        years = (filters['years'] as List<dynamic>? ?? [])
            .map((e) =>
                e is Map ? int.tryParse('${e['y']}') ?? 0 : int.tryParse('$e') ?? 0)
            .where((e) => e > 0)
            .toList();
        regions = (filters['regions'] as List<dynamic>? ?? [])
            .map((e) => e is Map ? '${e['r'] ?? ''}' : e.toString())
            .where((e) => e.isNotEmpty)
            .toList();
        attempts = results[1] as List<dynamic>;
        loading = false;
      });
    } catch (e) {
      setState(() {
        loading = false;
        error = Api.errMsg(e);
      });
    }
  }

  List<Map<String, dynamic>> get _shown {
    return items.where((p) {
      if (onlyComplete && !paperCompleteness(p).complete) return false;
      final done = p['best_score'] != null;
      if (statusFilter == 'todo' && done) return false;
      if (statusFilter == 'done' && !done) return false;
      return true;
    }).toList();
  }

  int get _completeCount =>
      items.where((p) => paperCompleteness(p).complete).length;

  int get _doneCount => items.where((p) => p['best_score'] != null).length;

  Future<void> _openExam({int? paperId, bool mini = false}) async {
    HapticFeedback.selectionClick();
    final q = mini ? 'mini=1' : 'paper_id=$paperId';
    await context.push('/exam/run?$q');
    _load();
  }

  void _openPaperMenu(Map<String, dynamic> p) {
    final psource = (p['psource'] ?? '').toString();
    final bestAttemptId = p['best_attempt_id'];
    final title = (p['title'] ?? '真题卷').toString();
    showModalBottomSheet<void>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Text(title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                      fontSize: 15, fontWeight: FontWeight.w700)),
            ),
            ListTile(
              leading: const Icon(LucideIcons.play, size: 19, color: KgColors.brand),
              title: const Text('开始计时模考'),
              onTap: () {
                Navigator.pop(c);
                _openExam(paperId: (p['id'] as num).toInt());
              },
            ),
            if (psource.isNotEmpty)
              ListTile(
                leading: const Icon(LucideIcons.pencil, size: 19),
                title: const Text('按卷练习（不计时）'),
                subtitle: const Text('逐题即判即看解析，适合精刷真题'),
                onTap: () {
                  Navigator.pop(c);
                  context.push(
                    '/practice?mode=paper&source=${Uri.encodeComponent(psource)}'
                    '&title=${Uri.encodeComponent(title)}',
                  );
                },
              ),
            if (bestAttemptId is num)
              ListTile(
                leading: const Icon(LucideIcons.barChart2, size: 19),
                title: const Text('查看最好成绩报告'),
                onTap: () {
                  Navigator.pop(c);
                  context.push('/exam/report/${bestAttemptId.toInt()}');
                },
              ),
            if (psource.isNotEmpty)
              ListTile(
                leading: const Icon(LucideIcons.fileDown, size: 19),
                title: const Text('导出 PDF 打印刷题'),
                onTap: () async {
                  Navigator.pop(c);
                  try {
                    final qs = await Api.paperQuestions(psource);
                    final ids = [
                      for (final q in qs)
                        if (q is Map && q['id'] is num) (q['id'] as num).toInt(),
                    ];
                    if (!mounted || ids.isEmpty) return;
                    showExportSheet(context, title: title, questionIds: ids);
                  } catch (e) {
                    if (mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(content: Text('获取试卷失败：${Api.errMsg(e)}')));
                    }
                  }
                },
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  void _pickYear() {
    showModalBottomSheet(
      context: context,
      builder: (c) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          children: [
            ListTile(
              title: const Text('全部年份'),
              trailing: year == null
                  ? const Icon(LucideIcons.check, color: KgColors.brand)
                  : null,
              onTap: () {
                Navigator.pop(c);
                setState(() => year = null);
                _load();
              },
            ),
            for (final y in years)
              ListTile(
                title: Text('$y 年'),
                trailing: y == year
                    ? const Icon(LucideIcons.check, color: KgColors.brand)
                    : null,
                onTap: () {
                  Navigator.pop(c);
                  setState(() => year = y);
                  _load();
                },
              ),
          ],
        ),
      ),
    );
  }

  void _showHistory() {
    final kg = context.kg;
    showModalBottomSheet(
      context: context,
      builder: (c) => SafeArea(
        child: attempts.isEmpty
            ? SizedBox(
                height: 180,
                child: Center(
                    child: Text('还没有模考记录', style: TextStyle(color: kg.t3))))
            : ListView.builder(
                shrinkWrap: true,
                itemCount: attempts.length,
                itemBuilder: (context, i) {
                  final a = Map<String, dynamic>.from(attempts[i]);
                  final score = a['score'];
                  return ListTile(
                    leading: const Icon(LucideIcons.fileBarChart,
                        color: KgColors.brand),
                    title: Text((a['title'] ?? '模考').toString(),
                        maxLines: 1, overflow: TextOverflow.ellipsis),
                    subtitle: Text(_fmtTime(a['submitted_at']),
                        style: TextStyle(fontSize: 12, color: kg.t3)),
                    trailing: Text('$score 分',
                        style: TextStyle(
                            color: kg.brandText,
                            fontWeight: FontWeight.w700,
                            fontSize: 15)),
                    onTap: () {
                      Navigator.pop(c);
                      context.push('/exam/report/${a['id']}');
                    },
                  );
                },
              ),
      ),
    );
  }

  String _fmtTime(dynamic ts) {
    if (ts is! num || ts <= 0) return '';
    final d = DateTime.fromMillisecondsSinceEpoch((ts * 1000).toInt());
    return '${d.month}/${d.day} ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final kg = context.kg;
    final shown = _shown;
    return Scaffold(
      appBar: AppBar(
        title: const Text('真题卷库'),
        actions: [
          IconButton(
            tooltip: '历史成绩',
            onPressed: _showHistory,
            icon: const Icon(LucideIcons.history, size: 20),
          ),
        ],
      ),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : error != null
              ? Center(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Text(error!, style: TextStyle(color: kg.t3)),
                      const SizedBox(height: 12),
                      FilledButton(
                          style: FilledButton.styleFrom(
                              minimumSize: const Size(160, 44)),
                          onPressed: _load,
                          child: const Text('重试')),
                    ],
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      _miniCard(kg),
                      if (items.isNotEmpty) ...[
                        const SizedBox(height: 12),
                        _progressBar(kg),
                      ],
                      const SizedBox(height: 12),
                      _kindBar(kg),
                      const SizedBox(height: 10),
                      _statusAndCompleteRow(kg),
                      const SizedBox(height: 10),
                      _filters(kg),
                      const SizedBox(height: 12),
                      if (shown.isEmpty)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 48),
                          child: Column(
                            children: [
                              Text('暂无符合条件的真题卷',
                                  style: TextStyle(color: kg.t3, fontSize: 13.5)),
                              if (year != null ||
                                  region != null ||
                                  statusFilter.isNotEmpty ||
                                  onlyComplete) ...[
                                const SizedBox(height: 10),
                                TextButton(
                                  onPressed: () {
                                    setState(() {
                                      year = null;
                                      region = null;
                                      statusFilter = '';
                                      onlyComplete = false;
                                    });
                                    _load();
                                  },
                                  child: const Text('清除全部筛选'),
                                ),
                              ],
                            ],
                          ),
                        )
                      else
                        for (final it in shown) _paperCard(it, kg),
                    ],
                  ),
                ),
    );
  }

  Widget _miniCard(KgSemantic kg) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: kg.warningBg,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: kg.warningLine),
      ),
      child: Row(
        children: [
          Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(
              color: KgColors.warning.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(11),
            ),
            child: const Icon(LucideIcons.zap, color: KgColors.warning, size: 22),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('迷你模考',
                    style: TextStyle(
                        fontSize: 15, fontWeight: FontWeight.w700, color: kg.t1)),
                const SizedBox(height: 2),
                Text('30 题 · 30 分钟 · 随机组卷，即刻开考',
                    style: TextStyle(fontSize: 12, color: kg.t3)),
              ],
            ),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
                minimumSize: const Size(0, 38),
                padding: const EdgeInsets.symmetric(horizontal: 18)),
            onPressed: () => _openExam(mini: true),
            child: const Text('开始', style: TextStyle(fontSize: 14)),
          ),
        ],
      ),
    );
  }

  Widget _progressBar(KgSemantic kg) {
    final pct = items.isEmpty ? 0.0 : _doneCount / items.length;
    return Column(
      children: [
        Row(
          children: [
            Text(
              _doneCount == items.length
                  ? '当前筛选已全部刷完'
                  : '已考 $_doneCount/${items.length} 卷',
              style: TextStyle(fontSize: 12, color: kg.t3),
            ),
            const Spacer(),
            Text('${(pct * 100).round()}%',
                style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: kg.brandText,
                    fontFeatures: const [FontFeature.tabularFigures()])),
          ],
        ),
        const SizedBox(height: 6),
        ClipRRect(
          borderRadius: BorderRadius.circular(999),
          child: LinearProgressIndicator(
            value: pct,
            minHeight: 5,
            backgroundColor: kg.fill,
          ),
        ),
      ],
    );
  }

  Widget _kindBar(KgSemantic kg) {
    return Row(
      children: [
        Expanded(
          child: SegmentedButton<String>(
            showSelectedIcon: false,
            style: ButtonStyle(
              backgroundColor: WidgetStateProperty.resolveWith((s) =>
                  s.contains(WidgetState.selected) ? kg.brandBg : kg.surface),
              foregroundColor: WidgetStateProperty.resolveWith((s) =>
                  s.contains(WidgetState.selected) ? kg.brandText : kg.t2),
              side: WidgetStatePropertyAll(BorderSide(color: kg.border)),
              textStyle: const WidgetStatePropertyAll(
                TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
              ),
              shape: WidgetStatePropertyAll(
                RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              ),
            ),
            segments: const [
              ButtonSegment(value: 'zhenti', label: Text('历年真题卷')),
              ButtonSegment(value: 'mokao', label: Text('模考大赛卷')),
            ],
            selected: {kind},
            onSelectionChanged: (v) {
              HapticFeedback.selectionClick();
              setState(() {
                kind = v.first;
                year = null;
                region = null;
              });
              _load();
            },
          ),
        ),
      ],
    );
  }

  Widget _statusAndCompleteRow(KgSemantic kg) {
    final showComp = _completeCount > 0 && _completeCount < items.length;
    return Row(
      children: [
        _chip('全部', statusFilter == '', () => setState(() => statusFilter = ''), kg),
        const SizedBox(width: 6),
        _chip('没考过', statusFilter == 'todo',
            () => setState(() => statusFilter = 'todo'), kg),
        const SizedBox(width: 6),
        _chip('考过的', statusFilter == 'done',
            () => setState(() => statusFilter = 'done'), kg),
        const Spacer(),
        if (showComp)
          _chip(
            '只看完整卷 ($_completeCount)',
            onlyComplete,
            () {
              HapticFeedback.selectionClick();
              setState(() => onlyComplete = !onlyComplete);
            },
            kg,
          ),
      ],
    );
  }

  Widget _filters(KgSemantic kg) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [
          _chip(year == null ? '全部年份 ▾' : '$year 年 ▾', year != null, _pickYear, kg),
          const SizedBox(width: 8),
          _chip('全部地区', region == null, () {
            setState(() => region = null);
            _load();
          }, kg),
          for (final r in regions) ...[
            const SizedBox(width: 8),
            _chip(r, region == r, () {
              setState(() => region = r);
              _load();
            }, kg),
          ],
        ],
      ),
    );
  }

  Widget _chip(String label, bool on, VoidCallback onTap, KgSemantic kg) {
    return InkWell(
      borderRadius: BorderRadius.circular(999),
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: AnimatedContainer(
        duration: KgMotion.fast,
        curve: KgMotion.standard,
        height: 30,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: on ? kg.brandBg : kg.fill,
          borderRadius: BorderRadius.circular(999),
          border: on ? Border.all(color: KgColors.brand.withValues(alpha: 0.35)) : null,
        ),
        child: Text(label,
            style: TextStyle(
                fontSize: 12,
                color: on ? kg.brandText : kg.t2,
                fontWeight: on ? FontWeight.w600 : FontWeight.w400)),
      ),
    );
  }

  Widget _paperCard(Map<String, dynamic> p, KgSemantic kg) {
    final n = p['n'] ?? p['question_count'] ?? '';
    final dur = p['duration_min'] ?? '';
    final best = p['best_score'];
    final takers = p['takers'] is num ? (p['takers'] as num).toInt() : 0;
    final avgScore = p['avg_score'];
    final quality = paperCompleteness(p);
    final modsStr = paperModsText(p['mods']);
    final pYear = p['year'];
    final pRegion = (p['region'] ?? '').toString();

    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: () => _openExam(paperId: (p['id'] as num).toInt()),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 14, 10, 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: kg.brandBg,
                  borderRadius: BorderRadius.circular(11),
                ),
                child: const Icon(LucideIcons.fileText,
                    size: 19, color: KgColors.brand),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text((p['title'] ?? '').toString(),
                        style: TextStyle(
                            fontSize: 14.5,
                            fontWeight: FontWeight.w600,
                            color: kg.t1,
                            height: 1.35)),
                    if (modsStr.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      Text(modsStr,
                          style: TextStyle(fontSize: 11.5, color: kg.t3)),
                    ],
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        if (pYear != null)
                          _miniTag('$pYear 年', kg.fill, kg.t2),
                        if (pRegion.isNotEmpty)
                          _miniTag(pRegion, kg.fill, kg.t2),
                        Text(
                          '$n 题 · $dur 分钟${takers > 0 ? ' · $takers 人考过${avgScore != null ? ' · 均分 $avgScore' : ''}' : ''}',
                          style: TextStyle(fontSize: 11.5, color: kg.t3),
                        ),
                        if (quality.tagText.isNotEmpty)
                          _miniTag(
                            quality.tagText,
                            quality.tagTone == 'info' ? kg.infoBg : kg.warningBg,
                            quality.tagTone == 'info'
                                ? KgColors.info
                                : KgColors.warning,
                          ),
                      ],
                    ),
                    if (best != null) ...[
                      const SizedBox(height: 6),
                      _miniTag('最高 $best 分', kg.successBg, KgColors.success),
                    ],
                  ],
                ),
              ),
              IconButton(
                tooltip: '更多操作',
                onPressed: () => _openPaperMenu(p),
                icon: Icon(LucideIcons.moreVertical, size: 18, color: kg.t3),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _miniTag(String text, Color bg, Color fg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(5),
      ),
      child: Text(text,
          style: TextStyle(
              fontSize: 10.5, fontWeight: FontWeight.w600, color: fg)),
    );
  }
}
