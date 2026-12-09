# EOS Dashboard web app (draft)

Read-only phone dashboard (iPhone and Android) for Managers and Admins. Phones open a web
address and use "Add to Home Screen"; only this server holds the database connection.

Settings (environment variables): `ECL_DATABASE_URL` (the staff ecl_app / pool connection) and
`ECL_WEB_SECRET` (long random text that signs the 30-day sign-in tokens).

Try locally: `ECL_DATABASE_URL=sqlite:///demo.db ECL_WEB_SECRET=x uvicorn webapp.server:app`
then open http://localhost:8000. Deploy: the `Dockerfile` in the repository root (e.g. Google Cloud Run or
DigitalOcean App Platform). Status: draft, not for live use yet.
