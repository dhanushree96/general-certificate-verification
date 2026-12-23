import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { api, setAuthToken } from '../lib/api'

export default function LoginPage() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const loginMutation = useMutation({
    mutationFn: () => api.login(email, password),
    onSuccess: (data) => {
      setAuthToken(data.access_token)
      navigate('/dashboard')
    },
  })

  return (
    <div className="max-w-md mx-auto px-6 py-20">
      <div className="text-center mb-10">
        <h1 className="text-2xl font-semibold mb-2">Institution Login</h1>
        <p className="text-ledger-muted text-sm">
          Manage certificates and view verification activity
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault()
          loginMutation.mutate()
        }}
        className="bg-ledger-surface border border-ledger-border rounded-xl p-8 space-y-5"
      >
        <div>
          <label className="block text-xs uppercase tracking-wider text-ledger-muted mb-2">
            Email
          </label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-3 focus:outline-none focus:border-ledger-gold/50 transition-colors"
            required
          />
        </div>
        <div>
          <label className="block text-xs uppercase tracking-wider text-ledger-muted mb-2">
            Password
          </label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full bg-ledger-bg border border-ledger-border rounded-lg px-4 py-3 focus:outline-none focus:border-ledger-gold/50 transition-colors"
            required
          />
        </div>

        {loginMutation.isError && (
          <div className="text-ledger-flagged text-sm">
            Invalid email or password
          </div>
        )}

        <button
          type="submit"
          disabled={loginMutation.isPending}
          className="w-full py-3 bg-ledger-gold text-ledger-bg font-semibold rounded-lg hover:bg-ledger-gold-dim disabled:opacity-50 transition-all"
        >
          {loginMutation.isPending ? 'Signing in…' : 'Sign In'}
        </button>
      </form>

      <div className="mt-8 p-4 bg-ledger-surface/50 border border-ledger-border rounded-lg text-xs text-ledger-muted font-mono space-y-1.5">
        <div className="text-ledger-gold mb-1">Demo credentials (password: demo1234)</div>
        <div>admin@stanford-demo.certverify.io · tenant_admin</div>
        <div>admin@techskills-demo.certverify.io · tenant_admin</div>
        <div className="pt-1 border-t border-ledger-border/60 text-zinc-400">
          RBAC roles: platform@certverify.io · issuer@stanford-demo.certverify.io · auditor@stanford-demo.certverify.io · viewer@stanford-demo.certverify.io
        </div>
      </div>
    </div>
  )
}
