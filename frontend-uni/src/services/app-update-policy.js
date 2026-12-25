export const APP_VERSION = '1.2.0';
export const APP_VERSION_CODE = 10200;

export function shouldPromptUpdate(localCode, remoteCode) {
  const local = Number(localCode || 0);
  const remote = Number(remoteCode || 0);
  return Number.isFinite(local) && Number.isFinite(remote) && local > 0 && remote > local;
}
