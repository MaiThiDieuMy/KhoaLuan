import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { ArrowLeft, Leaf } from "lucide-react";
import { Link } from "react-router-dom";

import { Brand } from "./brand";


interface AuthFeature {
  icon: LucideIcon;
  title: string;
  detail: string;
}


interface AuthShellProps {
  eyebrow: string;
  title: string;
  description: string;
  features: AuthFeature[];
  note?: string;
  topAction?: ReactNode;
  children: ReactNode;
}


export function AuthShell({ eyebrow, title, description, features, note, topAction, children }: AuthShellProps) {
  return <main className="auth-page">
    <header className="auth-topbar">
      <Brand />
      <div className="flex items-center gap-2">
        <Link to="/" className="auth-back-link"><ArrowLeft size={15} />Trang giới thiệu</Link>
        {topAction}
      </div>
    </header>

    <section className="auth-frame md:grid-cols-[0.86fr_1.14fr]" aria-label="Xác thực Nông trại">
      <aside className="auth-story">
        <div className="auth-story-copy">
          <p className="auth-eyebrow">{eyebrow}</p>
          <h1 className="auth-story-title display-type">{title}</h1>
          <p className="auth-story-description">{description}</p>

          <div className="auth-feature-list">
            {features.map(({ icon: Icon, title: featureTitle, detail }) => <div className="auth-feature" key={featureTitle}>
              <span className="auth-feature-icon"><Icon size={18} /></span>
              <span><strong>{featureTitle}</strong><small>{detail}</small></span>
            </div>)}
          </div>

          {note && <p className="auth-note"><Leaf size={15} />{note}</p>}
        </div>
        <div className="auth-landscape" aria-hidden="true"><i /><i /><i /></div>
      </aside>

      <div className="auth-form-panel">{children}</div>
    </section>
  </main>;
}
