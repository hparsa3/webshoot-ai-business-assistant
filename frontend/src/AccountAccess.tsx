import React, { useState } from 'react';
import { portalRequest } from './api';

export function AccountAccess({ mode, token = '' }: { mode: 'forgot' | 'activate' | 'reset'; token?: string }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setError('');
    if (mode !== 'forgot' && data.get('password') !== data.get('confirm')) {
      setError('Passwords do not match.'); return;
    }
    setBusy(true);
    try {
      if (mode === 'forgot') await portalRequest('/forgot-password', 'POST', { email: data.get('email') });
      else await portalRequest(mode === 'activate' ? '/activate' : '/reset-password', 'POST',
        { token, password: data.get('password') });
      setDone(true);
      if (mode !== 'forgot') window.history.replaceState(null, '', '#/account-access-complete');
    } catch (err) { setError(err instanceof Error ? err.message : 'Request failed.'); }
    finally { setBusy(false); }
  }
  return <main className="login-page"><form className="panel login-panel" onSubmit={submit}>
    <p className="eyebrow">Webshoot Inc. · Client portal</p>
    <h1>{mode === 'forgot' ? 'Forgot password' : mode === 'activate' ? 'Activate account' : 'Reset password'}</h1>
    {done ? <p role="status">{mode === 'forgot'
      ? 'If an active account matches this email, a reset link will be sent.'
      : 'Your password has been saved. You can now sign in.'}</p> : <>
      {mode === 'forgot' ? <label className="field">Email address<input name="email" type="email" autoComplete="email" required /></label>
      : <><p className="muted">Choose a password with at least 12 characters.</p>
        <label className="field">New password<input name="password" type="password" minLength={12} maxLength={256} autoComplete="new-password" required /></label>
        <label className="field">Confirm password<input name="confirm" type="password" minLength={12} maxLength={256} autoComplete="new-password" required /></label></>}
      {error && <p role="alert" className="error">{error}</p>}
      <button className="button primary" disabled={busy}>{busy ? 'Please wait…' : mode === 'forgot' ? 'Send reset link' : 'Save password'}</button>
    </>}
    <p><a className="text-link" href="#/overview">Back to sign in</a></p>
  </form></main>;
}
