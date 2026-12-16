import { MemoryDemo } from "./components/memory-demo";

const metrics = [
  { label: "Open pipeline", value: "₹24.8L", change: "+12.4% this month" },
  { label: "Active deals", value: "18", change: "6 need attention" },
  { label: "Conversations", value: "42", change: "Across 12 customers" },
];

const activities = [
  { initials: "AT", name: "Aarav Technologies", detail: "Pricing objection · Follow up by Thursday", stage: "Negotiation" },
  { initials: "NV", name: "Northstar Ventures", detail: "Finance approval pending · Last met yesterday", stage: "Proposal" },
  { initials: "PL", name: "Pixel Labs", detail: "New conversation ready for analysis", stage: "Discovery" },
];

export default function Home() {
  return (
    <main className="shell">
      <aside className="sidebar">
        <a className="brand" href="#home"><span className="brand-mark">D</span><span>dealmind<span className="brand-ai">.ai</span></span></a>
        <p className="nav-label">WORKSPACE</p>
        <nav aria-label="Main navigation">
          <a className="nav-item active" href="#overview"><span>◫</span> Overview</a>
          <a className="nav-item" href="#customers"><span>◎</span> Customers</a>
          <a className="nav-item" href="#deals"><span>◇</span> Deal pipeline</a>
          <a className="nav-item" href="#conversations"><span>▤</span> Conversations</a>
          <p className="nav-label nav-spaced">INTELLIGENCE</p>
          <a className="nav-item" href="#copilot"><span>✳</span> Sales copilot</a>
          <a className="nav-item" href="#memory"><span>◉</span> Memory explorer</a>
          <a className="nav-item" href="#insights"><span>⌁</span> Insights</a>
        </nav>
        <div className="sidebar-bottom"><div className="avatar">KM</div><div><strong>Team workspace</strong><small>Hackathon project</small></div><span className="dots">···</span></div>
      </aside>

      <section className="content">
        <header className="topbar"><span className="crumb">Workspace <span>/</span> Overview</span><div className="top-actions"><span className="today">Tuesday, December 15</span><button className="icon-button" aria-label="Notifications">♧</button><div className="avatar small">KM</div></div></header>
        <div className="page-body">
          <section className="welcome-row"><div><p className="eyebrow">REVENUE INTELLIGENCE</p><h1>Good morning, team <span>✳</span></h1><p className="subheading">Here’s what’s happening across your customer relationships.</p></div><a className="primary-button" href="#memory-demo">＋ <span>Add conversation</span></a></section>

          <section className="metric-grid" aria-label="Pipeline summary">
            {metrics.map((metric) => <article className="metric-card" key={metric.label}><p>{metric.label}</p><strong>{metric.value}</strong><small>{metric.change}</small></article>)}
          </section>

          <section className="work-grid">
            <article className="panel activity-panel"><div className="panel-heading"><div><h2>Priority relationships</h2><p>Customers that may need your attention</p></div><a href="#customers">View all <span>→</span></a></div>
              <div className="activity-list">{activities.map((item) => <div className="activity-row" key={item.name}><div className="company-avatar">{item.initials}</div><div className="activity-copy"><strong>{item.name}</strong><small>{item.detail}</small></div><span className="stage-pill">{item.stage}</span></div>)}</div>
            </article>

            <article className="panel memory-panel"><div className="panel-heading"><div><h2>Memory at work</h2><p>Learning from customer history</p></div><span className="live-dot">LIVE</span></div><div className="memory-visual"><div className="memory-orbit orbit-one"></div><div className="memory-orbit orbit-two"></div><div className="memory-core">✳</div><span className="memory-node node-a">Past conversations</span><span className="memory-node node-b">Customer context</span><span className="memory-node node-c">Better next steps</span></div><p className="memory-caption">Hindsight connects what your team learned to what it should do next.</p></article>
          </section>

          <MemoryDemo />

          <footer className="footer-note"><span className="status-dot"></span> Hindsight memory is connected <span className="footer-divider">·</span> Try a synthetic conversation above to see it in action</footer>
        </div>
      </section>
    </main>
  );
}
