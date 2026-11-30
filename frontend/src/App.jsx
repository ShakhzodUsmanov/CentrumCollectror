import { useState } from 'react';
import Header from './components/Header.jsx';
import TabNav from './components/TabNav.jsx';
import DashboardTab from './components/DashboardTab.jsx';
import RouteAnalyticsTab from './components/RouteAnalyticsTab.jsx';
import TransitTab from './components/TransitTab.jsx';
import TransitAnalyticsTab from './components/TransitAnalyticsTab.jsx';
import LiveSearchTab from './components/LiveSearchTab.jsx';
import RussiaTab from './components/RussiaTab.jsx';

export default function App() {
  const [tab, setTab] = useState('dashboard');
  const [selectedRoute, setSelectedRoute] = useState(null);
  const [selectedTransitRoute, setSelectedTransitRoute] = useState(null);

  // Clicking a route on the dashboard jumps to its analytics.
  function openRoute(r) {
    setSelectedRoute({ origin: r.origin, destination: r.destination });
    setTab('analytics');
  }

  // Same hand-off for connecting routes: overview row → Transit Analytics.
  function openTransitRoute(r) {
    setSelectedTransitRoute({ origin: r.origin, destination: r.destination });
    setTab('transitAnalytics');
  }

  return (
    <div className="page">
      <Header />
      <TabNav active={tab} onChange={setTab} />
      <main className="page-content">
        {tab === 'dashboard' && <DashboardTab onSelectRoute={openRoute} />}
        {tab === 'analytics' && (
          <RouteAnalyticsTab selectedRoute={selectedRoute} onRouteChange={setSelectedRoute} />
        )}
        {tab === 'transit' && <TransitTab onSelectRoute={openTransitRoute} />}
        {tab === 'transitAnalytics' && (
          <TransitAnalyticsTab selectedRoute={selectedTransitRoute} onRouteChange={setSelectedTransitRoute} />
        )}
        {/* Kept mounted (not conditionally rendered) so a running/finished live
            search survives switching tabs instead of being wiped and re-run. */}
        <div className={tab === 'live' ? undefined : 'tab-hidden'}>
          <LiveSearchTab />
        </div>
        {tab === 'russia' && <RussiaTab />}
      </main>
    </div>
  );
}
