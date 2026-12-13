import type { HTMLAttributes } from "react";
import { cn } from "../../lib/utils";

export function Card({ className, ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={cn("ui-card min-w-0 rounded-2xl border border-[#dbe6d9] bg-white p-4 shadow-[0_8px_24px_rgba(20,83,45,0.06)] sm:p-5", className)} {...props} />;
}
