import { Navigate, Route, Routes } from 'react-router'
import { Layout } from './components/Layout'
import { Aberturas } from './pages/Aberturas'
import { Dicas } from './pages/Dicas'
import { Painel } from './pages/Painel'
import { Partidas } from './pages/Partidas'
import { Treino } from './pages/Treino'

// O roteador (BrowserRouter) fica no main.tsx para os testes poderem usar MemoryRouter.
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Painel />} />
        <Route path="partidas" element={<Partidas />} />
        <Route path="aberturas" element={<Aberturas />} />
        <Route path="treino" element={<Treino />} />
        <Route path="dicas" element={<Dicas />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
