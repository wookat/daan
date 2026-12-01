import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import 'theme.dart';

import 'pages/ask_page.dart';
import 'pages/book_detail_page.dart';
import 'pages/calendar_page.dart';
import 'pages/contest_page.dart';
import 'pages/contest_report_page.dart';
import 'pages/exam_list_page.dart';
import 'pages/exam_page.dart';
import 'pages/exam_report_page.dart';
import 'pages/paper_entry_page.dart';
import 'pages/scan_sheet_page.dart';
import 'pages/book_page.dart';
import 'pages/discuss_page.dart';
import 'pages/favorites_page.dart';
import 'pages/poster_page.dart';
import 'pages/search_page.dart';
import 'pages/share_q_page.dart';
import 'pages/team_page.dart';
import 'pages/team_panel_page.dart';
import 'pages/shenlun_detail_page.dart';
import 'pages/shenlun_page.dart';
import 'pages/shizheng_page.dart';
import 'pages/home_page.dart';
import 'pages/interview_history_page.dart';
import 'pages/interview_page.dart';
import 'pages/offline_page.dart';
import 'pages/pk_page.dart';
import 'pages/pk_result_page.dart';
import 'pages/reminders_page.dart';
import 'pages/login_page.dart';
import 'pages/mastery_map_page.dart';
import 'pages/placeholder_page.dart';
import 'pages/practice_page.dart';
import 'pages/profile_page.dart';
import 'pages/stats_page.dart';
import 'pages/weekly_report_page.dart';

final router = GoRouter(
  initialLocation: '/home',
  routes: [
    StatefulShellRoute.indexedStack(
      builder: (context, state, shell) => _TabScaffold(shell: shell),
      branches: [
        StatefulShellBranch(routes: [GoRoute(path: '/home', builder: (c, s) => const HomePage())]),
        StatefulShellBranch(routes: [GoRoute(path: '/book', builder: (c, s) => const BookPage())]),
        StatefulShellBranch(routes: [GoRoute(path: '/ask', builder: (c, s) => const AskPage())]),
        StatefulShellBranch(routes: [GoRoute(path: '/stats', builder: (c, s) => const StatsPage())]),
        StatefulShellBranch(routes: [GoRoute(path: '/profile', builder: (c, s) => const ProfilePage())]),
      ],
    ),
    GoRoute(path: '/mastery-map', builder: (c, s) => const MasteryMapPage()),
    GoRoute(
      path: '/practice',
      builder: (c, s) => PracticePage(
        module: s.uri.queryParameters['module'],
        mode: s.uri.queryParameters['mode'] ?? 'normal',
        submodule: s.uri.queryParameters['submodule'],
        count: int.tryParse(s.uri.queryParameters['count'] ?? ''),
        source: s.uri.queryParameters['source'],
        title: s.uri.queryParameters['title'],
        tag3: s.uri.queryParameters['tag3'],
      ),
    ),
    GoRoute(
      path: '/book/detail/:id',
      builder: (c, s) => BookDetailPage(mistakeId: int.parse(s.pathParameters['id']!)),
    ),
    GoRoute(path: '/exam/list', builder: (c, s) => const ExamListPage()),
    GoRoute(path: '/exam/contest', builder: (c, s) => const ContestPage()),
    GoRoute(
      path: '/exam/contest/report/:id',
      builder: (c, s) =>
          ContestReportPage(eventId: int.parse(s.pathParameters['id']!)),
    ),
    GoRoute(
      path: '/stats/weekly-report',
      builder: (c, s) => WeeklyReportPage(week: s.uri.queryParameters['week']),
    ),
    GoRoute(
      path: '/exam/run',
      builder: (c, s) => ExamPage(
        paperId: int.tryParse(s.uri.queryParameters['paper_id'] ?? ''),
        mini: s.uri.queryParameters['mini'] == '1',
        eventId: int.tryParse(s.uri.queryParameters['event_id'] ?? ''),
      ),
    ),
    GoRoute(
      path: '/exam/report/:id',
      builder: (c, s) => ExamReportPage(attemptId: int.parse(s.pathParameters['id']!)),
    ),
    GoRoute(path: '/paper/entry', builder: (c, s) => const PaperEntryPage()),
    GoRoute(path: '/paper/scan', builder: (c, s) => const ScanSheetPage()),
    GoRoute(path: '/shizheng', builder: (c, s) => const ShizhengPage()),
    GoRoute(
      path: '/shenlun',
      builder: (c, s) =>
          ShenlunPage(initialTab: s.uri.queryParameters['tab'] ?? 'q'),
    ),
    GoRoute(
      path: '/shenlun/detail/:id',
      builder: (c, s) =>
          ShenlunDetailPage(qid: int.parse(s.pathParameters['id']!)),
    ),
    GoRoute(path: '/search', builder: (c, s) => const SearchPage()),
    GoRoute(path: '/favorites', builder: (c, s) => const FavoritesPage()),
    GoRoute(
      path: '/discuss',
      builder: (c, s) =>
          DiscussPage(qid: int.parse(s.uri.queryParameters['qid'] ?? '0')),
    ),
    GoRoute(
      path: '/interview',
      builder: (c, s) => InterviewPage(
        sessionId: int.tryParse(s.uri.queryParameters['session_id'] ?? ''),
      ),
    ),
    GoRoute(
        path: '/interview/history',
        builder: (c, s) => const InterviewHistoryPage()),
    GoRoute(
      path: '/pk',
      builder: (c, s) => PkPage(joinCode: s.uri.queryParameters['code']),
    ),
    GoRoute(
      path: '/pk-result',
      builder: (c, s) =>
          PkResultPage(code: s.uri.queryParameters['rid'] ?? ''),
    ),
    GoRoute(
      path: '/team',
      builder: (c, s) => TeamPage(joinCode: s.uri.queryParameters['code']),
    ),
    GoRoute(
      path: '/team/panel/:id',
      builder: (c, s) =>
          TeamPanelPage(teamId: int.parse(s.pathParameters['id']!)),
    ),
    GoRoute(
      path: '/share',
      builder: (c, s) => ShareQPage(sid: s.uri.queryParameters['sid'] ?? ''),
    ),
    GoRoute(path: '/reminders', builder: (c, s) => const RemindersPage()),
    GoRoute(path: '/offline', builder: (c, s) => const OfflinePage()),
    GoRoute(
      path: '/poster',
      builder: (c, s) => PosterPage(
          badge: int.tryParse(s.uri.queryParameters['badge'] ?? '') ?? 0),
    ),
    GoRoute(path: '/calendar', builder: (c, s) => const CalendarPage()),
    GoRoute(path: '/login', builder: (c, s) => const LoginPage()),
    GoRoute(
      path: '/placeholder',
      builder: (c, s) => PlaceholderPage(
        title: s.uri.queryParameters['title'] ?? '敬请期待',
      ),
    ),
  ],
);

class _TabScaffold extends StatefulWidget {
  const _TabScaffold({required this.shell});

  final StatefulNavigationShell shell;

  @override
  State<_TabScaffold> createState() => _TabScaffoldState();
}

class _TabScaffoldState extends State<_TabScaffold> {
  DateTime? _lastBackAt;

  @override
  Widget build(BuildContext context) {
    final kg = context.kg;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (didPop) return;
        if (widget.shell.currentIndex != 0) {
          HapticFeedback.selectionClick();
          widget.shell.goBranch(0);
          return;
        }
        final now = DateTime.now();
        if (_lastBackAt != null &&
            now.difference(_lastBackAt!) < const Duration(seconds: 2)) {
          SystemNavigator.pop();
          return;
        }
        _lastBackAt = now;
        ScaffoldMessenger.of(context)
          ..hideCurrentSnackBar()
          ..showSnackBar(
            const SnackBar(
              content: Text('再按一次退出答岸'),
              duration: Duration(seconds: 2),
              behavior: SnackBarBehavior.floating,
            ),
          );
      },
      child: Scaffold(
        body: widget.shell,
        bottomNavigationBar: Container(
          decoration: BoxDecoration(
            border: Border(top: BorderSide(color: kg.border, width: 0.8)),
          ),
          child: NavigationBar(
            selectedIndex: widget.shell.currentIndex,
            onDestinationSelected: (i) {
              HapticFeedback.selectionClick();
              widget.shell.goBranch(i,
                  initialLocation: i == widget.shell.currentIndex);
            },
            destinations: const [
              NavigationDestination(icon: Icon(LucideIcons.edit3), label: '刷题'),
              NavigationDestination(icon: Icon(LucideIcons.bookOpen), label: '错题本'),
              NavigationDestination(icon: Icon(LucideIcons.messageCircle), label: 'AI问答'),
              NavigationDestination(icon: Icon(LucideIcons.barChart3), label: '统计'),
              NavigationDestination(icon: Icon(LucideIcons.user), label: '我的'),
            ],
          ),
        ),
      ),
    );
  }
}
