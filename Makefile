# NusaCarbon: every command in one place.   make   (or make help) lists them.
# Each target runs a script in scripts/; options are passed as variables, e.g.  make notebooks CASE=B10

SHELL := /bin/bash
S := scripts
.DEFAULT_GOAL := help
.PHONY: help setup setup-ml login google-signin cloud-db run dev web share deploy docker docker-stop hooks \
        data notebooks notebooks-open gedi-count train-allometry train-cnn \
        check test test-feeds test-trees test-footprints

##@ Setup (once)
setup: ## Python environment and libraries
	@bash $(S)/setup/install.sh
setup-ml: ## PyTorch for the U-Net (DEEPFOREST=1 also installs DeepForest)
	@bash $(S)/setup/install-ml.sh $(if $(DEEPFOREST),--deepforest)
login: ## Sign in to Earth Engine with your Google account
	@bash $(S)/setup/earth-engine-login.sh
google-signin: ## Turn on "Continue with Google":  ID="..." SECRET="..."
	@bash $(S)/setup/google-signin.sh "$(ID)" "$(SECRET)"
cloud-db: ## Move the database to cloud Postgres:  URL="postgresql://..."
	@bash $(S)/setup/cloud-database.sh "$(URL)"

hooks: ## Git hook that refuses commits containing secrets (.env, keys, passwords)
	@chmod +x $(S)/git-hooks/pre-commit && git config core.hooksPath $(S)/git-hooks && echo "pre-commit secret guard on (scripts/git-hooks)"

##@ App
run: ## Start the app on http://localhost:8000
	@bash $(S)/app/start.sh
dev: ## Start with auto-reload while editing backend code
	@bash $(S)/app/dev.sh
web: ## Rebuild the web app after editing frontend/src
	@bash $(S)/app/build-web.sh
share: ## Share the app on this Mac through a public link
	@bash $(S)/app/share.sh
deploy: ## Deploy to Google Cloud Run (ML=1 includes the U-Net)
	@bash $(S)/app/deploy.sh $(if $(ML),--ml)
docker: ## Build and start both containers: web http://localhost:8082, API http://localhost:8081
	@docker compose up -d --build && echo "NusaCarbon: http://localhost:8082  (API: http://localhost:8081)"
docker-stop: ## Stop the containers
	@docker compose down

##@ Research
data: ## Fetch all research data, then run the notebooks (CASES="B03 B10", FORCE=1)
	@bash $(S)/research/fetch-data.sh $(CASES) $(if $(FORCE),--force)
notebooks: ## Run the research notebooks (CASE=B10 for one disaster)
	@bash $(S)/research/notebooks.sh $(CASE)
notebooks-open: ## Open the notebooks in JupyterLab
	@.venv/bin/jupyter lab research/notebooks/
gedi-count: ## GEDI footprint count for the 28 stress-test cases (ARGS="--batch 1")
	@bash $(S)/research/gedi-count.sh $(ARGS)
train-allometry: ## Crown -> whole-tree models on measured trees (ALL=1: every angiosperm)
	@bash $(S)/research/train-allometry.sh $(if $(ALL),--all)
train-cnn: ## Train the U-Net and run the quantization study (ARGS="100 60")
	@bash $(S)/research/train-cnn.sh $(ARGS)

##@ Checks
check: ## Earth Engine connection, end to end
	@bash $(S)/tests/check.sh
test: ## One real analysis end to end -> outputs/selftest.json
	@bash $(S)/tests/selftest.sh
test-feeds: ## Every live disaster feed once -> outputs/live-test.json
	@bash $(S)/tests/live-feeds.sh
test-trees: ## Crown -> tree pipeline on 1 km2 of real forest
	@bash $(S)/tests/trees.sh
test-footprints: ## Disaster footprints on today's live events
	@bash $(S)/tests/footprints.sh

help: ## Show this list
	@awk 'BEGIN { FS = ":.*## "; printf "\nNusaCarbon  ·  make <command>\n" } \
	  /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } \
	  /^[a-z-]+:.*## / { printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo
