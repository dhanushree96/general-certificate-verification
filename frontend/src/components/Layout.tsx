import { Outlet, Link, useLocation } from 'react-router-dom'
import { motion } from 'framer-motion'

export default function Layout() {
  const location = useLocation()
  const isPublic = location.pathname === '/' || location.pathname.startsWith('/verify')

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-ledger-border bg-ledger-bg/80 backdrop-blur-sm sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-3 group">
            <div className="w-8 h-8 rounded-full border-2 border-ledger-gold flex items-center justify-center group-hover:animate-pulse-gold transition-all">
              <div className="w-2 h-2 bg-ledger-gold rounded-full" />
            </div>
            <span className="font-semibold text-lg tracking-tight">
              Cert<span className="text-ledger-gold">Verify</span>
            </span>
          </Link>

          <nav className="flex items-center gap-6 text-sm">
            {isPublic && (
              <Link
                to="/login"
                className="text-ledger-muted hover:text-ledger-gold transition-colors"
              >
                Institution Login
              </Link>
            )}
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

      <footer className="border-t border-ledger-border py-6 text-center text-ledger-muted text-xs font-mono">
        Immutable verification ledger · Hash-chained audit trail
      </footer>
    </div>
  )
}
