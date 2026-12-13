export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="rounded-lg border border-dashed p-6 text-center text-sm text-slate-600"><p className="font-medium text-slate-800">{title}</p><p className="mt-1">{detail}</p></div>;
}

export function ErrorState({ message }: { message: string }) { return <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{message}</p>; }
