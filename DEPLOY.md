# Deploying MedLucid (Render, free tier)

1. Put the project on GitHub (private repo is fine). `.gitignore` already keeps `.env`, the venv and the database out.
2. render.com > New > Blueprint > choose the repo. Render reads `render.yaml` and builds the Dockerfile.
3. When asked, fill: SMTP_USER (your Gmail), SMTP_PASSWORD (Google App Password), SMTP_FROM (`MedLucid <you@gmail.com>`),
   and the three TWILIO_* values if you want SMS.
4. Open the `https://<name>.onrender.com` URL once it says Live. Check `/health`.

Limits to know about
- Free instances sleep after ~15 min idle; the first request then takes ~50 s. Open it before the review.
- The SQLite database lives inside the container and is wiped on every redeploy/restart. Accounts must be re-created
  (SEED_DEMO=true recreates the demo ones).
- Set SEED_DEMO=false after the review: the demo accounts share a public password.
- Twilio trial accounts only text numbers you have verified; reviewers' own numbers need a paid account.
- The NMC registry file (`backend/data/nmc_registry.csv`) holds only demo doctors.
