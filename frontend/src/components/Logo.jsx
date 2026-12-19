import React from "react";

// MedLucid logo: the pin + drop mark sits on a white badge so it reads on any background.
export default function Logo({ size = 38, text = true, textSize = 20 }) {
  return <span className="logo">
    <span className="logo-badge" style={{ width: size, height: size }}><img src="/logo-mark.png" alt="" width={size} height={size} /></span>
    {text && <span className="logo-text" style={{ fontSize: textSize }}>med<b>lucid</b></span>}
  </span>;
}
