import { useState } from 'react';

export function ScheduledTasksPanel({
  tasks,
  isLoading,
  errorMessage,
  onRefresh,
  onUpdateTask,
}) {
  const [updatingTaskId, setUpdatingTaskId] = useState(null);
  const [editingTaskId, setEditingTaskId] = useState(null);
  const [draftNote, setDraftNote] = useState('');
  const [taskActionError, setTaskActionError] = useState('');

  async function handleToggleStatus(task) {
    if (!onUpdateTask) {
      return;
    }
    const nextStatus = String(task.status || 'pending').toLowerCase() === 'completed'
      ? 'pending'
      : 'completed';
    setUpdatingTaskId(task.task_id);
    setTaskActionError('');
    try {
      await onUpdateTask(task.task_id, { status: nextStatus });
    } catch (err) {
      setTaskActionError(err?.message || 'Failed to update task status.');
    } finally {
      setUpdatingTaskId(null);
    }
  }

  async function handleSaveNote(taskId) {
    if (!onUpdateTask) {
      return;
    }
    const cleanNote = draftNote.trim();
    if (!cleanNote) {
      setTaskActionError('Task note cannot be blank.');
      return;
    }
    setUpdatingTaskId(taskId);
    setTaskActionError('');
    try {
      await onUpdateTask(taskId, { note: cleanNote });
      setEditingTaskId(null);
      setDraftNote('');
    } catch (err) {
      setTaskActionError(err?.message || 'Failed to save task note.');
    } finally {
      setUpdatingTaskId(null);
    }
  }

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

      {taskActionError && (
        <div className="alert error" role="alert">
          {taskActionError}
        </div>
      )}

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
            const isBusy = updatingTaskId === task.task_id;
            const isEditing = editingTaskId === task.task_id;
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
                {isEditing ? (
                  <div className="task-edit-box">
                    <input
                      type="text"
                      aria-label={`Edit note for ${task.task_id}`}
                      value={draftNote}
                      onChange={(e) => setDraftNote(e.target.value)}
                      disabled={isBusy}
                    />
                    <div className="task-actions-row">
                      <button
                        type="button"
                        className="primary-btn compact-btn"
                        disabled={isBusy}
                        onClick={() => handleSaveNote(task.task_id)}
                      >
                        {isBusy ? 'Saving...' : 'Save Note'}
                      </button>
                      <button
                        type="button"
                        className="secondary-btn compact-btn"
                        disabled={isBusy}
                        onClick={() => {
                          setEditingTaskId(null);
                          setDraftNote('');
                        }}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className="task-note-text">{task.note}</p>
                )}

                {onUpdateTask && !isEditing && (
                  <div className="task-actions-row">
                    <button
                      type="button"
                      className="secondary-btn compact-btn"
                      disabled={isBusy}
                      onClick={() => handleToggleStatus(task)}
                    >
                      {isBusy
                        ? 'Updating...'
                        : statusKey === 'completed'
                          ? 'Reopen'
                          : 'Mark Completed'}
                    </button>
                    <button
                      type="button"
                      className="text-btn compact-btn"
                      disabled={isBusy}
                      onClick={() => {
                        setEditingTaskId(task.task_id);
                        setDraftNote(task.note || '');
                        setTaskActionError('');
                      }}
                    >
                      Edit Note
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
