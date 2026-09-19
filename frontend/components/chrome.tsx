import { Route } from "lucide-react";
export default function Chrome({
  children,
  status,
}: {
  children: React.ReactNode;
  status?: string;
}) {
  return (
    <div className="shell">
      <header className="header">
        <a href="/" className="brand">
          <Route />
          carepath<span style={{ color: "#75977e" }}>.</span>
        </a>
        <span className="header-note">
          A little clarity. Every step of the way.
        </span>
        {status && <span className="live">{status}</span>}
      </header>
      {children}
      <footer className="footer">
        <span>CarePath · Know what’s happening. Know what’s next.</span>
        <span>
          Synthetic demonstration · Clinical decisions stay with your care team.
        </span>
      </footer>
    </div>
  );
}
