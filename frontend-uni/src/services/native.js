// Capacitor 原生桥：H5 构建产物跑在 Android App（Capacitor WebView）里时，
// 接管相机/相册、PDF 落盘打开、系统栏深浅色同步、原生触感、外部浏览器跳转及实体返回键关闭浮层；
// 普通浏览器里 isNativeApp() 恒为 false，所有原生桥接调用均安全降级。
// #ifdef H5
import { Capacitor } from '@capacitor/core';
import { Camera, CameraResultType, CameraSource } from '@capacitor/camera';
import { Filesystem, Directory } from '@capacitor/filesystem';
import { FileOpener } from '@capacitor-community/file-opener';

export function isNativeApp() {
  return Capacitor.isNativePlatform();
}

function daanBridge() {
  return typeof window !== 'undefined' && window.DaanNative ? window.DaanNative : null;
}

export function syncNativeSystemBars(dark, bgHex) {
  if (!isNativeApp()) return false;
  const b = daanBridge();
  if (!b || typeof b.setSystemBars !== 'function') return false;
  try {
    b.setSystemBars(!!dark, bgHex || (dark ? '#15161c' : '#f6f7fb'));
    return true;
  } catch (e) {
    return false;
  }
}

export function hapticNative(kind = 'light') {
  if (!isNativeApp()) return false;
  const b = daanBridge();
  if (!b || typeof b.haptic !== 'function') return false;
  try {
    b.haptic(String(kind || 'light'));
    return true;
  } catch (e) {
    return false;
  }
}

export function openExternalUrlNative(url) {
  const target = String(url || '').trim();
  if (!target) return false;
  if (isNativeApp()) {
    const b = daanBridge();
    if (b && typeof b.openExternalUrl === 'function') {
      try {
        if (b.openExternalUrl(target)) return true;
      } catch (e) { /* 回退 window.open */ }
    }
  }
  try {
    window.open(target, '_blank', 'noopener');
    return true;
  } catch (e) {
    try { location.href = target; } catch (e2) { /* ignore */ }
    return false;
  }
}

export function registerNativeBackHandler(fn) {
  if (typeof window === 'undefined' || typeof fn !== 'function') return () => {};
  if (!Array.isArray(window.__daanBackHandlers)) {
    window.__daanBackHandlers = [];
  }
  if (typeof window.__daanConsumeBack !== 'function') {
    window.__daanConsumeBack = () => {
      const list = window.__daanBackHandlers || [];
      for (let i = list.length - 1; i >= 0; i--) {
        try {
          if (list[i]()) return true;
        } catch (e) { /* ignore */ }
      }
      return false;
    };
  }
  window.__daanBackHandlers.push(fn);
  return () => {
    const list = window.__daanBackHandlers;
    if (!Array.isArray(list)) return;
    const idx = list.lastIndexOf(fn);
    if (idx >= 0) list.splice(idx, 1);
  };
}

// 拍照 / 相册选图，返回与 <input type=file> 等价的 { path, file }
export async function pickImageNative() {
  const photo = await Camera.getPhoto({
    quality: 85,
    resultType: CameraResultType.Uri,
    source: CameraSource.Prompt,
    promptLabelHeader: '选择图片',
    promptLabelPhoto: '从相册选择',
    promptLabelPicture: '拍照',
  });
  const resp = await fetch(photo.webPath);
  const blob = await resp.blob();
  const file = new File([blob], `photo.${photo.format || 'jpg'}`, {
    type: blob.type || 'image/jpeg',
  });
  return { path: photo.webPath, file };
}

// PDF Blob → 应用缓存目录 → 系统查看器
export async function savePdfNative(blob, name) {
  const base64 = await new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result).split(',')[1]);
    fr.onerror = () => reject(new Error('读取 PDF 失败'));
    fr.readAsDataURL(blob);
  });
  const res = await Filesystem.writeFile({
    path: name,
    data: base64,
    directory: Directory.Cache,
  });
  await FileOpener.open({ filePath: res.uri, contentType: 'application/pdf' });
}
// #endif

// #ifndef H5
export function isNativeApp() {
  return false;
}
export function syncNativeSystemBars() {
  return false;
}
export function hapticNative() {
  return false;
}
export function openExternalUrlNative() {
  return false;
}
export function registerNativeBackHandler() {
  return () => {};
}
export async function pickImageNative() {
  throw new Error('not supported');
}
export async function savePdfNative() {
  throw new Error('not supported');
}
// #endif
