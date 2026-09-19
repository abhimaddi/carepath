import Chrome from "@/components/chrome";
import { ArrowRight } from "lucide-react";
export default function Home() {
  return (
    <Chrome>
      <div className="intro" style={{ paddingTop: 90 }}>
        <span className="eyebrow">Every patient deserves a map</span>
        <h1 style={{ maxWidth: 650, fontSize: 64 }}>
          Your care journey.
          <br />A little clearer.
        </h1>
        <p className="muted" style={{ maxWidth: 460, fontSize: 17 }}>
          Know what’s happening, what you’re waiting for, and what comes next.
          One step at a time.
        </p>
        <a
          href="/staff"
          className="action"
          style={{ maxWidth: 270, marginTop: 35 }}
        >
          Open staff demonstration <ArrowRight size={18} />
        </a>
        <p className="status-note">
          Patients: open the private visit link provided by your care team.
        </p>
      </div>
    </Chrome>
  );
}
