import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../theme.dart';

/// 资料分析材料折叠盒：将长材料与小题干清晰分离，支持丝滑展开/收起阅读。
class MaterialBox extends StatelessWidget {
  const MaterialBox({
    super.key,
    required this.material,
    required this.expanded,
    required this.onToggle,
    this.fontSize = 15,
    this.label = '材料',
  });

  final String material;
  final bool expanded;
  final VoidCallback onToggle;
  final double fontSize;
  final String label;

  @override
  Widget build(BuildContext context) {
    final kg = context.kg;
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        color: kg.fill.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: kg.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: () {
              HapticFeedback.selectionClick();
              onToggle();
            },
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
              child: Row(
                children: [
                  Icon(LucideIcons.fileSpreadsheet,
                      size: 15, color: kg.brandText),
                  const SizedBox(width: 6),
                  Text(
                    label,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: kg.brandText,
                    ),
                  ),
                  const Spacer(),
                  Text(
                    expanded ? '收起材料' : '展开阅读',
                    style: TextStyle(fontSize: 12, color: kg.t3),
                  ),
                  const SizedBox(width: 4),
                  AnimatedRotation(
                    turns: expanded ? 0.5 : 0,
                    duration: KgMotion.fast,
                    curve: KgMotion.standard,
                    child: Icon(LucideIcons.chevronDown,
                        size: 16, color: kg.t3),
                  ),
                ],
              ),
            ),
          ),
          AnimatedCrossFade(
            firstChild: Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
              child: Text(
                material.trim(),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: (fontSize - 1.5).clamp(12.5, 16.0),
                  height: 1.55,
                  color: kg.t3,
                ),
              ),
            ),
            secondChild: ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 280),
              child: Scrollbar(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  child: Text(
                    material.trim(),
                    style: TextStyle(
                      fontSize: (fontSize - 1.0).clamp(13.0, 18.0),
                      height: 1.65,
                      color: kg.t2,
                    ),
                  ),
                ),
              ),
            ),
            crossFadeState: expanded
                ? CrossFadeState.showSecond
                : CrossFadeState.showFirst,
            duration: KgMotion.base,
            sizeCurve: KgMotion.standard,
          ),
        ],
      ),
    );
  }
}
