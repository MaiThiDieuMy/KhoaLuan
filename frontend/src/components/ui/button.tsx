import type { ButtonHTMLAttributes } from "react";
import { cn } from "../../lib/utils";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "outline" | "ghost" | "danger";
  size?: "sm" | "md" | "icon";
};

const variants = {
  primary: "border border-emerald-800 bg-emerald-800 text-white hover:-translate-y-px hover:border-emerald-900 hover:bg-emerald-900 active:translate-y-px active:scale-[0.985] active:bg-emerald-950",
  outline: "border border-[#cbdac8] bg-white text-slate-800 hover:-translate-y-px hover:border-emerald-700 hover:bg-emerald-50 hover:text-emerald-900 active:translate-y-px active:scale-[0.985] active:bg-emerald-100",
  ghost: "border border-transparent bg-transparent text-slate-700 hover:bg-[#eef3eb] hover:text-slate-950 active:scale-[0.985] active:bg-[#e2ebe0]",
  danger: "border border-rose-700 bg-rose-700 text-white hover:-translate-y-px hover:border-rose-800 hover:bg-rose-800 active:translate-y-px active:scale-[0.985] active:bg-rose-900",
};
const sizes = { sm: "min-h-8 px-3 py-1.5 text-sm", md: "min-h-10 px-4 py-2 text-sm", icon: "size-10 p-0" };

export function Button({ className, variant = "primary", size = "md", type = "button", ...props }: ButtonProps) {
  return <button type={type} className={cn("inline-flex items-center justify-center gap-2 rounded-xl font-semibold shadow-[0_2px_5px_rgba(20,83,45,0.08)] transition-[background-color,border-color,color,box-shadow,transform] duration-150 disabled:cursor-not-allowed disabled:transform-none disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400 disabled:shadow-none", variants[variant], sizes[size], className)} {...props} />;
}
