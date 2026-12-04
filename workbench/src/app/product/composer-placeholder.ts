import { isProductShell } from '@/store/windows'

import { useProductText } from './messages'

/**
 * The message box's resting text in the product shell: one plain line naming
 * the employee, instead of the stock shell's rotating coding prompts. Null
 * outside the product shell, so the stock text stands.
 */
export function useProductComposerPlaceholder(disabled: boolean): null | string {
  const text = useProductText()

  if (!isProductShell()) {
    return null
  }

  return disabled ? text.composer.connecting : text.composer.placeholder
}
