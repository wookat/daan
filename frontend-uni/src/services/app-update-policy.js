export const APP_VERSION = '1.1.0';
export const APP_VERSION_CODE = 10100;

export function shouldPromptUpdate(localCode, remoteCode) {
  const local = Number(localCode || 0);
  const remote = Number(remoteCode || 0);
  return Number.isFinite(local) && Number.isFinite(remote) && local > 0 && remote > local;
}
