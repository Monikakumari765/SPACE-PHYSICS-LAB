import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

const originalConsoleWarn = console.warn.bind(console)
console.warn = (...args) => {
  const isThreeClockDeprecation = args.some(
    (argument) =>
      typeof argument === 'string' &&
      argument.includes('THREE.Clock: This module has been deprecated'),
  )

  if (!isThreeClockDeprecation) {
    originalConsoleWarn(...args)
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
