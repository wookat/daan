import 'package:flutter/cupertino.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// 答岸设计系统 v4 原始色板（与 tools/design-tokens & @zalize/brand 保持单一事实来源）
class KgColors {
  static const brand = Color(0xFF2E5BFF);
  static const brandDeep = Color(0xFF1E44D9);
  static const brand50 = Color(0xFFEEF3FF);
  static const brand100 = Color(0xFFDBE6FF);
  static const gradStart = Color(0xFF5C82FF);

  static const success = Color(0xFF16A34A);
  static const successBg = Color(0xFFECFDF5);
  static const successLine = Color(0xFFBBF7D0);

  static const error = Color(0xFFDC2626);
  static const errorBg = Color(0xFFFEF2F2);
  static const errorLine = Color(0xFFFECACA);

  static const warning = Color(0xFFD97706);
  static const warningBg = Color(0xFFFFFBEB);
  static const warningLine = Color(0xFFF3DFA8);

  static const info = Color(0xFF0284C7);
  static const infoBg = Color(0xFFF0F9FF);
  static const infoLine = Color(0xFFBAE6FD);

  static const streak = Color(0xFFFF8A3D);
  static const streakBg = Color(0xFFFFF1E8);

  static const t1 = Color(0xFF17181C);
  static const t2 = Color(0xFF40434E);
  static const t3 = Color(0xFF6B7280);
  static const t4 = Color(0xFFB0B4C0);
  static const border = Color(0xFFE7E9F0);
  static const borderStrong = Color(0xFFC9CDD8);
  static const fill = Color(0xFFE9ECF2);
  static const bg = Color(0xFFF6F7FB);

  static const moduleColors = <String, Color>{
    'ziliao': Color(0xFF0D9488),
    'shuliang': Color(0xFF0891B2),
    'yanyu': Color(0xFFE11D48),
    'panduan': Color(0xFF7C3AED),
    'changshi': Color(0xFFD97706),
  };
}

/// Apple 级动效时长与曲线（与 tokens.generated.scss $dur-* / $ease-* 同源）
class KgMotion {
  static const instant = Duration(milliseconds: 90);
  static const fast = Duration(milliseconds: 160);
  static const base = Duration(milliseconds: 240);
  static const sheet = Duration(milliseconds: 280);
  static const slow = Duration(milliseconds: 420);

  static const Curve standard = Cubic(0.22, 1.0, 0.36, 1.0);
  static const Curve decel = Cubic(0.16, 1.0, 0.3, 1.0);
  static const Curve accel = Cubic(0.4, 0.0, 1.0, 1.0);
  static const Curve spring = Cubic(0.34, 1.4, 0.64, 1.0);
}

const kBrandGradient = LinearGradient(
  begin: Alignment.topLeft,
  end: Alignment.bottomRight,
  colors: [KgColors.gradStart, KgColors.brand],
);

/// 语义色：同一 token 在浅色/深色下取不同值。
/// 需要随主题变化的地方一律走 `context.kg`。
@immutable
class KgSemantic extends ThemeExtension<KgSemantic> {
  const KgSemantic({
    required this.t1,
    required this.t2,
    required this.t3,
    required this.t4,
    required this.border,
    required this.fill,
    required this.surface,
    required this.successBg,
    required this.errorBg,
    required this.warningBg,
    required this.infoBg,
    required this.brandBg,
    required this.brandText,
    required this.warningLine,
  });

  final Color t1;
  final Color t2;
  final Color t3;
  final Color t4;
  final Color border;
  final Color fill;
  final Color surface;
  final Color successBg;
  final Color errorBg;
  final Color warningBg;
  final Color infoBg;
  final Color brandBg;
  final Color brandText;
  final Color warningLine;

  static const light = KgSemantic(
    t1: KgColors.t1,
    t2: KgColors.t2,
    t3: KgColors.t3,
    t4: KgColors.t4,
    border: KgColors.border,
    fill: KgColors.fill,
    surface: Colors.white,
    successBg: KgColors.successBg,
    errorBg: KgColors.errorBg,
    warningBg: KgColors.warningBg,
    infoBg: KgColors.infoBg,
    brandBg: KgColors.brand50,
    brandText: KgColors.brandDeep,
    warningLine: KgColors.warningLine,
  );

  static const dark = KgSemantic(
    t1: Color(0xFFF2F3F7),
    t2: Color(0xFFC7CAD4),
    t3: Color(0xFF9195A3),
    t4: Color(0xFF6E7280),
    border: Color(0xFF2A2D36),
    fill: Color(0xFF23262E),
    surface: Color(0xFF1A1C22),
    successBg: Color(0xFF13291D),
    errorBg: Color(0xFF2E1618),
    warningBg: Color(0xFF2B2110),
    infoBg: Color(0xFF112636),
    brandBg: Color(0xFF1B2540),
    brandText: Color(0xFF7FA2FF),
    warningLine: Color(0xFF5A4319),
  );

  @override
  KgSemantic copyWith({
    Color? t1,
    Color? t2,
    Color? t3,
    Color? t4,
    Color? border,
    Color? fill,
    Color? surface,
    Color? successBg,
    Color? errorBg,
    Color? warningBg,
    Color? infoBg,
    Color? brandBg,
    Color? brandText,
    Color? warningLine,
  }) {
    return KgSemantic(
      t1: t1 ?? this.t1,
      t2: t2 ?? this.t2,
      t3: t3 ?? this.t3,
      t4: t4 ?? this.t4,
      border: border ?? this.border,
      fill: fill ?? this.fill,
      surface: surface ?? this.surface,
      successBg: successBg ?? this.successBg,
      errorBg: errorBg ?? this.errorBg,
      warningBg: warningBg ?? this.warningBg,
      infoBg: infoBg ?? this.infoBg,
      brandBg: brandBg ?? this.brandBg,
      brandText: brandText ?? this.brandText,
      warningLine: warningLine ?? this.warningLine,
    );
  }

  @override
  KgSemantic lerp(ThemeExtension<KgSemantic>? other, double t) {
    if (other is! KgSemantic) return this;
    return KgSemantic(
      t1: Color.lerp(t1, other.t1, t)!,
      t2: Color.lerp(t2, other.t2, t)!,
      t3: Color.lerp(t3, other.t3, t)!,
      t4: Color.lerp(t4, other.t4, t)!,
      border: Color.lerp(border, other.border, t)!,
      fill: Color.lerp(fill, other.fill, t)!,
      surface: Color.lerp(surface, other.surface, t)!,
      successBg: Color.lerp(successBg, other.successBg, t)!,
      errorBg: Color.lerp(errorBg, other.errorBg, t)!,
      warningBg: Color.lerp(warningBg, other.warningBg, t)!,
      infoBg: Color.lerp(infoBg, other.infoBg, t)!,
      brandBg: Color.lerp(brandBg, other.brandBg, t)!,
      brandText: Color.lerp(brandText, other.brandText, t)!,
      warningLine: Color.lerp(warningLine, other.warningLine, t)!,
    );
  }
}

extension KgThemeX on BuildContext {
  KgSemantic get kg =>
      Theme.of(this).extension<KgSemantic>() ?? KgSemantic.light;
}

ThemeData kgTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final kg = dark ? KgSemantic.dark : KgSemantic.light;
  final scheme = ColorScheme.fromSeed(
    seedColor: KgColors.brand,
    brightness: brightness,
    primary: KgColors.brand,
    surface: dark ? const Color(0xFF121318) : Colors.white,
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    extensions: [kg],
    scaffoldBackgroundColor: dark ? const Color(0xFF0C0D11) : KgColors.bg,
    splashFactory: InkSparkle.splashFactory,
    pageTransitionsTheme: const PageTransitionsTheme(
      builders: {
        TargetPlatform.android: CupertinoPageTransitionsBuilder(),
        TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
        TargetPlatform.macOS: CupertinoPageTransitionsBuilder(),
      },
    ),
    appBarTheme: AppBarTheme(
      backgroundColor: dark ? const Color(0xFF121318) : Colors.white,
      foregroundColor: kg.t1,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0.5,
      centerTitle: true,
      systemOverlayStyle: dark
          ? SystemUiOverlayStyle.light.copyWith(
              statusBarColor: Colors.transparent,
              systemNavigationBarColor: const Color(0xFF121318),
              systemNavigationBarIconBrightness: Brightness.light,
            )
          : SystemUiOverlayStyle.dark.copyWith(
              statusBarColor: Colors.transparent,
              systemNavigationBarColor: Colors.white,
              systemNavigationBarIconBrightness: Brightness.dark,
            ),
      titleTextStyle: TextStyle(
        fontSize: 17,
        fontWeight: FontWeight.w600,
        color: kg.t1,
        letterSpacing: -0.2,
      ),
    ),
    cardTheme: CardThemeData(
      color: kg.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: kg.border, width: 0.8),
      ),
      margin: EdgeInsets.zero,
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: kg.surface,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      dragHandleColor: kg.border,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: KgColors.brand,
        foregroundColor: Colors.white,
        minimumSize: const Size(64, 48),
        padding: const EdgeInsets.symmetric(horizontal: 20),
        elevation: 0,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontSize: 15.5, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: kg.t1,
        side: BorderSide(color: kg.border),
        minimumSize: const Size(64, 46),
        padding: const EdgeInsets.symmetric(horizontal: 18),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600),
      ),
    ),
    chipTheme: ChipThemeData(
      selectedColor: dark ? KgColors.brandDeep : KgColors.brand50,
      backgroundColor: kg.fill,
      labelStyle: TextStyle(fontSize: 12.5, color: kg.t2),
      secondaryLabelStyle: TextStyle(
        fontSize: 12.5,
        fontWeight: FontWeight.w600,
        color: dark ? Colors.white : KgColors.brandDeep,
      ),
      shape: const StadiumBorder(),
      side: BorderSide(color: kg.border),
    ),
    dividerTheme: DividerThemeData(
      color: kg.border,
      thickness: 0.8,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: dark ? const Color(0xFF121318) : Colors.white,
      surfaceTintColor: Colors.transparent,
      indicatorColor: kg.brandBg,
      height: 62,
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        final on = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 11,
          fontWeight: on ? FontWeight.w600 : FontWeight.w500,
          color: on ? kg.brandText : kg.t3,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        final on = states.contains(WidgetState.selected);
        return IconThemeData(
          size: 21,
          color: on ? kg.brandText : kg.t3,
        );
      }),
    ),
  );
}

const kModuleNames = <String, String>{
  'ziliao': '资料分析',
  'shuliang': '数量关系',
  'yanyu': '言语理解',
  'panduan': '判断推理',
  'changshi': '常识判断',
};

String moduleName(String? key) {
  if (key == null || key.isEmpty) return '行测';
  return kModuleNames[key] ?? key;
}
