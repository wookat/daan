import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';

/// Apple 级按压回弹容器：按下轻微缩放 + 可选触觉反馈，赋予原生手势质感。
class KgPressable extends StatefulWidget {
  const KgPressable({
    super.key,
    required this.child,
    this.onTap,
    this.scale = 0.975,
    this.haptic = false,
  });

  final Widget child;
  final VoidCallback? onTap;
  final double scale;
  final bool haptic;

  @override
  State<KgPressable> createState() => _KgPressableState();
}

class _KgPressableState extends State<KgPressable> {
  bool _down = false;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.translucent,
      onTapDown: widget.onTap == null ? null : (_) => setState(() => _down = true),
      onTapUp: widget.onTap == null ? null : (_) => setState(() => _down = false),
      onTapCancel: widget.onTap == null ? null : () => setState(() => _down = false),
      onTap: widget.onTap == null
          ? null
          : () {
              if (widget.haptic) HapticFeedback.selectionClick();
              widget.onTap!();
            },
      child: AnimatedScale(
        scale: _down ? widget.scale : 1.0,
        duration: KgMotion.instant,
        curve: KgMotion.standard,
        child: widget.child,
      ),
    );
  }
}
