"use client";

import type { SVGProps } from "react";
import { useId } from "react";

interface LogoProps extends SVGProps<SVGSVGElement> {
  size?: number | string;
}

export function TradeLoomSymbol({ size = 24, className = "", ...props }: LogoProps) {
  const id = useId();
  const maskR3 = `weave-r3-${id}`;
  const maskL3 = `weave-l3-${id}`;
  const maskR2 = `weave-r2-${id}`;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 108 116"
      width={size}
      height={size}
      fill="none"
      className={className}
      aria-hidden="true"
      {...props}
    >
      <defs>
        <mask id={maskR3}>
          <rect width="120" height="116" fill="white" />
          <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
        <mask id={maskL3}>
          <rect width="120" height="116" fill="white" />
          <path d="M 102 28 H 84 A 24 24 0 0 0 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
        <mask id={maskR2}>
          <rect width="120" height="116" fill="white" />
          <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
      </defs>

      <g id={`tradeloom-symbol-${id}`}>
        <path d="M 6 40 H 24 A 12 12 0 0 1 36 52 V 106" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 6 28 H 24 A 24 24 0 0 1 48 52 V 106" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 102 40 H 84 A 12 12 0 0 0 72 52 V 106" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 102 28 H 84 A 24 24 0 0 0 60 52 V 106" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskR2})`} />
        <path d="M 102 16 H 84 A 36 36 0 0 0 48 52" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskR3})`} />
        <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskL3})`} />
      </g>
    </svg>
  );
}

export function TradeLoomLogo({
  width = 160,
  height,
  className = "",
  textColor = "#FFFFFF",
  ...props
}: LogoProps & { textColor?: string }) {
  const id = useId();
  const maskR3 = `weave-r3-full-${id}`;
  const maskL3 = `weave-l3-full-${id}`;
  const maskR2 = `weave-r2-full-${id}`;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 460 116"
      width={width}
      height={height}
      fill="none"
      className={className}
      aria-label="TradeLoom Logo"
      {...props}
    >
      <defs>
        <mask id={maskR3}>
          <rect width="120" height="116" fill="white" />
          <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
        <mask id={maskL3}>
          <rect width="120" height="116" fill="white" />
          <path d="M 102 28 H 84 A 24 24 0 0 0 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
        <mask id={maskR2}>
          <rect width="120" height="116" fill="white" />
          <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="black" strokeWidth="11.5" strokeLinecap="butt" />
        </mask>
      </defs>

      <g id={`tradeloom-symbol-full-${id}`}>
        <path d="M 6 40 H 24 A 12 12 0 0 1 36 52 V 106" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 6 28 H 24 A 24 24 0 0 1 48 52 V 106" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 102 40 H 84 A 12 12 0 0 0 72 52 V 106" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" />
        <path d="M 102 28 H 84 A 24 24 0 0 0 60 52 V 106" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskR2})`} />
        <path d="M 102 16 H 84 A 36 36 0 0 0 48 52" stroke="#36B98A" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskR3})`} />
        <path d="M 6 16 H 24 A 36 36 0 0 1 60 52" stroke="#16A6A0" strokeWidth="7.5" strokeLinecap="butt" mask={`url(#${maskL3})`} />
      </g>

      <text
        x="128"
        y="73"
        fill={textColor}
        fontFamily="'Inter', 'Plus Jakarta Sans', 'Geist', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
        fontSize="44"
        fontWeight="700"
        letterSpacing="2.5"
      >
        TRADELOOM
      </text>
    </svg>
  );
}

export default TradeLoomLogo;
