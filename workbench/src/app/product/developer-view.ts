import { useEffect } from 'react'

import { toggleDeveloperView } from '@/store/windows'

/** The hidden switch between the product shell and the developer view
 *  (the stock shell): Ctrl+Alt+Shift+D. Deliberately not a registered keybind —
 *  it must not appear in any shortcut list, palette or menu. */
export function useDeveloperViewToggle() {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.altKey && event.shiftKey && !event.metaKey && event.code === 'KeyD') {
        event.preventDefault()
        toggleDeveloperView()
      }
    }

    window.addEventListener('keydown', onKeyDown, true)

    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [])
}
