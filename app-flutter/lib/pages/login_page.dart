import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../core/api.dart';
import '../core/providers.dart';
import '../theme.dart';

class LoginPage extends ConsumerStatefulWidget {
  const LoginPage({super.key});

  @override
  ConsumerState<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends ConsumerState<LoginPage> {
  final _account = TextEditingController();
  final _password = TextEditingController();
  final _nickname = TextEditingController();
  bool isRegister = false;
  bool obscure = true;
  bool busy = false;
  String? error;

  static final _phoneRe = RegExp(r'^1\d{10}$');
  static final _emailRe = RegExp(r'^[^@\s]{1,64}@[^@\s]{1,64}\.[^@\s]{2,}$');

  @override
  void dispose() {
    _account.dispose();
    _password.dispose();
    _nickname.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final id = _account.text.trim();
    final pwd = _password.text;
    final isEmail = id.contains('@');
    if (isEmail) {
      if (!_emailRe.hasMatch(id)) {
        HapticFeedback.mediumImpact();
        setState(() => error = '请输入有效的邮箱地址');
        return;
      }
    } else if (!_phoneRe.hasMatch(id)) {
      HapticFeedback.mediumImpact();
      setState(() => error = '请输入邮箱或 11 位手机号');
      return;
    }
    if (pwd.length < 6 || pwd.length > 64) {
      HapticFeedback.mediumImpact();
      setState(() => error = '密码长度需为 6-64 位');
      return;
    }
    HapticFeedback.selectionClick();
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final auth = ref.read(authProvider.notifier);
      if (isRegister) {
        await auth.register(id, pwd, nickname: _nickname.text.trim());
      } else {
        await auth.login(id, pwd);
      }
      if (mounted) {
        HapticFeedback.lightImpact();
        context.pop();
      }
    } catch (e) {
      HapticFeedback.heavyImpact();
      setState(() => error = Api.errMsg(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final kg = context.kg;
    return Scaffold(
      appBar: AppBar(title: Text(isRegister ? '注册答岸账号' : '登录答岸')),
      body: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          const SizedBox(height: 12),
          Row(
            children: [
              Container(
                width: 56,
                height: 56,
                padding: const EdgeInsets.all(11),
                decoration: BoxDecoration(
                  gradient: kBrandGradient,
                  borderRadius: BorderRadius.circular(16),
                  boxShadow: [
                    BoxShadow(
                      color: KgColors.brand.withValues(alpha: 0.25),
                      blurRadius: 16,
                      offset: const Offset(0, 6),
                    ),
                  ],
                ),
                child: Image.asset(
                  'assets/brand/mark-white.png',
                  fit: BoxFit.contain,
                  errorBuilder: (c, e, s) => const Center(
                    child: Text('答',
                        style: TextStyle(
                            color: Colors.white,
                            fontSize: 26,
                            fontWeight: FontWeight.w800)),
                  ),
                ),
              ),
              const SizedBox(width: 14),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('答岸',
                      style:
                          TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                  const SizedBox(height: 2),
                  Text('与网页版 / 小程序数据实时互通',
                      style: TextStyle(fontSize: 12.5, color: kg.t3)),
                ],
              ),
            ],
          ),
          const SizedBox(height: 28),
          TextField(
            controller: _account,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(
              labelText: '邮箱或手机号',
              hintText: '如 name@example.com 或 11 位手机号',
              prefixIcon: Icon(LucideIcons.user, size: 18),
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _password,
            obscureText: obscure,
            textInputAction:
                isRegister ? TextInputAction.next : TextInputAction.done,
            decoration: InputDecoration(
              labelText: '密码（至少 6 位）',
              prefixIcon: const Icon(LucideIcons.lock, size: 18),
              suffixIcon: IconButton(
                onPressed: () => setState(() => obscure = !obscure),
                icon: Icon(
                  obscure ? LucideIcons.eye : LucideIcons.eyeOff,
                  size: 18,
                  color: kg.t3,
                ),
              ),
              border: const OutlineInputBorder(),
            ),
            onSubmitted: (_) {
              if (!isRegister) _submit();
            },
          ),
          if (isRegister) ...[
            const SizedBox(height: 16),
            TextField(
              controller: _nickname,
              maxLength: 20,
              textInputAction: TextInputAction.done,
              decoration: const InputDecoration(
                labelText: '昵称（选填）',
                prefixIcon: Icon(LucideIcons.smile, size: 18),
                counterText: '',
                border: OutlineInputBorder(),
              ),
              onSubmitted: (_) => _submit(),
            ),
          ],
          if (error != null) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              decoration: BoxDecoration(
                color: kg.errorBg,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(error!,
                  style: const TextStyle(color: KgColors.error, fontSize: 13)),
            ),
          ],
          const SizedBox(height: 24),
          FilledButton(
            onPressed: busy ? null : _submit,
            child: busy
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                        strokeWidth: 2, color: Colors.white))
                : Text(isRegister ? '注册并登录' : '登录'),
          ),
          const SizedBox(height: 16),
          Center(
            child: TextButton(
              onPressed: () {
                HapticFeedback.selectionClick();
                setState(() {
                  isRegister = !isRegister;
                  error = null;
                });
              },
              child: Text(
                isRegister ? '已有账号？去登录' : '没有账号？去注册',
                style: TextStyle(color: kg.brandText),
              ),
            ),
          ),
          const SizedBox(height: 8),
          Center(
            child: Text(
              '登录后本机刷题与错题记录会自动合并到账号',
              style: TextStyle(fontSize: 12, color: kg.t4),
            ),
          ),
        ],
      ),
    );
  }
}
