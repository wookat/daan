import 'dart:async';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/api.dart';
import 'core/offline.dart';
import 'core/providers.dart';
import 'core/reminders.dart';
import 'core/storage.dart';
import 'router.dart';
import 'theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  unawaited(SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge));
  await Store.init();
  unawaited(Reminders.reschedule());
  unawaited(Offline.flushQueue());
  unawaited(Api.trackEvent('boot', source: 'app', ref: 'flutter:1.0.1'));
  // 网络恢复后自动同步离线作答队列
  Connectivity().onConnectivityChanged.listen((results) {
    if (results.any((r) => r != ConnectivityResult.none)) {
      unawaited(Offline.flushQueue());
    }
  });
  Store.instance.onAuthExpired = () {
    kgMessengerKey.currentState?.showSnackBar(
      const SnackBar(content: Text('登录已过期，请重新登录')),
    );
  };
  runApp(const ProviderScope(child: KgApp()));
}

/// 全局 ScaffoldMessenger，供非页面上下文（如网络层）提示使用
final kgMessengerKey = GlobalKey<ScaffoldMessengerState>();

class KgApp extends ConsumerWidget {
  const KgApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mode = ref.watch(themeModeProvider);
    return MaterialApp.router(
      title: '答岸',
      debugShowCheckedModeBanner: false,
      theme: kgTheme(Brightness.light),
      darkTheme: kgTheme(Brightness.dark),
      themeMode: mode,
      locale: const Locale('zh', 'CN'),
      supportedLocales: const [Locale('zh', 'CN'), Locale('en')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      scaffoldMessengerKey: kgMessengerKey,
      routerConfig: router,
    );
  }
}
