import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../core/api.dart';
import '../core/offline.dart';
import '../core/providers.dart';
import '../core/storage.dart';
import '../theme.dart';
import '../widgets/predict_card.dart';
import 'home_page.dart';

/// 个人中心：账号卡 + 三项统计 + 能力预测分卡 + 学习/偏好设置/其他分组，
/// 对照 frontend-uni/src/pages/profile/profile.vue 与 docs/design-v3/profile.html。
class ProfilePage extends ConsumerStatefulWidget {
  const ProfilePage({super.key});

  @override
  ConsumerState<ProfilePage> createState() => _ProfilePageState();
}

class _ProfilePageState extends ConsumerState<ProfilePage> {
  int totalDone = 0;
  int streak = 0;
  int? mistakeN;
  Map<String, dynamic>? badgeInfo;
  Map<String, dynamic>? profile;
  Map<String, dynamic>? announce;
  int fontLv = Store.instance.fontLv;
  bool sfxOn = Store.instance.sfxOn;

  static const _fontLabels = ['小', '标准', '大', '特大'];

  @override
  void initState() {
    super.initState();
    _loadRemote();
  }

  Future<void> _loadRemote() async {
    await Future.wait([
      Api.checkinSummary().then((d) {
        if (mounted) {
          setState(() {
            totalDone = (d['total'] as num?)?.toInt() ?? 0;
            streak = (d['streak'] as num?)?.toInt() ?? 0;
          });
        }
      }).catchError((_) {}),
      Api.checkinBadges().then((b) {
        if (mounted) setState(() => badgeInfo = b);
      }).catchError((_) {}),
      Api.mistakes().then((items) {
        if (mounted) setState(() => mistakeN = items.length);
      }).catchError((_) {}),
      Api.profile().then((p) {
        if (mounted && p != null) setState(() => profile = p);
      }).catchError((_) {}),
      Api.announcement().then((a) {
        if (mounted) setState(() => announce = a);
      }).catchError((_) {}),
    ]);
  }

  String _maskAccount(String raw) {
    final p = raw.trim();
    if (p.isEmpty) return '已登录 · 数据同步中';
    if (p.contains('*') || p.contains('@')) return p;
    return p.length >= 7
        ? '${p.substring(0, 3)}****${p.substring(p.length - 4)}'
        : p;
  }

  String get _profileSummary {
    final p = profile;
    if (p == null) return '未制定';
    final t = (p['exam_type'] ?? '').toString();
    final d = (p['exam_date'] ?? '').toString();
    return '$t${d.isNotEmpty ? ' · $d' : ''}';
  }

  @override
  Widget build(BuildContext context) {
    final user = ref.watch(authProvider);
    final goal = ref.watch(dailyGoalProvider);
    final themeMode = ref.watch(themeModeProvider);
    final remindOn = Store.instance.remindOn;
    final remindTime = Store.instance.remindTime;
    final offlineN = Offline.listPacks().length;

    return Scaffold(
      appBar: AppBar(title: const Text('我的')),
      body: RefreshIndicator(
        onRefresh: _loadRemote,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
          // 账号卡
          Card(
            child: ListTile(
              contentPadding:
                  const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              leading: Container(
                width: 48,
                height: 48,
                decoration: const BoxDecoration(
                    gradient: kBrandGradient, shape: BoxShape.circle),
                alignment: Alignment.center,
                child: user != null
                    ? Text(
                        (user['nickname'] ?? '考').toString().substring(0, 1),
                        style: const TextStyle(
                            color: Colors.white,
                            fontSize: 18,
                            fontWeight: FontWeight.w800))
                    : const Icon(LucideIcons.user, color: Colors.white),
              ),
              title: Text(
                user != null ? (user['nickname'] ?? '考友').toString() : '未登录',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                user != null
                    ? _maskAccount((user['phone'] ?? '').toString())
                    : '登录后多设备同步做题记录',
                style: TextStyle(fontSize: 12, color: context.kg.t3),
              ),
              trailing: user == null
                  ? FilledButton(
                      style: FilledButton.styleFrom(
                          minimumSize: const Size(88, 38),
                          padding: const EdgeInsets.symmetric(horizontal: 16)),
                      onPressed: () => context.push('/login'),
                      child: const Text('登录'),
                    )
                  : Icon(LucideIcons.chevronRight,
                      size: 18, color: context.kg.t4),
            ),
          ),
          const SizedBox(height: 12),
          // 三项统计
          Row(
            children: [
              _stat('$totalDone', '累计做题', () => context.go('/stats')),
              const SizedBox(width: 10),
              _stat(mistakeN == null ? '—' : '$mistakeN', '错题本',
                  () => context.go('/book')),
              const SizedBox(width: 10),
              _stat('$streak', '连续打卡', () => context.push('/poster')),
            ],
          ),
          if (badgeInfo != null) ...[
            const SizedBox(height: 12),
            _badgeWall(),
          ],
          const SizedBox(height: 12),
          // 能力预测分卡
          const PredictCard(),
          if (announce != null) ...[
            const SizedBox(height: 12),
            Card(
              color: Theme.of(context).brightness == Brightness.dark
                  ? KgColors.brandDeep.withValues(alpha: .25)
                  : KgColors.brand50,
              child: Padding(
                padding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                child: Row(
                  children: [
                    const Icon(LucideIcons.megaphone,
                        size: 15, color: KgColors.brand),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text((announce!['title'] ?? '').toString(),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                              fontSize: 12.5, color: KgColors.brand)),
                    ),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 16),
          _sectionTitle('学习'),
          Card(
            child: Column(
              children: [
                _cell(LucideIcons.clipboardList, '学习计划 / 报考画像',
                    value: _profileSummary,
                    onTap: () {
                      context.go('/home');
                      homeSetupTick.value++;
                    }),
                _div(),
                _cell(LucideIcons.calendarDays, '学习日历',
                    onTap: () => context.push('/calendar')),
                _div(),
                _cell(LucideIcons.star, '我的收藏',
                    onTap: () => context.push('/favorites')),
                _div(),
                _cell(LucideIcons.fileCheck2, '模考记录',
                    onTap: () => context.push('/exam/list')),
                _div(),
                _cell(LucideIcons.mic, 'AI 面试陪练',
                    onTap: () => context.push('/interview')),
                _div(),
                _cell(LucideIcons.swords, '答题 PK',
                    onTap: () => context.push('/pk')),
                _div(),
                _cell(LucideIcons.users, '刷题小队',
                    value: '组队打卡 · 互相催学',
                    onTap: () => context.push('/team')),
              ],
            ),
          ),
          const SizedBox(height: 16),
          _sectionTitle('偏好设置'),
          Card(
            child: Column(
              children: [
                _cell(LucideIcons.target, '每日目标', value: '$goal 题', onTap: () {
                  const opts = [20, 50, 100];
                  final next = opts[(opts.indexOf(goal) + 1) % opts.length];
                  ref.read(dailyGoalProvider.notifier).set(next);
                }),
                _div(),
                _cell(LucideIcons.type, '刷题字号',
                    value: _fontLabels[fontLv.clamp(0, 3)], onTap: () {
                  setState(() => fontLv = (fontLv + 1) % 4);
                  Store.instance.fontLv = fontLv;
                }),
                _div(),
                _cell(LucideIcons.alarmClock, '学习提醒',
                    value: remindOn ? '每天 $remindTime' : '未开启',
                    onTap: () async {
                      await context.push('/reminders');
                      if (mounted) setState(() {});
                    }),
                _div(),
                _cell(LucideIcons.moonStar, '外观模式',
                    value: switch (themeMode) {
                      ThemeMode.light => '浅色',
                      ThemeMode.dark => '深色',
                      _ => '跟随系统',
                    }, onTap: () {
                  final next = switch (themeMode) {
                    ThemeMode.system => ThemeMode.light,
                    ThemeMode.light => ThemeMode.dark,
                    _ => ThemeMode.system,
                  };
                  ref.read(themeModeProvider.notifier).set(next);
                }),
                _div(),
                _cell(LucideIcons.download, '离线题包',
                    value: offlineN > 0 ? '$offlineN 个模块' : '未下载',
                    onTap: () async {
                      await context.push('/offline');
                      if (mounted) setState(() {});
                    }),
                _div(),
                SwitchListTile(
                  secondary: Icon(LucideIcons.volume2,
                      size: 20, color: context.kg.t3),
                  title: const Text('答题音效', style: TextStyle(fontSize: 15)),
                  value: sfxOn,
                  activeTrackColor: KgColors.brand,
                  onChanged: (v) {
                    setState(() => sfxOn = v);
                    Store.instance.sfxOn = v;
                  },
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          _sectionTitle('其他'),
          Card(
            child: Column(
              children: [
                _cell(LucideIcons.megaphone, '公告',
                    value: announce != null
                        ? (announce!['title'] ?? '').toString()
                        : '',
                    onTap: () => _showAnnounce()),
                _div(),
                _cell(LucideIcons.messageSquare, '反馈与纠错',
                    onTap: () => _showAbout(feedback: true)),
                _div(),
                _cell(LucideIcons.info, '关于', value: 'v1.0.1',
                    onTap: () => _showAbout()),
                if (user != null) ...[
                  _div(),
                  ListTile(
                    leading: const Icon(LucideIcons.logOut,
                        size: 20, color: KgColors.error),
                    title: const Text('退出登录',
                        style: TextStyle(fontSize: 15, color: KgColors.error)),
                    onTap: () async {
                      final ok = await showDialog<bool>(
                        context: context,
                        builder: (c) => AlertDialog(
                          title: const Text('退出登录？'),
                          actions: [
                            TextButton(
                                onPressed: () => Navigator.pop(c, false),
                                child: const Text('取消')),
                            TextButton(
                                onPressed: () => Navigator.pop(c, true),
                                child: const Text('退出')),
                          ],
                        ),
                      );
                      if (ok == true) ref.read(authProvider.notifier).logout();
                    },
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 16),
          Center(
            child: Text('答岸 · Flutter 原生版 v1.0.1',
                style: TextStyle(fontSize: 12, color: context.kg.t4)),
          ),
        ],
        ),
      ),
    );
  }

  // 打卡里程碑徽章墙（解锁口径以服务端 /api/checkin/badges 为准）
  Widget _badgeWall() {
    final kg = context.kg;
    final b = badgeInfo!;
    final badges = (b['badges'] as List<dynamic>? ?? [])
        .map((e) => Map<String, dynamic>.from(e as Map))
        .toList();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text('当前连续 ${b['streak'] ?? 0} 天',
                      style: const TextStyle(
                          fontSize: 14, fontWeight: FontWeight.w700)),
                ),
                Text('历史最长 ${b['best_streak'] ?? 0} 天',
                    style: TextStyle(fontSize: 11, color: kg.t3)),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [for (final x in badges) _badgeItem(x)],
            ),
          ],
        ),
      ),
    );
  }

  Widget _badgeItem(Map<String, dynamic> x) {
    final kg = context.kg;
    final days = (x['days'] as num?)?.toInt() ?? 0;
    final unlocked = x['unlocked'] == true;
    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: () {
        if (unlocked) {
          context.push('/poster?badge=$days');
        } else {
          ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(content: Text('连续打卡 $days 天即可解锁')));
        }
      },
      child: Container(
        width: 76,
        padding: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          color: unlocked ? kg.brandBg : kg.fill,
          borderRadius: BorderRadius.circular(10),
        ),
        child: Column(
          children: [
            Text(unlocked ? '🏅' : '🔒',
                style: TextStyle(
                    fontSize: 20,
                    color: unlocked ? null : kg.t4)),
            const SizedBox(height: 4),
            Text('$days 天',
                style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: unlocked ? kg.t2 : kg.t4)),
          ],
        ),
      ),
    );
  }

  Widget _stat(String n, String t, VoidCallback onTap) {
    return Expanded(
      child: Card(
        margin: EdgeInsets.zero,
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 14),
            child: Column(
              children: [
                Text(n,
                    style: const TextStyle(
                        fontSize: 18, fontWeight: FontWeight.w800)),
                const SizedBox(height: 2),
                Text(t,
                    style: TextStyle(fontSize: 11, color: context.kg.t3)),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _sectionTitle(String t) => Padding(
        padding: const EdgeInsets.only(left: 4, bottom: 8),
        child: Text(t, style: TextStyle(fontSize: 12, color: context.kg.t3)),
      );

  Widget _div() => const Divider(height: 1, indent: 16, endIndent: 16);

  Widget _cell(IconData icon, String label,
      {String value = '', VoidCallback? onTap}) {
    return ListTile(
      leading: Icon(icon, size: 20, color: context.kg.t3),
      title: Text(label, style: const TextStyle(fontSize: 15)),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (value.isNotEmpty)
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 150),
              child: Text(value,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 13, color: context.kg.t3)),
            ),
          const SizedBox(width: 4),
          Icon(LucideIcons.chevronRight, size: 18, color: context.kg.t4),
        ],
      ),
      onTap: onTap,
    );
  }

  void _showAnnounce() {
    final a = announce;
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(a != null ? (a['title'] ?? '公告').toString() : '公告'),
        content: Text(a != null ? (a['body'] ?? '').toString() : '暂无公告'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('知道了')),
        ],
      ),
    );
  }

  void _showAbout({bool feedback = false}) {
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(feedback ? '反馈与纠错' : '关于答岸'),
        content: Text(feedback
            ? '题目纠错可在答题解析页直接点击「纠错」或讨论区留言；功能建议也可在官网 kaogong.zalize.com/#feedback 提交。'
            : '答岸 Flutter 原生版 v1.0.1\n行测/申论/时政全覆盖，花生十三方法体系 + AI 拍题讲解。\n题库来自公开资料整理。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('知道了')),
        ],
      ),
    );
  }
}
