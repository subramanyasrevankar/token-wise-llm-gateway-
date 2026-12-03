import { BrowserRouter as Router, Routes, Route, Link, NavLink } from 'react-router-dom';
import Dashboard from './pages/Dashboard/Dashboard';
import Ask from './pages/Ask/Ask';
import Chat from './pages/Chat/Chat';
import History from './pages/History/History';
import GatewayPlayground from './pages/FinOps/GatewayPlayground';
import RequestExplorer from './pages/FinOps/RequestExplorer';
import RoutingPolicies from './pages/FinOps/RoutingPolicies';
import Budgets from './pages/FinOps/Budgets';
import Infrastructure from './pages/FinOps/Infrastructure';
import ProjectsUsers from './pages/FinOps/ProjectsUsers';
import './App.css';

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `px-3 py-2 rounded-md text-sm font-medium ${
    isActive ? 'bg-accent text-accent-foreground' : 'hover:bg-accent/20'
  }`;

function App() {
  return (
    <Router>
      <div className="min-h-screen bg-background text-foreground">
        <nav className="bg-primary text-primary-foreground px-4 py-3 shadow-sm">
          <div className="max-w-7xl mx-auto flex flex-wrap justify-between items-center gap-2">
            <Link to="/" className="text-xl font-semibold">
              TokenWise FinOps
            </Link>
            <div className="flex flex-wrap gap-1">
              <NavLink to="/" end className={navLinkClass}>Overview</NavLink>
              <NavLink to="/gateway" className={navLinkClass}>Gateway</NavLink>
              <NavLink to="/requests" className={navLinkClass}>Requests</NavLink>
              <NavLink to="/routing" className={navLinkClass}>Routing</NavLink>
              <NavLink to="/budgets" className={navLinkClass}>Budgets</NavLink>
              <NavLink to="/infrastructure" className={navLinkClass}>Cache &amp; Health</NavLink>
              <NavLink to="/tenants" className={navLinkClass}>Projects</NavLink>
              <NavLink to="/ask" className={navLinkClass}>Ask</NavLink>
              <NavLink to="/chat" className={navLinkClass}>Chat</NavLink>
              <NavLink to="/history" className={navLinkClass}>History</NavLink>
            </div>
          </div>
        </nav>

        <main className="pt-6 pb-10 max-w-7xl mx-auto px-4">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/gateway" element={<GatewayPlayground />} />
            <Route path="/requests" element={<RequestExplorer />} />
            <Route path="/routing" element={<RoutingPolicies />} />
            <Route path="/budgets" element={<Budgets />} />
            <Route path="/infrastructure" element={<Infrastructure />} />
            <Route path="/tenants" element={<ProjectsUsers />} />
            <Route path="/ask" element={<Ask />} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/history" element={<History />} />
            <Route
              path="*"
              element={
                <div className="p-6">
                  <h1 className="text-2xl font-bold">404 - Page Not Found</h1>
                  <Link to="/" className="mt-4 inline-block text-primary hover:text-primary/80">
                    Go Home
                  </Link>
                </div>
              }
            />
          </Routes>
        </main>
      </div>
    </Router>
  );
}

export default App;
