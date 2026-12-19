export function ScheduledTasksPanel({
  tasks,
  isLoading,
  errorMessage,
  onRefresh,
}) {
  return (
    <section className="tasks-panel" aria-label="Scheduled Tasks">
      <div className="sidebar-header">
        <div>
          <h2>Scheduled Tasks</h2>
          <p className="muted-copy small">
            {isLoading
              ? 'Loading tasks...'
              : `${tasks.length} task${tasks.length === 1 ? '' : 's'}`}
          </p>
        </div>
        {onRefresh && (
          <button
            type="button"
            className="text-btn"
            onClick={onRefresh}
            disabled={isLoading}
            title="Refresh scheduled tasks"
          >
            Refresh
          </button>
        )}
      </div>

      {isLoading && tasks.length === 0 && (
        <div className="state-box loading-box" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>Loading scheduled callbacks...</span>
        </div>
      )}

      {!isLoading && errorMessage && (
        <div className="alert error" role="alert">
          <p>{errorMessage}</p>
          {onRefresh && (
            <button type="button" className="secondary-btn" onClick={onRefresh}>
              Retry
            </button>
          )}
        </div>
      )}

      {!isLoading && !errorMessage && tasks.length === 0 && (
        <div className="state-box">No scheduled callback tasks yet.</div>
      )}

      {tasks.length > 0 && (
        <ul className="tasks-list" aria-label="Scheduled callback list">
          {tasks.map((task) => {
            const statusKey = String(task.status || 'pending').toLowerCase();
            return (
              <li key={task.task_id} className="task-item-card">
                <div className="task-item-top">
                  <span className="task-client-name">
                    {task.client_name || task.client_id}
                  </span>
                  <span className={`task-status-pill status-${statusKey}`}>
                    {statusKey}
                  </span>
                </div>
                <div className="task-due-row">
                  <span className="small muted-copy">Due:</span>{' '}
                  <strong className="small">{task.due}</strong>
                  <span className="small muted-copy"> · {task.task_id}</span>
                </div>
                <p className="task-note-text">{task.note}</p>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
