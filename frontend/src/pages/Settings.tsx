import { useEffect, useState } from 'react'
import {
  api,
  formatApiError,
  orgStore,
  type Member,
  type Org,
  type User,
} from '../api'
import PasswordField from '../components/PasswordField'

export default function SettingsPage({
  user,
  orgs,
  activeOrg,
  onOrgChanged,
  onSwitchOrg,
}: {
  user: User
  orgs: Org[]
  activeOrg: Org
  onOrgChanged: () => void
  onSwitchOrg: (orgId: string) => void
}) {
  // --- Change password ---
  const [currentPw, setCurrentPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [pwMsg, setPwMsg] = useState('')
  const [pwErr, setPwErr] = useState('')
  const [pwBusy, setPwBusy] = useState(false)

  // --- Members / invite ---
  const [members, setMembers] = useState<Member[]>([])
  const [membersErr, setMembersErr] = useState('')
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState('member')
  const [inviteMsg, setInviteMsg] = useState('')
  const [inviteToken, setInviteToken] = useState('')
  const [inviteErr, setInviteErr] = useState('')
  const [inviteBusy, setInviteBusy] = useState(false)

  // --- Create org ---
  const [newOrgName, setNewOrgName] = useState('')
  const [orgMsg, setOrgMsg] = useState('')
  const [orgErr, setOrgErr] = useState('')
  const [orgBusy, setOrgBusy] = useState(false)

  const loadMembers = async () => {
    try {
      setMembers(await api.listMembers(activeOrg.id))
      setMembersErr('')
    } catch (e) {
      setMembersErr(formatApiError(e))
    }
  }

  useEffect(() => {
    loadMembers()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeOrg.id])

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault()
    setPwBusy(true)
    setPwMsg('')
    setPwErr('')
    try {
      await api.changePassword(currentPw, newPw)
      setPwMsg('Password changed.')
      setCurrentPw('')
      setNewPw('')
    } catch (err) {
      setPwErr(formatApiError(err))
    } finally {
      setPwBusy(false)
    }
  }

  const invite = async (e: React.FormEvent) => {
    e.preventDefault()
    setInviteBusy(true)
    setInviteMsg('')
    setInviteToken('')
    setInviteErr('')
    try {
      const res = await api.invite(activeOrg.id, inviteEmail, inviteRole)
      setInviteMsg(res.message)
      setInviteToken(res.token)
      setInviteEmail('')
    } catch (err) {
      setInviteErr(formatApiError(err))
    } finally {
      setInviteBusy(false)
    }
  }

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault()
    setOrgBusy(true)
    setOrgMsg('')
    setOrgErr('')
    try {
      const created = await api.createOrg(newOrgName)
      setOrgMsg(`Organization “${created.name}” created. Switching to it now.`)
      setNewOrgName('')
      onOrgChanged()
      await onSwitchOrg(created.id)
    } catch (err) {
      setOrgErr(formatApiError(err))
    } finally {
      setOrgBusy(false)
    }
  }

  const isOwner = activeOrg.role === 'owner'

  return (
    <div className="stack">
      {/* Account */}
      <div className="card">
        <div className="card-head">
          <h3>Account</h3>
        </div>
        <div className="card-body">
          <dl className="kv">
            <dt>Name</dt>
            <dd>{user.name}</dd>
            <dt>Email</dt>
            <dd>{user.email}</dd>
            <dt>Member since</dt>
            <dd>{new Date(user.created_at).toLocaleDateString()}</dd>
          </dl>
        </div>
      </div>

      {/* Change password */}
      <div className="card">
        <div className="card-head">
          <h3>Change password</h3>
        </div>
        <div className="card-body">
          {pwMsg && <div className="alert success">{pwMsg}</div>}
          {pwErr && <div className="alert error">{pwErr}</div>}
          <form onSubmit={changePassword} style={{ maxWidth: 420 }}>
            <PasswordField
              id="pw-current"
              label="Current password"
              value={currentPw}
              onChange={setCurrentPw}
              autoComplete="current-password"
            />
            <PasswordField
              id="pw-new"
              label="New password"
              value={newPw}
              onChange={setNewPw}
              autoComplete="new-password"
              minLength={8}
              hint="Minimum 8 characters."
            />
            <button type="submit" className="primary" disabled={pwBusy}>
              {pwBusy ? 'Changing…' : 'Change password'}
            </button>
          </form>
        </div>
      </div>

      {/* Organization */}
      <div className="card">
        <div className="card-head">
          <h3>Organization — {activeOrg.name}</h3>
          <span className="badge badge-blue">Your role: {activeOrg.role}</span>
        </div>
        <div className="card-body">
          <p className="muted small mb-16">
            You belong to {orgs.length} organization{orgs.length === 1 ? '' : 's'}. Switch
            between them from the sidebar — switching issues a fresh token scoped to that
            organization.
          </p>

          <h4 style={{ marginBottom: 8 }}>Members</h4>
          {membersErr && <div className="alert error">{membersErr}</div>}
          <div className="table-wrap" style={{ border: '1px solid var(--border)', borderRadius: 6 }}>
            <table className="data">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => (
                  <tr key={m.id}>
                    <td className="cell-title">{m.name}</td>
                    <td>{m.email}</td>
                    <td>
                      <span className={`badge ${m.role === 'owner' ? 'badge-blue' : 'badge-grey'}`}>
                        {m.role}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h4 style={{ margin: '16px 0 8px' }}>Invite a member</h4>
          {!isOwner && (
            <div className="alert warn">
              Only organization owners can invite members. You are a {activeOrg.role} in this
              organization.
            </div>
          )}
          {inviteMsg && <div className="alert success">{inviteMsg}</div>}
          {inviteToken && (
            <div className="mb-16">
              <span className="small muted">
                Invite token — share it with the invitee manually (no email is sent):
              </span>
              <div className="token-box mono">{inviteToken}</div>
            </div>
          )}
          {inviteErr && <div className="alert error">{inviteErr}</div>}
          <form onSubmit={invite} style={{ maxWidth: 520 }}>
            <div className="row">
              <div style={{ flex: 1 }}>
                <label htmlFor="invite-email">Email</label>
                <input
                  id="invite-email"
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  required
                  disabled={!isOwner}
                  placeholder="teammate@company.com"
                />
              </div>
              <div style={{ width: 140 }}>
                <label htmlFor="invite-role">Role</label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  disabled={!isOwner}
                >
                  <option value="member">member</option>
                  <option value="owner">owner</option>
                </select>
              </div>
              <div style={{ alignSelf: 'flex-end' }}>
                <button type="submit" className="primary" disabled={!isOwner || inviteBusy}>
                  {inviteBusy ? 'Inviting…' : 'Invite'}
                </button>
              </div>
            </div>
          </form>

          <h4 style={{ margin: '20px 0 8px' }}>Create a new organization</h4>
          {orgMsg && <div className="alert success">{orgMsg}</div>}
          {orgErr && <div className="alert error">{orgErr}</div>}
          <form onSubmit={createOrg} style={{ maxWidth: 520 }}>
            <div className="row">
              <div style={{ flex: 1 }}>
                <label htmlFor="new-org">Organization name</label>
                <input
                  id="new-org"
                  value={newOrgName}
                  onChange={(e) => setNewOrgName(e.target.value)}
                  required
                  placeholder="Acme SRE team"
                />
              </div>
              <div style={{ alignSelf: 'flex-end' }}>
                <button type="submit" className="primary" disabled={orgBusy}>
                  {orgBusy ? 'Creating…' : 'Create & switch'}
                </button>
              </div>
            </div>
          </form>
          <p className="muted small mt-8">
            You become the owner of any organization you create. Your active organization is
            stored in the session ({orgStore.get()?.name ?? '—'}).
          </p>
        </div>
      </div>
    </div>
  )
}
