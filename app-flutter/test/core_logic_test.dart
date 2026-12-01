import 'package:flutter_test/flutter_test.dart';
import 'package:kaogong_app/core/exam_quality.dart';
import 'package:kaogong_app/core/material.dart';
import 'package:kaogong_app/core/models.dart';

void main() {
  group('material split', () {
    test('splits xt material+stem using last newline when hasMatHash is true', () {
      final mat = '（材料 1）${'2025年全国软件业务收入保持较快增长，同比增长12.3%。' * 6}';
      final full = '$mat\n2025年该行业同比增速约为多少？';
      final s = splitMaterial(full, hasMatHash: true);
      expect(s, isNotNull);
      expect(s!.material, mat);
      expect(s.stem, '2025年该行业同比增速约为多少？');
    });

    test('splits material anchored by 问题：', () {
      final mat = '根据以下统计资料回答问题：${'某省全年进出口总额达到12345亿元，增长8.6%。' * 6}';
      final full = '$mat问题：2024年进出口总额约为多少？';
      final s = splitMaterial(full);
      expect(s, isNotNull);
      expect(s!.stem, '问题：2024年进出口总额约为多少？');
    });

    test('returns null for short non-material question', () {
      expect(splitMaterial('下列哪项表述正确？'), isNull);
    });

    test('sameMaterial prefers material_hash when both provided', () {
      expect(sameMaterial('a', 'b', ha: 'h1', hb: 'h1'), isTrue);
      expect(sameMaterial('a', 'b', ha: 'h1', hb: 'h2'), isFalse);
    });
  });

  group('exam paper quality', () {
    test('detects complete paper and sorts complete papers first within same year', () {
      final partial = {
        'id': 2,
        'year': 2025,
        'n': 85,
        'mods': {'changshi': 20, 'yanyu': 30, 'shuliang': 0, 'panduan': 20, 'ziliao': 15},
      };
      final complete = {
        'id': 1,
        'year': 2025,
        'n': 130,
        'mods': {'changshi': 20, 'yanyu': 40, 'shuliang': 10, 'panduan': 40, 'ziliao': 20},
      };
      expect(paperCompleteness(complete).complete, isTrue);
      expect(paperCompleteness(partial).complete, isFalse);
      expect(paperCompleteness(partial).tagText, contains('缺数量'));
      expect(paperModsText(partial['mods']), contains('缺数量'));

      final sorted = sortPapersCompleteFirst([partial, complete]);
      expect(sorted.first['id'], 1);
    });

    test('flags merged paper > 160 questions', () {
      final merged = {'id': 3, 'year': 2024, 'n': 220};
      final q = paperCompleteness(merged);
      expect(q.merged, isTrue);
      expect(q.tagText, '合卷收录');
    });
  });

  group('Question model', () {
    test('parses option_imgs, material_hash, and normalizes multi-answer letters', () {
      final q = Question.fromJson({
        'id': 101,
        'question': '选出正确图形',
        'options': {'A': '', 'B': '', 'C': '', 'D': ''},
        'option_imgs': {'A': '/qimg/a.png', 'B': '/qimg/b.png'},
        'answer': 'D, B',
        'material_hash': 'mat_abc',
      });
      expect(q.optionImgs['A'], '/qimg/a.png');
      expect(q.optionImgs['B'], '/qimg/b.png');
      expect(q.materialHash, 'mat_abc');
      expect(q.isMulti, isTrue);
      expect(Question.normLetters('D, B'), 'BD');
    });
  });
}
