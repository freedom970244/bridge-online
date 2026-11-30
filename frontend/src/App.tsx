import { useGame } from './store/gameStore'
import { ResponsiveLayout } from './layouts/ResponsiveLayout'
import { JoinPanel } from './components/common/JoinPanel'
import { StatusBar } from './components/common/StatusBar'
import { TableView } from './components/table/TableView'

export default function App() {
  const join = useGame(s => s.join)
  return join
    ? <ResponsiveLayout top={<StatusBar />}><TableView /></ResponsiveLayout>
    : <JoinPanel />
}
