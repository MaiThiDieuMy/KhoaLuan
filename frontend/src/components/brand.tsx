import { Leaf } from "lucide-react";
import { Link } from "react-router-dom";

import { cn } from "../lib/utils";


interface BrandProps {
  to?: string;
  inverse?: boolean;
  className?: string;
}


export function Brand({ to = "/", inverse = false, className }: BrandProps) {
  return <Link to={to} className={cn("brand-link", inverse ? "text-white" : "text-emerald-950", className)}>
    <span className={cn("brand-mark", inverse && "brand-mark-inverse")}><Leaf size={20} aria-hidden="true" /></span>
    <span>Nông trại</span>
  </Link>;
}
