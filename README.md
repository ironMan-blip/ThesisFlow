# ThesisFlow

A web platform that runs the undergraduate thesis process in one place. Students form groups and submit proposals, faculty supervise and review, and a coordinator manages semesters and deadlines.

A team project for CSE470 (Software Engineering) at BRAC University.

![ThesisFlow student dashboard showing the next deadline and the thesis tools](docs/images/screenshot.jpg)

## What it does

| Role | Main tools |
|---|---|
| **Student** | Find teammates and a supervisor, upload proposal versions, track deadlines, log work and expenses |
| **Faculty** | Accept groups, comment on proposal sections, approve or ask for changes, decide extensions and expenses |
| **Coordinator** | Open semesters, set deadlines and late penalties, manage accounts and budgets |

- Every proposal version is kept, and uploads are checked to be real PDFs.
- Sign-up is verified by an emailed code, and each role sees only its own tools.
- Permissions and rules live in the backend, so the frontend only shows what the API allows.

## Stack

| Part | Built with |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Alembic |
| Frontend | React, Vite, Tailwind CSS, daisyUI |
| Data | PostgreSQL with pgvector, Redis |
| Running and testing | Docker Compose, pytest, Vitest, GitHub Actions |

## Run it

You need [Docker](https://www.docker.com/) with Docker Compose.

```bash
git clone https://github.com/ironMan-blip/ThesisFlow.git && cd ThesisFlow
cp .env.example .env                              # fill in every required value
docker compose up --build
docker compose exec backend python -m app.seed    # optional: demo data
```

Open <http://localhost:5174>. The API docs are at <http://localhost:5174/docs>.

**Tests**

```bash
docker compose exec backend pytest
cd frontend && npm test
```

## Documentation

- [Reference](docs/REFERENCE.md): every feature and rule, configuration, data model, API overview and git workflow
- [Requirements (PDF)](docs/470_srs_g7.pdf)
- [Class diagram](docs/470_class_diagram_group7.svg)

## Team

Mashrafi Mahmud Rafi, Suhala Nagari, Rida Nawar and Himadri Shikhor Mondal. See the [contributors](https://github.com/ironMan-blip/ThesisFlow/graphs/contributors) page.
