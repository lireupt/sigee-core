declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (options: { client_id: string, callback: (response: { credential: string }) => void }) => void
          renderButton: (element: HTMLElement, options: Record<string, unknown>) => void
          disableAutoSelect: () => void
        }
      }
    }
  }
}

let scriptPromise: Promise<void> | null = null

function loadGoogleScript() {
  if (typeof window === 'undefined') {
    return Promise.reject(new Error('Google login is only available in the browser.'))
  }

  if (window.google?.accounts?.id) {
    return Promise.resolve()
  }

  if (scriptPromise) {
    return scriptPromise
  }

  scriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]')
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true })
      existing.addEventListener('error', () => reject(new Error('Falha ao carregar Google Identity Services.')), { once: true })
      return
    }

    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('Falha ao carregar Google Identity Services.'))
    document.head.appendChild(script)
  })

  return scriptPromise
}

export async function renderGoogleButton(options: {
  clientId: string
  element: HTMLElement
  callback: (credential: string) => void
}) {
  await loadGoogleScript()

  const googleId = window.google?.accounts?.id
  if (!googleId) {
    throw new Error('Google Identity Services indisponível.')
  }

  googleId.initialize({
    client_id: options.clientId,
    callback: response => options.callback(response.credential)
  })

  options.element.innerHTML = ''
  googleId.renderButton(options.element, {
    theme: 'outline',
    size: 'large',
    text: 'continue_with',
    width: 320
  })
}
