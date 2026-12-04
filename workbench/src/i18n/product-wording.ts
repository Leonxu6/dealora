// The stock lines that can still reach the boss in the Dealora product shell,
// said the product's way: no Hermes, nothing only a developer can do (a
// gateway, a key, a restart), and "contact Dealora" where the fix is ours.
// They are layered over the bundled catalogs through the app-locale registry,
// the same way language packs are, so the developer view keeps the stock text.

import type { ProductLocale } from './product-locale'
import { registerAppLocale } from './registry'

const SOURCE = 'plugin:dealora-product'

export const PRODUCT_WORDING: Record<ProductLocale, Record<string, string>> = {
  'zh-hant': {
    'boot.failure.title': '工作台無法啟動',
    'boot.failure.description': 'Dora 的服務沒有啟動。可以先按「重試」；還是不行，請聯絡 Dealora。對話和設定都不會因此刪除。',
    'boot.failure.webappTitle': '登入 Dealora',
    'boot.failure.webappDescription': '請用 Dealora 給你的登入連結打開工作台。',
    'boot.causes.exitedEarly': 'Dora 的服務啟動後馬上停止了。',
    'boot.causes.timedOut': 'Dora 的服務沒有及時回應。',
    'boot.causes.permission': '服務沒有權限寫入它的資料夾。',
    'boot.causes.diskFull': '磁碟已滿，服務無法啟動。',
    'boot.causes.portInUse': '服務需要的網絡連接埠被其他程式佔用了。',
    'boot.causes.installMissing': '安裝不完整。',
    'boot.errors.desktopBootFailed': '工作台無法啟動',
    'assistant.thread.loadingResponse': 'Dora 正在回覆',
    'assistant.thread.errorStartNewSession': '重新打開對話',
    'assistant.thread.errorCodes.SESSION_NOT_OWNED.body': '這段對話正在另一個視窗打開。請先關掉那個視窗，再試一次。',
    'assistant.clarify.gatewayDisconnected': '暫時連接不上 Dora，請稍後再傳送。',
    'prompts.gatewayDisconnected': '暫時連接不上 Dora，請稍後再傳送。',
    'promptNotices.sessionCommands.queueEditUnconfirmed': '未能確認你的修改。請再儲存一次；同一段話不會重複排隊。',
    'notifications.errors.storageFailure': '資料沒有存下來。請聯絡 Dealora。',
    'notifications.errors.gatewayAuthFailed': '登入已失效。請用 Dealora 給你的登入連結重新打開工作台。',
    'notifications.errors.methodNotAllowed': '系統更新後版本不一致。請聯絡 Dealora。',
    'notifications.errors.codeSkewRestartRequired': '系統更新後版本不一致。請聯絡 Dealora。',
    'notifications.errors.rpcOutOfSync': '系統更新後版本不一致。請聯絡 Dealora。',
    'desktop.resumeStrandedTitle': '暫時打不開這段對話',
    'desktop.resumeStrandedBody': '已經停止自動重試。請按「重試」；還是不行，請聯絡 Dealora。'
  },
  zh: {
    'boot.failure.title': '工作台无法启动',
    'boot.failure.description': 'Dora 的服务没有启动。可以先按「重试」；还是不行，请联系 Dealora。对话和设置都不会因此删除。',
    'boot.failure.webappTitle': '登录 Dealora',
    'boot.failure.webappDescription': '请用 Dealora 给你的登录链接打开工作台。',
    'boot.causes.exitedEarly': 'Dora 的服务启动后马上停止了。',
    'boot.causes.timedOut': 'Dora 的服务没有及时响应。',
    'boot.causes.permission': '服务没有权限写入它的文件夹。',
    'boot.causes.diskFull': '磁盘已满，服务无法启动。',
    'boot.causes.portInUse': '服务需要的网络端口被其他程序占用了。',
    'boot.causes.installMissing': '安装不完整。',
    'boot.errors.desktopBootFailed': '工作台无法启动',
    'assistant.thread.loadingResponse': 'Dora 正在回复',
    'assistant.thread.errorStartNewSession': '重新打开对话',
    'assistant.thread.errorCodes.SESSION_NOT_OWNED.body': '这段对话正在另一个窗口打开。请先关掉那个窗口，再试一次。',
    'assistant.clarify.gatewayDisconnected': '暂时连接不上 Dora，请稍后再发送。',
    'prompts.gatewayDisconnected': '暂时连接不上 Dora，请稍后再发送。',
    'promptNotices.sessionCommands.queueEditUnconfirmed': '未能确认你的修改。请再保存一次；同一段话不会重复排队。',
    'notifications.errors.storageFailure': '数据没有保存下来。请联系 Dealora。',
    'notifications.errors.gatewayAuthFailed': '登录已失效。请用 Dealora 给你的登录链接重新打开工作台。',
    'notifications.errors.methodNotAllowed': '系统更新后版本不一致。请联系 Dealora。',
    'notifications.errors.codeSkewRestartRequired': '系统更新后版本不一致。请联系 Dealora。',
    'notifications.errors.rpcOutOfSync': '系统更新后版本不一致。请联系 Dealora。',
    'desktop.resumeStrandedTitle': '暂时打不开这段对话',
    'desktop.resumeStrandedBody': '已经停止自动重试。请按「重试」；还是不行，请联系 Dealora。'
  },
  en: {
    'boot.failure.title': "The workbench couldn't start",
    'boot.failure.description':
      "Dora's service didn't start. Try Retry first; if that doesn't help, contact Dealora. Nothing here deletes your conversation or settings.",
    'boot.failure.webappTitle': 'Sign in to Dealora',
    'boot.failure.webappDescription': 'Open the workbench with the sign-in link Dealora gave you.',
    'boot.causes.exitedEarly': "Dora's service stopped right after starting.",
    'boot.causes.timedOut': "Dora's service didn't answer in time.",
    'boot.causes.permission': "The service can't write to its data folder.",
    'boot.causes.diskFull': 'The disk is full, so the service could not start.',
    'boot.causes.portInUse': 'Another program is using the network port the service needs.',
    'boot.causes.installMissing': 'The installation is incomplete.',
    'boot.errors.desktopBootFailed': "The workbench couldn't start",
    'assistant.thread.loadingResponse': 'Dora is replying',
    'assistant.thread.errorStartNewSession': 'Reopen the conversation',
    'assistant.thread.errorCodes.SESSION_NOT_OWNED.body':
      'This conversation is open in another window. Close it there, then try again.',
    'assistant.clarify.gatewayDisconnected': "Can't reach Dora right now. Send it again in a moment.",
    'prompts.gatewayDisconnected': "Can't reach Dora right now. Send it again in a moment.",
    'promptNotices.sessionCommands.queueEditUnconfirmed':
      'Your edit could not be confirmed. Save again to retry; it is never queued twice.',
    'notifications.errors.storageFailure': "Your data wasn't saved. Please contact Dealora.",
    'notifications.errors.gatewayAuthFailed':
      'Your sign-in has expired. Open the workbench again with the sign-in link Dealora gave you.',
    'notifications.errors.methodNotAllowed': 'The system is out of step after an update. Please contact Dealora.',
    'notifications.errors.codeSkewRestartRequired':
      'The system is out of step after an update. Please contact Dealora.',
    'notifications.errors.rpcOutOfSync': 'The system is out of step after an update. Please contact Dealora.',
    'desktop.resumeStrandedTitle': "Can't open the conversation right now",
    'desktop.resumeStrandedBody': "Automatic retries have stopped. Press Retry; if that doesn't help, contact Dealora."
  }
}

let registered = false

/** Layer the product wording over the three product languages, once per load. */
export function registerProductWording(): void {
  if (registered) {
    return
  }

  registered = true

  for (const [locale, translations] of Object.entries(PRODUCT_WORDING)) {
    registerAppLocale(locale, { translations }, SOURCE)
  }
}
