import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { App } from './App'
import './styles/tokens.css'
import './styles/global.css'
import './styles/games.css'
import './styles/openings.css'
import './styles/training.css'
import './styles/tips.css'
import './styles/play.css'
import './styles/loading.css'
import './styles/jogar.css'

const root = document.getElementById('root')
if (!root) throw new Error('Elemento #root não encontrado em index.html')

createRoot(root).render(
  <StrictMode>
    {/* Sem transições: a tela acompanha a URL na hora. Senão, duas mudanças seguidas de filtro
        partem dos mesmos parâmetros antigos e a primeira se perde. */}
    <BrowserRouter useTransitions={false}>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
