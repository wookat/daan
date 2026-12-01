import 'package:flutter/material.dart';

import '../core/api.dart';
import '../theme.dart';

/// 选项内容渲染：兼容纯文本、纯图选项与图文混排选项，点击图选项支持放大预览。
class OptionContent extends StatelessWidget {
  const OptionContent({
    super.key,
    required this.text,
    this.imagePath,
    this.textStyle,
    this.onPreviewImage,
  });

  final String text;
  final String? imagePath;
  final TextStyle? textStyle;
  final void Function(String url)? onPreviewImage;

  @override
  Widget build(BuildContext context) {
    final trimmed = text.trim();
    final url = (imagePath != null && imagePath!.trim().isNotEmpty)
        ? Api.imgUrl(imagePath!)
        : '';
    if (url.isEmpty) {
      return Text(trimmed, style: textStyle);
    }
    final kg = context.kg;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (trimmed.isNotEmpty) ...[
          Text(trimmed, style: textStyle),
          const SizedBox(height: 8),
        ],
        GestureDetector(
          onTap: onPreviewImage == null ? null : () => onPreviewImage!(url),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: Container(
              constraints: const BoxConstraints(maxHeight: 140),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: kg.border),
              ),
              child: Image.network(
                url,
                fit: BoxFit.contain,
                loadingBuilder: (c, child, progress) {
                  if (progress == null) return child;
                  return Container(
                    width: 120,
                    height: 72,
                    alignment: Alignment.center,
                    color: kg.fill,
                    child: const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                  );
                },
                errorBuilder: (c, e, s) => Padding(
                  padding: const EdgeInsets.all(8),
                  child: Text(
                    trimmed.isEmpty ? '图片加载失败' : '',
                    style: TextStyle(fontSize: 12, color: kg.t3),
                  ),
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}
