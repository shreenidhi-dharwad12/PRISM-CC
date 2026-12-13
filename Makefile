# Common tasks. See README for details.
.PHONY: install dev down test test-web e2e ui-smoke lint migrate seed compose manifests clean

install:            ## Python and web dependencies
	pip install -r requirements-dev.txt
	cd web && npm install

dev:                ## start every service locally (no Docker), see scripts/dev-up.sh
	cd web && npm run build
	./scripts/dev-up.sh

down:
	./scripts/dev-down.sh

test:               ## backend tests (needs PostgreSQL, see README)
	pytest

test-web:
	cd web && npm test && npm run build

e2e:                ## full workflow against running services
	PYTHONPATH=src python scripts/e2e_demo.py

ui-smoke:           ## browser test + screenshots of every page
	python scripts/ui_smoke.py --out docs/screenshots

lint:
	ruff check src tests scripts
	cd web && npm run lint

migrate:
	PYTHONPATH=src alembic upgrade head

seed:
	PYTHONPATH=src python -m prism_core.seed --demo-users

compose:            ## all services in containers (local private cloud)
	docker compose up --build

manifests:          ## regenerate deploy/k8s service manifests
	python deploy/gen_manifests.py

clean:
	rm -rf .run web/dist
