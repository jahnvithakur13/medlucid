import React from "react";

export default function BackButton({ back, canBack, label = "← Back" }) {
  return <button type="button" className="btn btn-outline back-btn" onClick={back} disabled={!canBack}
    title={canBack ? "Go back to the previous screen" : "This is the first screen"} style={{ padding: "6px 14px", fontSize: 11, marginBottom: 10 }}>{label}</button>;
}
