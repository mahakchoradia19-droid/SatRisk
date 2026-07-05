.PHONY: test demo-server api demo-json prod-up prod-down prod-logs migrate

test:
	python3 -m unittest discover -s tests

demo-server:
	python3 scripts/demo_server.py

api:
	uvicorn app.main:app --reload

demo-json:
	python3 scripts/run_demo_analysis.py

prod-up:
	docker compose up --build

prod-down:
	docker compose down

prod-logs:
	docker compose logs -f api

migrate:
	curl -X POST http://127.0.0.1:8000/api/storage/migrate
