// The only way the boss talks to the employee from this shell is the one
// conversation: an answer given from a panel is a chat message like any other.

import { host } from '@hermes/plugin-sdk'

/** Send `text` as the boss's next message. False when the conversation is not on screen. */
export function sendToEmployee(text: string): boolean {
  return host.composer.submit(null, text)
}

/** Put `text` in the message box and place the caret there, for the boss to finish and send. */
export async function draftToEmployee(text: string): Promise<boolean> {
  const ok = await host.composer.insertText(null, text, { mode: 'inline' })

  host.composer.focus(null)

  return ok
}
