import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
const variants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-45 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-primary text-black hover:bg-[#ff995e]",
        outline:
          "bg-[#191b20] text-foreground border border-border hover:bg-[#26282e]",
        ghost: "text-muted-foreground hover:bg-white/6 hover:text-white",
        danger: "bg-red-400/10 text-red-300 hover:bg-red-400/20",
      },
      size: {
        default: "h-9 px-3.5",
        icon: "size-8",
        sm: "h-8 px-3 text-[13px]",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);
export function Button({
  asChild = false,
  className,
  variant,
  size,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      data-slot="button"
      className={cn(variants({ variant, size, className }))}
      {...props}
    />
  );
}
