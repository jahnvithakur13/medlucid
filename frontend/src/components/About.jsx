import React, { useEffect, useState } from "react";
import Logo from "./Logo";

const TEAM = [
  { name: "Jahnvi Singh", photo: "/team/jahnvi.jpg" },
  { name: "Palak Tripathi", photo: "/team/palak.jpg" },
  { name: "Satyam Kumar", photo: "/team/satyam.jpg" },
];
const TABS = [["thalassemia", "🧬 About thalassemia"], ["project", "💡 About MedLucid"], ["team", "👩‍💻 Our team"]];

function Photo({ name, src }) {
  const [broken, setBroken] = useState(false);
  const initials = name.split(" ").map(w => w[0]).join("");
  return broken
    ? <div className="team-photo fallback" aria-label={name}>{initials}</div>
    : <img className="team-photo" src={src} alt={name} onError={() => setBroken(true)} />;
}

function Thalassemia() {
  return <div className="about-body">
    <p className="lead"><b>Thalassemia</b> is an inherited blood disorder that stops the body from making enough healthy hemoglobin — the protein in red blood cells that carries oxygen. The result is fewer, smaller, paler red cells, which is why the main sign is <b>anemia</b>: tiredness, weakness and pale skin. It is inherited, not contagious, and not caused by diet or lifestyle.</p>
    <div className="about-stats">
      <div><strong>4.5%</strong><span>of the world carries a thalassemia gene variant</span></div>
      <div><strong>40–50M</strong><span>estimated silent carriers in India</span></div>
      <div><strong>8–10K</strong><span>babies born with thalassemia major in India every year</span></div>
    </div>

    <h4>Types and severity</h4>
    <p>It is named for the hemoglobin chain that is short — <b>alpha</b> (genes on chromosome 16) or <b>beta</b> (chromosome 11). The more gene copies are affected, the more severe it is.</p>
    <div className="sev">
      <div style={{ "--c": "#1f8a78" }}><b>Trait / minor</b><span>One faulty gene copy. A carrier — usually no symptoms, often found only on a blood test.</span></div>
      <div style={{ "--c": "#bb7a1c" }}><b>Intermedia</b><span>Moderate disease. Occasional transfusions, not always lifelong.</span></div>
      <div style={{ "--c": "#b8263f" }}><b>Major (Cooley's anemia)</b><span>Severe. Appears in early childhood and needs regular, lifelong transfusions.</span></div>
    </div>

    <h4>How it is inherited</h4>
    <p>If <b>both parents are carriers</b>, every pregnancy has this chance:</p>
    <div className="inherit"><i style={{ flex: 25, background: "#1f8a78" }}>25% unaffected</i><i style={{ flex: 50, background: "#bb7a1c" }}>50% carrier</i><i style={{ flex: 25, background: "#b8263f" }}>25% major</i></div>

    <h4>Signs and symptoms</h4>
    <ul className="chips">{["Fatigue & weakness", "Pale skin", "Jaundice", "Bone changes", "Slow growth", "Swollen belly (spleen / liver)", "Dark urine", "Poor appetite"].map(s => <li key={s}>{s}</li>)}</ul>
    <p className="small-note">Carriers (trait) often have no symptoms at all — which is why screening matters.</p>

    <h4>How it is diagnosed</h4>
    <div className="steps"><span><b>1 · CBC</b>low MCV & MCH</span><em>→</em><span><b>2 · Hb electrophoresis / HPLC</b>which hemoglobin types</span><em>→</em><span><b>3 · DNA test</b>exact mutation</span><em>→</em><span><b>4 · Prenatal test</b>if both parents are carriers</span></div>
    <p className="small-note">A CBC can look like iron-deficiency anemia, so thalassemia is sometimes missed.</p>

    <h4>Treatment</h4>
    <ul className="plain"><li><b>Blood transfusion</b> — typically every 2–4 weeks in thalassemia major.</li><li><b>Iron chelation</b> — medicine that removes the extra iron transfusions leave behind.</li><li><b>Bone marrow / stem cell transplant</b> — a potential cure, best done early.</li><li><b>Gene therapy</b> — emerging; access is still limited and costly.</li></ul>

    <h4>Prevention</h4>
    <p>Thalassemia major is largely preventable: <b>carrier screening</b> (a simple blood test, before marriage or pregnancy) → <b>genetic counselling</b> if both partners are carriers → <b>prenatal testing</b> → an informed decision.</p>

    <p className="fine">General educational information — not medical advice. For diagnosis, testing or treatment, please consult a qualified doctor or genetic counsellor.<br />Sources: Mayo Clinic · Cleveland Clinic · Johns Hopkins Medicine · Journal of Community Genetics (2023) · The Week (May 2026).</p>
  </div>;
}

function Project() {
  return <div className="about-body">
    <p className="lead"><b>MedLucid</b> is a thalassemia screening and care platform. A patient uploads a lab report, gets a quick first look, and a <b>verified hematologist</b> reviews the case and confirms the result — with the reasons laid out, not hidden.</p>
    <h4>What it does</h4>
    <ul className="plain">
      <li><b>Reads your report</b> — upload a photo and the lab values are filled in for you (read on our own server).</li>
      <li><b>Quick screening</b> — a normal / abnormal flag for the patient. The detailed prediction, with the values that drove it, goes only to the doctor.</li>
      <li><b>Doctor in the loop</b> — doctors are verified against the medical council register; every result is confirmed or changed by a doctor, and every decision is recorded.</li>
      <li><b>Find and book specialists</b> — nearby thalassemia / hematology doctors, with video or in-person consultations.</li>
      <li><b>Genny and Clinix</b> — a health assistant for patients and a records assistant for doctors and admins.</li>
    </ul>
    <h4>Our vision</h4>
    <blockquote>A future where carrier screening is simple and early, where a result always comes with its reasons, and where no AI suggestion reaches a patient without an accountable doctor behind it — starting with thalassemia, in India.</blockquote>
    <div className="values">
      <div><b>🔍 Explainable</b><span>Doctors see which values drove each prediction.</span></div>
      <div><b>⚖️ Fair</b><span>We report where the model is weak, instead of hiding it.</span></div>
      <div><b>🩺 Doctor-accountable</b><span>The doctor decides. The AI only assists.</span></div>
      <div><b>🔒 Private</b><span>Patient data stays on our server; the report is read locally.</span></div>
    </div>
    <p className="fine">MedLucid supports screening and does not replace a doctor. Please consult a doctor for diagnosis and treatment.</p>
  </div>;
}

function Team() {
  return <div className="about-body">
    <p className="lead">MedLucid was designed and built by three final-year students as their <b>B.Tech Major Project</b>.</p>
    <div className="team-grid">
      {TEAM.map(m => <div key={m.name} className="team-card"><Photo name={m.name} src={m.photo} /><b>{m.name}</b><span>B.Tech Computer Science · 4th year</span></div>)}
    </div>
    <div className="about-college">
      <h4>Our college</h4>
      <p><b>IMS Engineering College, Ghaziabad</b><br />Department of Computer Science<br />NH-09, Adhyatmik Nagar, Ghaziabad – 201015 · Academic session 2026–27</p>
      <h4>Project guide</h4>
      <p><b>Mr. R.K. Singh</b>, Assistant Professor, Department of Computer Science</p>
      <h4>Project</h4>
      <p>MedLucid: An Explainable, Fair, and Doctor-Accountable AI Framework for Thalassemia Screening · Major Project (BCS-753)</p>
    </div>
  </div>;
}

// Full-screen "About" panel, opened from the login page and from the app header.
export default function About({ initialTab = "thalassemia", onClose }) {
  const [tab, setTab] = useState(initialTab);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [onClose]);
  return <div className="about-overlay" role="dialog" aria-modal="true" aria-label="About MedLucid" onClick={onClose}>
    <div className="about-panel" onClick={e => e.stopPropagation()}>
      <div className="about-head">
        <Logo size={38} textSize={20} />
        <button type="button" className="about-x" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <div className="about-tabs">{TABS.map(([k, l]) => <button type="button" key={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      <div className="about-scroll" key={tab}>{tab === "thalassemia" ? <Thalassemia /> : tab === "project" ? <Project /> : <Team />}</div>
    </div>
  </div>;
}
