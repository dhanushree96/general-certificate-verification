import { Outlet, Link, useLocation, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { api } from '../lib/api'

export default function Layout() {
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const isPublic = location.pathname === '/' || location.pathname.startsWith('/verify')
  const urlTenant = isPublic ? searchParams.get('tenant') || '' : ''
  const hasToken = Boolean(localStorage.getItem('access_token'))

  const { data: publicTenant } = useQuery({
    queryKey: ['tenant', urlTenant],
    queryFn: () => api.getTenant(urlTenant),
    enabled: Boolean(urlTenant),
  })

  const brandColor = publicTenant?.primary_color || publicTenant?.brand_color || '#D4A017'
  const brandTitle = publicTenant?.display_name || publicTenant?.name
  const footerText =
    publicTenant?.footer_text || 'Immutable verification ledger · Hash-chained audit trail'

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-ledger-border bg-ledger-bg/80 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-3 group">
            {publicTenant?.logo_url ? (
              <img
                src={publicTenant.logo_url}
                alt={brandTitle || 'Tenant logo'}
                className="h-8 w-8 object-contain rounded border border-ledger-border bg-white/95 p-0.5"
              />
            ) : (
              <div
                className="w-8 h-8 rounded-full border-2 flex items-center justify-center group-hover:animate-pulse-gold transition-all"
                style={{ borderColor: brandColor }}
              >
                <div className="w-2 h-2 rounded-full" style={{ backgroundColor: brandColor }} />
              </div>
            )}
            <span className="font-semibold text-lg tracking-tight">
              {brandTitle ? (
                <>
                  {brandTitle}{' '}
                  <span className="text-xs font-mono text-ledger-muted font-normal">
                    · CertVerify
                  </span>
                </>
              ) : (
                <>
                  Cert<span className="text-ledger-gold">Verify</span>
                </>
              )}
            </span>
          </Link>

          <nav className="flex items-center gap-6 text-sm">
            {isPublic &&
              (hasToken ? (
                <Link
                  to="/dashboard"
                  className="text-ledger-muted hover:text-ledger-gold transition-colors"
                >
                  Dashboard
                </Link>
              ) : (
                <Link
                  to="/login"
                  className="text-ledger-muted hover:text-ledger-gold transition-colors"
                >
                  Institution Login
                </Link>
              ))}
            <a
              href="http://localhost:8000/docs"
              target="_blank"
              rel="noopener noreferrer"
              className="text-ledger-muted hover:text-zinc-300 transition-colors font-mono text-xs"
            >
              API
            </a>
          </nav>
        </div>
      </header>

      <main className="flex-1">
        <motion.div
          key={location.pathname}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
        >
          <Outlet />
        </motion.div>
      </main>

      <footer className="border-t border-ledger-border py-6 text-center text-ledger-muted text-xs font-mono px-6">
        <div>{footerText}</div>
        {publicTenant?.support_email && (
          <div className="mt-1">
            Support:{' '}
            <a
              href={`mailto:${publicTenant.support_email}`}
              className="hover:underline"
              style={{ color: brandColor }}
            >
              {publicTenant.support_email}
            </a>
          </div>
        )}
      </footer>
    </div>
  )
}
