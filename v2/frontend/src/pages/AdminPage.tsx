import type { ReactNode } from 'react';

type AdminPageProps = {
  children: ReactNode;
};

export function AdminPage({ children }: AdminPageProps) {
  return (
    <div className="admin-page-shell" data-page="admin">
      {children}
    </div>
  );
}
