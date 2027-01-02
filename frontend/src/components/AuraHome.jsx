import { AuraNavIcon } from './AuraNavIcon.jsx';

export function HomeNavIcon() {
  return (
    <svg className="aura-nav-icon" width="22" height="22"
      viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.6" strokeLinecap="round"
      strokeLinejoin="round" aria-hidden="true">
      <path d="M3 10.5 12 3l9 7.5V21h-6v-7H9v7H3z" />
    </svg>
  );
}

export function AuraHome({
  agentName, tasks, tasksLoading, tasksError,
  clients, onNavigate, onShowTasks, onOpenClient,
}) {
  const now = new Date();
  const today = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
  ].join('-');

  const pending = (tasks || []).filter(
    (task) => String(task.status).toLowerCase() === 'pending'
  );

  const dueToday = pending.filter((task) => task.due === today);

  const overdue = pending.filter(
    (task) => /^\d{4}-\d{2}-\d{2}$/.test(task.due || '')
      && task.due < today
  );

  const priorities = [...overdue, ...dueToday]
    .sort((a, b) => String(a.due).localeCompare(String(b.due)))
    .slice(0, 5);
  const taskCount = (items) =>
    tasksLoading ? '…' : tasksError ? '—' : items.length;

  const firstName = String(agentName || 'Agent').split(' ')[0];

  return (
    <section className="glass-home">
      <div className="glass-welcome">
        <div>
          <p className="glass-date">
            {new Intl.DateTimeFormat('en-IN', {
              dateStyle: 'full',
            }).format(now)}
          </p>
          <h1>Welcome, {firstName}</h1>

        </div>

        <button className="primary-btn" type="button"
          onClick={() => onNavigate('assistant')}>
          Ask Assistant
        </button>
      </div>

      <div className="glass-home-metrics">
        <div className="glass-metric">
          <span>Pending follow-ups</span>
          <strong>{taskCount(pending)}</strong>
        </div>

        <div className="glass-metric">
          <span>Due today</span>
          <strong>{taskCount(dueToday)}</strong>
        </div>

        <div className="glass-metric glass-attention">
          <span>Overdue follow-ups</span>
          <strong>{taskCount(overdue)}</strong>
        </div>
      </div>

      <div className="glass-home-grid">
        <section className="glass-surface">
          <div className="glass-section-heading">
            <h2>Today's priorities</h2>
            <button type="button" className="secondary-btn"
              onClick={onShowTasks}>
              All tasks
            </button>
          </div>

          {tasksLoading ? (
            <p>Loading priorities…</p>
          ) : tasksError ? (
            <p>Task information is temporarily unavailable.</p>
          ) : priorities.length === 0 ? (
            <p>No pending follow-ups due today or overdue.</p>
          ) : priorities.map((task) => {
            const client = clients.find(
              (item) => item.client_id === task.client_id
            );
            return (
              <div className="glass-priority-row" key={task.task_id}>
                <div>
                  <strong>{client?.name || task.client_id}</strong>
                  {client && (
                    <small className="glass-priority-identity">
                      {client.town || '—'} · {client.client_id}
                    </small>
                  )}
                  <p>{task.note || 'Client follow-up'}</p>
                </div>
                <div className="glass-priority-actions">
                  <span className={`glass-priority-badge ${
                    task.due === today ? 'today' : 'overdue'
                  }`}>
                    {task.due === today ? 'Today' : 'Overdue'}
                  </span>
                  {client && (
                    <button type="button" className="secondary-btn"
                      onClick={() => onOpenClient(client)}>
                      Ask about client
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </section>

        <section className="glass-surface">
          <h2>Quick actions</h2>
          {[
            ['pulse', 'Financial Pulse', 'Review upcoming events'],
            ['ledger', 'Promise-to-Proof', 'Track payment evidence'],
            ['clients', 'Client directory', 'Manage client records'],
            ['drafts', 'Message Studio', 'Prepare client reminders'],
          ].map(([id, title, description]) => (
            <button type="button" className="glass-quick-action"
              key={id} onClick={() => onNavigate(id)}>
              <AuraNavIcon tab={id} />
              <span>
                <strong>{title}</strong>
                <small>{description}</small>
              </span>
              <span aria-hidden="true">›</span>
            </button>
          ))}
        </section>
      </div>
    </section>
  );
}
